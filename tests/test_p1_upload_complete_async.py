"""P1: ``POST /uploads/{id}/complete`` is asynchronous (202 + one job).

Before this change the endpoint did finalize (chunk concatenation, gzip
expansion, full FASTA validation, hashing) *and* submitted the indexing job
synchronously, so a 4 GiB genome kept one HTTP request open for minutes.  A
client that gave up or refreshed during that window left the whole finalize
work, and nobody could observe its progress.

This module pins the new contract:

* cheap synchronous preconditions -> 404 ``upload_not_found`` for an unknown or
  invalid upload id, 404 when staged chunks are gone (already finalized), 400
  ``upload_chunks_missing`` when the staged chunk set is not contiguous;
  none of these may submit a job;
* a valid upload returns **202** with ``{job_id, status, upload_id, phase}``;
* one background job runs finalize and indexing back to back and publishes
  ``{genome_id, upload, index}`` as its result;
* a double ``complete`` never finalizes twice and never creates a duplicate
  genome (executor ``dedupe_key`` while the job is active, published-genome
  recovery once it is done);
* a failing finalize is visible as ``status == "failed"`` plus a readable
  ``job.error`` (``<error_code>: <message>``), and the staged directory is
  removed;
* cancelling a job that has not finalized yet stops it, publishes **no** genome,
  and keeps the staged chunks so the very same upload can be completed again
  later (releasing the chunks is the job of ``DELETE /uploads/{id}``, i.e. the
  user explicitly abandoning the upload); a cancel that lands after finalize has
  already stored the payload still stops indexing.

The tests use ``fastapi.testclient`` against an app instance with its own
``PRIMER_DATA_DIR``; no HTTP server is started (the application service is not
running in this repository state) and the FASTA indexer is pinned to the
in-process Python backend so the suite never depends on a host samtools.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from primer3.web import create_app
from primer3.web.services.genome_service import get_genome_service
from primer3.web.settings import get_settings
from primer3.web.workers import get_executor

TERMINAL = {"completed", "failed", "cancelled", "interrupted"}
HEX64 = re.compile(r"^[0-9a-f]{64}$")

VALID_FASTA = b">chr1 test contig\nACGTACGTACGTACGTACGT\n"
INVALID_FASTA = b">chr1\nACGT??ZZ\n"
# Unique bytes for the "cancel between finalize and indexing" case: genome storage
# is content addressed, so a payload shared with another test would reuse that
# test's genome directory (and its ``genome_meta.json``) and make any
# "indexing did not run" assertion unattributable.
CANCEL_AFTER_FINALIZE_FASTA = b">chr1 cancel between phases\nACGTACGTACGTACGTACGT\n"

# Upper bound for polling a real background job. The FASTA/index work below is
# a few dozen bytes; anything longer than ~30 s means the job is wedged, not slow.
POLL_LIMIT = 1500
POLL_INTERVAL = 0.2


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    """App + TestClient isolated to one temp data dir for this module."""
    data_dir = tmp_path_factory.mktemp("p1-async-finalize")
    # Pin the deterministic in-process indexer: this suite must not depend on a
    # host samtools/SeqKit, and auto mode shells out to whatever it finds.
    monkey = pytest.MonkeyPatch()
    monkey.setenv("PRIMER_DATA_DIR", str(data_dir))
    monkey.setenv("PRIMER_FASTA_INDEXER", "python")
    try:
        with TestClient(create_app()) as test_client:
            yield test_client
    finally:
        monkey.undo()


def _init_upload(client: TestClient, filename: str, file_size: int) -> str:
    response = client.post("/api/v1/uploads", data={"filename": filename, "file_size": file_size})
    assert response.status_code == 200, response.text
    return response.json()["upload_id"]


def _put_chunk(client: TestClient, upload_id: str, index: int, payload: bytes) -> None:
    response = client.post(
        f"/api/v1/uploads/{upload_id}/chunks?chunk_index={index}",
        content=payload,
    )
    assert response.status_code == 200, response.text


def _upload_one_chunk(client: TestClient, payload: bytes = VALID_FASTA, filename: str = "reference.fa") -> str:
    upload_id = _init_upload(client, filename, len(payload))
    _put_chunk(client, upload_id, 0, payload)
    return upload_id


def _job(client: TestClient, job_id: str) -> dict:
    response = client.get(f"/api/v1/jobs/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()


def _await_job(client: TestClient, job_id: str, *, limit: int = POLL_LIMIT) -> dict:
    """Poll one job to a terminal state with a bounded number of attempts."""
    deadline = time.monotonic() + limit * POLL_INTERVAL
    payload = _job(client, job_id)
    while payload["status"] not in TERMINAL and time.monotonic() < deadline:
        time.sleep(POLL_INTERVAL)
        payload = _job(client, job_id)
    assert payload["status"] in TERMINAL, f"job {job_id} never settled: {payload}"
    return payload


def _hold_worker(job=None, gate=None) -> dict:
    """Executor filler: keep one worker busy until ``gate`` is released.

    Used to force a just-submitted job to stay *queued*, without flipping the
    executor's ``_stop_workers`` flag (which makes ``_take_item`` return ``None``
    and permanently retires every worker thread for the rest of the session).
    """
    assert gate is not None and gate.wait(timeout=60), "test never released the worker blocker"
    return {"blocked": True}


def _park_all_workers() -> threading.Event:
    """Occupy every executor worker and return the gate that releases them.

    Every blocker occupies exactly one slot, so a job submitted while the
    blockers run provably stays in the pending queue. The caller must always
    release the gate (``try``/``finally``); a failure while parking releases it
    here as well, so the shared executor is never left with stranded workers.
    """
    executor = get_executor()
    gate = threading.Event()
    try:
        blockers = [
            executor.submit("test_worker_blocker", _hold_worker, metadata={"test": "worker_blocker"}, gate=gate)
            for _ in range(int(executor.queue_stats()["max_workers"]))
        ]
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            running = all(
                (job := executor.get(blocker.job_id)) is not None and job.status == "running"
                for blocker in blockers
            )
            if running:
                return gate
            time.sleep(0.02)
        raise AssertionError("executor workers never picked up the blocker jobs")
    except BaseException:
        gate.set()
        raise


# ---------------------------------------------------------------------------
# synchronous preconditions
# ---------------------------------------------------------------------------
def test_unknown_upload_id_is_404_and_submits_no_job(client):
    before = len(client.get("/api/v1/jobs?job_type=genome_upload&limit=100").json()["jobs"])

    response = client.post("/api/v1/uploads/3f1a7d92-0000-4000-8000-000000000000/complete")

    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "upload_not_found"
    # Nothing was queued for an upload that does not exist.
    after = len(client.get("/api/v1/jobs?job_type=genome_upload&limit=100").json()["jobs"])
    assert after == before


def test_non_uuid_upload_id_is_404_and_submits_no_job(client):
    before = len(client.get("/api/v1/jobs?job_type=genome_upload&limit=100").json()["jobs"])

    response = client.post("/api/v1/uploads/upload-1/complete")

    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "upload_not_found"
    after = len(client.get("/api/v1/jobs?job_type=genome_upload&limit=100").json()["jobs"])
    assert after == before


def test_missing_chunks_are_400_and_submit_no_job(client):
    # Two chunks are staged so the declared byte total is satisfied, then the
    # first one is removed: a hole in ``0..1`` cannot be concatenated in order,
    # which is exactly the condition the storage layer rejects as well.
    upload_id = _init_upload(client, "reference.fa", len(VALID_FASTA) * 2)
    _put_chunk(client, upload_id, 0, VALID_FASTA)
    _put_chunk(client, upload_id, 1, VALID_FASTA)
    (get_settings().tmp_dir / upload_id / "chunk_000000").unlink()
    before = len(client.get("/api/v1/jobs?job_type=genome_upload&limit=100").json()["jobs"])

    response = client.post(f"/api/v1/uploads/{upload_id}/complete")

    assert response.status_code in {400, 409}, response.text
    assert response.json()["error"]["code"] == "upload_chunks_missing"
    after = len(client.get("/api/v1/jobs?job_type=genome_upload&limit=100").json()["jobs"])
    assert after == before
    client.delete(f"/api/v1/uploads/{upload_id}")


def test_short_chunk_set_is_400_before_any_job(client):
    # Declared 78 bytes but only 39 staged: the missing tail is provable from
    # the public manifest, so it must not become a doomed background job.
    upload_id = _init_upload(client, "reference.fa", len(VALID_FASTA) * 2)
    _put_chunk(client, upload_id, 0, VALID_FASTA)
    before = len(client.get("/api/v1/jobs?job_type=genome_upload&limit=100").json()["jobs"])

    response = client.post(f"/api/v1/uploads/{upload_id}/complete")

    assert response.status_code in {400, 409}, response.text
    assert response.json()["error"]["code"] == "upload_chunks_missing"
    after = len(client.get("/api/v1/jobs?job_type=genome_upload&limit=100").json()["jobs"])
    assert after == before
    client.delete(f"/api/v1/uploads/{upload_id}")


# ---------------------------------------------------------------------------
# happy path: 202 + one finalize-and-index job
# ---------------------------------------------------------------------------
def test_complete_returns_202_and_the_job_publishes_the_genome(client):
    upload_id = _upload_one_chunk(client)

    response = client.post(f"/api/v1/uploads/{upload_id}/complete")

    assert response.status_code == 202, response.text
    body = response.json()
    assert body["job_id"]
    assert body["upload_id"] == upload_id
    assert body["phase"] == "finalizing"
    assert body["status"] in {"queued", "pending", "running"}

    job = _await_job(client, body["job_id"])
    assert job["status"] == "completed", job
    result = job["result"]
    genome_id = result["genome_id"]
    assert HEX64.fullmatch(genome_id), genome_id
    # finalize result and index result are both preserved in the job payload
    assert result["upload"]["file_hash"] == genome_id
    assert result["upload"]["upload_id"] == upload_id
    assert result["index"]["indexed"] is True
    assert result["index"]["sequence_count"] == 1
    # progress was reported through the executor and the terminal update wins
    assert job["progress"]["percent"] == 100
    assert job["progress"]["stage"] == "indexing"
    assert job["progress"]["message"]

    genome = client.get(f"/api/v1/genomes/{genome_id}")
    assert genome.status_code == 200, genome.text
    assert genome.json()["indexed"] is True
    assert genome.json()["total_length"] == 20
    # the staged chunk directory is consumed exactly once
    assert not (get_settings().tmp_dir / upload_id).exists()


def test_job_result_is_reachable_through_the_job_endpoint_only_after_completion(client):
    upload_id = _upload_one_chunk(client, filename="second.fa")
    job_id = client.post(f"/api/v1/uploads/{upload_id}/complete").json()["job_id"]

    job = _await_job(client, job_id)

    assert job["job_type"] == "genome_upload"
    assert job["metadata"]["upload_id"] == upload_id
    assert job["metadata"]["filename"] == "second.fa"
    assert job["error"] is None


# ---------------------------------------------------------------------------
# idempotency (double click)
# ---------------------------------------------------------------------------
def test_double_complete_reuses_one_job_and_publishes_one_genome(client):
    upload_id = _upload_one_chunk(client, filename="double.fa")

    first = client.post(f"/api/v1/uploads/{upload_id}/complete")
    second = client.post(f"/api/v1/uploads/{upload_id}/complete")

    assert first.status_code == 202, first.text
    assert second.status_code == 202, second.text
    # While the first job is active, the executor dedupe key hands that same job
    # back instead of queueing a second finalize.
    assert second.json()["job_id"] == first.json()["job_id"]

    job = _await_job(client, first.json()["job_id"])
    assert job["status"] == "completed", job
    genome_id = job["result"]["genome_id"]
    assert job["result"]["recovered"] is False

    # A third call after the staged directory has been consumed must not fail and
    # must not produce a second genome: the published manifest already carries
    # this upload_id, so the endpoint answers with the finished genome directly.
    third = client.post(f"/api/v1/uploads/{upload_id}/complete")
    assert third.status_code == 200, third.text
    assert third.json()["genome_id"] == genome_id
    assert third.json()["phase"] == "finalized"
    assert "job_id" not in third.json()

    manifests = [
        json.loads(path.read_text())
        for path in get_settings().uploads_dir.glob("*/*/meta.json")
    ]
    matching = [meta for meta in manifests if meta.get("upload_id") == upload_id]
    assert len(matching) == 1, "one upload must publish exactly one genome"
    assert matching[0]["file_hash"] == genome_id
    # No second finalize job was ever created for this upload.
    assert len([m for m in manifests if m.get("upload_id") == upload_id]) == 1


# ---------------------------------------------------------------------------
# failure visibility
# ---------------------------------------------------------------------------
def test_failed_finalize_is_visible_as_failed_job_with_cleanup(client):
    # Two-stage upload whose declared total is satisfied, then a chunk is
    # corrupted so finalize fails *after* the cheap preconditions passed.  The
    # invalid byte makes the job fail in validation, not in the request.
    first_chunk = b">chr1\nACGTACGTACGTACGTACGT\n"
    # Concatenated payload: the invalid byte lands inside sequence lines, which
    # is exactly the expensive FASTA validation that now belongs to the job.
    second_chunk = b"ACGT??ZZ\n"
    second_chunk += b"A" * (78 - len(first_chunk) - len(second_chunk))
    assert len(first_chunk) + len(second_chunk) == 78
    upload_id = _init_upload(client, "broken.fa", 78)
    _put_chunk(client, upload_id, 0, first_chunk)
    _put_chunk(client, upload_id, 1, second_chunk)
    before = len(client.get("/api/v1/jobs?job_type=genome_upload&limit=100").json()["jobs"])

    response = client.post(f"/api/v1/uploads/{upload_id}/complete")

    assert response.status_code == 202, response.text
    # The expensive FASTA validation now happens inside the job, not in the
    # request, so the job exists immediately after the 202.
    after = len(client.get("/api/v1/jobs?job_type=genome_upload&limit=100").json()["jobs"])
    assert after == before + 1
    job = _await_job(client, response.json()["job_id"])
    assert job["status"] == "failed", job
    assert job["error"], "a failed job must carry a readable error"
    assert "validation_error" in job["error"]
    assert "invalid nucleotide" in job["error"]
    # A staged upload that cannot become a payload is discarded, not left behind.
    assert not (get_settings().tmp_dir / upload_id).exists()


def test_app_error_code_is_prefixed_onto_the_job_error(client, monkeypatch):
    from primer3.web.errors import AppError

    upload_id = _upload_one_chunk(client, filename="prefixed.fa")
    service = get_genome_service()

    def boom(self, _upload_id: str) -> dict:
        raise AppError("Chunk data exceeds declared upload size", error_code="upload_size_exceeded")

    # Patch the class, never the shared singleton instance. ``monkeypatch``
    # records ``getattr(instance, name, sentinel)`` as the old value, which for a
    # method resolves *through the class* and yields the bound method; the undo
    # then writes that bound method into the instance ``__dict__``, where it
    # permanently shadows every later class-level patch of ``complete_upload``
    # for the rest of the session (observed: a following test's wrapped finalize
    # was never called and its job silently completed).
    monkeypatch.setattr(type(service), "complete_upload", boom)

    response = client.post(f"/api/v1/uploads/{upload_id}/complete")

    assert response.status_code == 202, response.text
    job = _await_job(client, response.json()["job_id"])
    assert job["status"] == "failed", job
    assert job["error"].startswith("upload_size_exceeded: "), job["error"]
    assert "exceeds declared upload size" in job["error"]


# ---------------------------------------------------------------------------
# cancellation
# ---------------------------------------------------------------------------
def test_worker_cancellation_checkpoint_stops_the_job(client, monkeypatch):
    """A cancel that reaches a running job stops it before any work is committed.

    Determinism: ``_complete_upload_job`` reports ``percent=10`` through
    ``job.progress.update`` *before* its first
    ``cancellation_token.check()``.  This test wraps that progress call and
    cancels the job there, so the token is provably set while the job is already
    running on an executor worker and the next statement it executes is the
    checkpoint under test.  Nothing here depends on cancel-vs-worker timing.
    """
    from primer3.web.api.v1 import genome as genome_api

    original_progress = genome_api._progress
    reached = threading.Event()

    def cancelling_progress(job, **kwargs):
        if job is not None and not reached.is_set():
            reached.set()
            job.cancel()
        return original_progress(job, **kwargs)

    monkeypatch.setattr(genome_api, "_progress", cancelling_progress)

    upload_id = _upload_one_chunk(client, filename="cancel.fa")
    response = client.post(f"/api/v1/uploads/{upload_id}/complete")
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    settled = _await_job(client, job_id)

    assert settled["status"] == "cancelled", settled
    assert settled["result"] is None
    # The checkpoint runs before finalize, so nothing was consumed or published
    # and the client can still resume the staged upload.
    staged = get_settings().tmp_dir / upload_id
    assert staged.exists(), "a checkpointed cancel must not consume the staged upload"
    assert (staged / "chunk_000000").exists()
    for meta_path in get_settings().uploads_dir.glob("*/*/meta.json"):
        assert json.loads(meta_path.read_text()).get("upload_id") != upload_id, meta_path
    client.delete(f"/api/v1/uploads/{upload_id}")


def test_cancel_queued_job_keeps_staged_chunks_and_the_upload_stays_retryable(client):
    """Cancelling a *queued* finalize keeps the uploaded bytes and can be retried.

    Determinism: every executor worker is parked on a gated blocker job before
    ``POST /complete``, so the finalize job provably sits in the pending queue
    when ``POST /jobs/{id}/cancel`` arrives. The blockers are always released
    again, so the shared module executor keeps serving later tests (the previous
    ``_stop_workers`` trick retired the workers permanently instead).

    Cancelling queued work must not delete the staged chunks. Those bytes are
    the user's expensive asset: a multi-gigabyte transfer that was already
    accepted must stay reusable, and releasing staged data is the explicit job
    of ``DELETE /api/v1/uploads/{id}``. The test therefore asserts the whole
    contract, including that a later ``POST /complete`` for the *same* upload id
    still succeeds and publishes the genome.
    """
    upload_id = _upload_one_chunk(client, filename="queued-cancel.fa")
    gate = _park_all_workers()
    try:
        response = client.post(f"/api/v1/uploads/{upload_id}/complete")
        assert response.status_code == 202, response.text
        job_id = response.json()["job_id"]
        queued = _job(client, job_id)
        assert queued["status"] in {"queued", "pending"}, queued

        cancelled = client.post(f"/api/v1/jobs/{job_id}/cancel")
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["cancelled"] is True
    finally:
        gate.set()

    job = _await_job(client, job_id)
    assert job["status"] == "cancelled", job
    assert job["result"] is None
    # The staged chunks survive the cancellation...
    staged = get_settings().tmp_dir / upload_id
    assert staged.exists(), "a queued cancel must not consume the staged upload"
    assert (staged / "chunk_000000").exists()
    # ...and no genome was published for this upload.
    for meta_path in get_settings().uploads_dir.glob("*/*/meta.json"):
        assert json.loads(meta_path.read_text()).get("upload_id") != upload_id, meta_path

    # The cancellation is not a dead end: retrying the same upload id finalizes
    # and indexes the retained chunks exactly once.
    retry = client.post(f"/api/v1/uploads/{upload_id}/complete")
    assert retry.status_code == 202, retry.text
    retried = _await_job(client, retry.json()["job_id"])
    assert retried["status"] == "completed", retried
    genome_id = retried["result"]["genome_id"]
    assert HEX64.fullmatch(genome_id), genome_id
    assert retried["result"]["index"]["indexed"] is True
    genome = client.get(f"/api/v1/genomes/{genome_id}")
    assert genome.status_code == 200, genome.text
    assert genome.json()["indexed"] is True


def test_cancel_between_finalize_and_indexing_prevents_indexing(client, monkeypatch):
    """A cancel landing after finalize still stops the indexing phase.

    Determinism: ``service.complete_upload`` is wrapped so that it cancels the
    running job *after* the real finalize has published the payload and *before*
    it returns to ``_complete_upload_job``. The next statement that runs is the
    post-finalize ``cancellation_token.check()``, so the terminal state does not
    depend on cancel-vs-worker timing. The wrapper grabs the job from the first
    ``_progress`` report the handler makes, which is emitted before finalize.

    Patch hygiene (this is what made the case order-dependent): the service is a
    process-wide singleton, and ``monkeypatch.setattr(instance, name, stub)``
    records ``getattr(instance, name, sentinel)`` as the old value -- which for a
    method resolves *through the class* and yields a bound method. The undo then
    writes that bound method into the instance ``__dict__``, where it shadows
    every later class-level patch until the process exits. So this test patches
    the class and first drops any such stale instance shadow (resolving through
    the class yields the same callable, so removing it changes no behaviour).

    The invariant is the honest one for an atomic finalize: cancellation cannot
    undo the payload storage call (it consumes the staged directory and writes
    the genome manifest with no cancellation point inside), so the payload may
    exist. What must never happen is a *finished* index. The payload is unique to
    this test, so the content-addressed genome directory it creates is touched by
    nothing else -- ``genome_meta.json`` / ``fasta_index.json`` can only have been
    written by this job's indexing phase.
    """
    from primer3.web.api.v1 import genome as genome_api

    service = get_genome_service()
    service.__dict__.pop("complete_upload", None)
    real_finalize = type(service).complete_upload
    real_progress = genome_api._progress
    reported_jobs: list = []

    def capturing_progress(job, **kwargs):
        if job is not None and job not in reported_jobs:
            reported_jobs.append(job)
        return real_progress(job, **kwargs)

    def cancelling_finalize(self, target_upload_id: str) -> dict:
        result = real_finalize(self, target_upload_id)
        assert reported_jobs, "the job never reported progress before finalize"
        for job in reported_jobs:
            job.cancel()
        return result

    monkeypatch.setattr(genome_api, "_progress", capturing_progress)
    monkeypatch.setattr(type(service), "complete_upload", cancelling_finalize)

    upload_id = _upload_one_chunk(client, payload=CANCEL_AFTER_FINALIZE_FASTA, filename="cancel-after-finalize.fa")
    response = client.post(f"/api/v1/uploads/{upload_id}/complete")
    assert response.status_code == 202, response.text

    settled = _await_job(client, response.json()["job_id"])

    assert settled["status"] == "cancelled", settled
    assert settled["result"] is None
    # Finalize did run: the staged directory was consumed exactly once and the
    # payload manifest for this upload exists. That is what makes the assertion
    # below about *indexing* rather than about "nothing happened".
    assert not (get_settings().tmp_dir / upload_id).exists()
    published = [
        meta_path
        for meta_path in get_settings().uploads_dir.glob("*/*/meta.json")
        if json.loads(meta_path.read_text()).get("upload_id") == upload_id
    ]
    assert len(published) == 1, "finalize must have published exactly one payload"
    genome_dir = published[0].parent
    assert not (genome_dir / "genome_meta.json").exists(), "a cancelled job must not index"
    assert not (genome_dir / "fasta_index.json").exists(), "a cancelled job must not index"
    file_hash = json.loads(published[0].read_text())["file_hash"]
    assert HEX64.fullmatch(file_hash), file_hash
    genome = client.get(f"/api/v1/genomes/{file_hash}")
    assert genome.status_code != 200 or genome.json().get("indexed") is not True


def test_job_reports_both_phases_through_the_executor(client):
    """The job must own progress reporting for finalize and indexing.

    ``JobExecutor`` calls the worker with ``job=``; the handler reports a
    ``finalizing`` stage before the storage call and moves to ``indexing``
    afterwards.  Observing the intermediate stage is inherently racy on a
    ~40-byte upload, so the deterministic half is the terminal snapshot plus the
    static guard that both stage labels and the cancellation check exist.
    """
    import inspect

    from primer3.web.api.v1 import genome as genome_api

    source = inspect.getsource(genome_api._complete_upload_job)
    # Two checkpoints are required: before finalize (asserted behaviourally in
    # test_worker_cancellation_checkpoint_stops_the_job) and between finalize and
    # indexing, which cannot be forced deterministically from outside without
    # replacing the storage call itself.
    assert source.count("cancellation_token.check()") == 2
    assert "stage=\"finalizing\"" in source
    assert "stage=\"indexing\"" in source

    upload_id = _upload_one_chunk(client, filename="progress.fa")
    job_id = client.post(f"/api/v1/uploads/{upload_id}/complete").json()["job_id"]
    job = _await_job(client, job_id)
    assert job["status"] == "completed", job
    assert job["progress"]["stage"] == "indexing"
    assert job["progress"]["percent"] == 100


# ---------------------------------------------------------------------------
# regression guard: the module must not import the service at call time only
# ---------------------------------------------------------------------------
def test_complete_job_function_is_module_level():
    from primer3.web.api.v1 import genome as genome_api

    assert callable(genome_api._complete_upload_job)
    assert genome_api._complete_upload_job.__module__ == "primer3.web.api.v1.genome"


def test_repeat_complete_during_chunk_cleanup_reuses_active_job(client, monkeypatch):
    """清理已移走分块、尚未写 manifest 的间隙，重复完成也须复用任务。"""
    from primer3.web.storage import uploads

    upload_id = _upload_one_chunk(client, filename="cleanup-race.fa")
    upload_dir = get_settings().tmp_dir / upload_id
    removed = threading.Event()
    release = threading.Event()
    original = uploads.shutil.rmtree

    def paused_cleanup(path, *args, **kwargs):
        if Path(path) == upload_dir:
            for chunk in upload_dir.glob("chunk_*"):
                chunk.unlink()
            removed.set()
            assert release.wait(15), "test did not release staged cleanup"
        return original(path, *args, **kwargs)

    monkeypatch.setattr(uploads.shutil, "rmtree", paused_cleanup)
    try:
        first = client.post(f"/api/v1/uploads/{upload_id}/complete")
        assert first.status_code == 202, first.text
        assert removed.wait(10), "worker never reached chunk cleanup"
        second = client.post(f"/api/v1/uploads/{upload_id}/complete")
        assert second.status_code == 202, second.text
        assert second.json()["job_id"] == first.json()["job_id"]
    finally:
        release.set()
    job = _await_job(client, first.json()["job_id"])
    assert job["status"] == "completed", job
