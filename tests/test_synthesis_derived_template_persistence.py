"""Persistence boundaries for the §E derived template.

These cover the parts of "save as a new derived template, keeping the original
data and the parent hash" that earlier rounds implemented but never exercised:
the refusal path for a cancelled run, the large-product write path, and what is
left on disk when metadata publishing fails part-way.
"""

from __future__ import annotations

import time

import pytest

PROTEIN_SHORT = "MKTAYIAKQ"


def _wait_for(client, job_id, timeout=240.0):
    deadline = time.monotonic() + timeout
    payload: dict = {}
    while time.monotonic() < deadline:
        payload = client.get(f"/api/v1/jobs/{job_id}").json()
        if payload.get("status") in {"completed", "failed", "cancelled", "interrupted"}:
            return payload
        time.sleep(0.05)
    raise AssertionError(f"job never reached a terminal state: {payload!r}")


def test_a_cancelled_run_cannot_be_saved(monkeypatch, tmp_path):
    """Cancelling is not a failure, but it still leaves nothing worth keeping.

    A partial optimiser state written to the library would look like a product
    to every later reader, which is exactly what the report exists to prevent.

    The cancellation goes through the real endpoint while the solver is held at a
    barrier. Raising `JobCancelledError` directly would not do: the executor only
    reports `cancelled` when the job's own cancellation token is set, so an
    injected exception is genuinely a `failed` run and tests nothing.
    """
    import threading

    from fastapi.testclient import TestClient

    from primer3.web.app import create_app
    from primer3.web.services import synthesis_service as service_module

    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    entered = threading.Event()
    release = threading.Event()
    real_solve = service_module.SynthesisService._solve

    def blocked_solve(self, problem, request, *, resolve):
        entered.set()
        if not release.wait(120):
            raise AssertionError("verification barrier was never released")
        return real_solve(self, problem, request, resolve=resolve)

    monkeypatch.setattr(service_module.SynthesisService, "_solve", blocked_solve)
    with TestClient(create_app()) as client:
        job_id = client.post(
            "/api/v1/synthesis/optimize",
            json={"input_kind": "protein", "sequence": PROTEIN_SHORT, "seed": 7},
        ).json()["job_id"]
        assert entered.wait(60), "the solver never reached the barrier"
        cancelled = client.post(f"/api/v1/jobs/{job_id}/cancel")
        release.set()
        assert cancelled.status_code in {200, 202}, cancelled.text
        done = _wait_for(client, job_id)
        assert done["status"] == "cancelled", done
        response = client.post(f"/api/v1/synthesis/jobs/{job_id}/save-template", json={"name": "half-done"})
        listing = client.get("/api/v1/genomes").json()["genomes"]

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "synthesis_not_savable"
    assert listing == [], "a cancelled run must leave the library empty"


def test_a_failed_metadata_publish_leaves_no_orphan_directory(monkeypatch, tmp_path):
    """The bytes and the metadata are published together or not at all.

    `list_genomes` only reports directories that carry `genome_meta.json`, so a
    directory left behind by a failed publish is invisible in the library while
    still occupying disk — and a retry after a transient error multiplies it.
    """
    from primer3.web.services.genome_service import get_genome_service

    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    service = get_genome_service()

    def fail_metadata(genome_id, info):
        raise OSError("metadata volume is read-only")

    monkeypatch.setattr(service, "_publish_genome_metadata", fail_metadata)

    with pytest.raises(OSError, match="read-only"):
        service.store_fasta("orphan-candidate", ">seq0\nACGTACGT\n")

    uploads_dir = service._uploads.storage.uploads_dir
    leftovers = [path for path in uploads_dir.glob("*/*") if path.is_dir()]
    assert leftovers == [], f"failed publish left {leftovers} behind"


def test_a_failed_rename_keeps_the_entry_that_was_already_there(monkeypatch, tmp_path):
    """Rollback must only ever remove what the failing call created.

    Content addressing makes a second save of identical bytes land on the same
    directory. If the metadata write then fails, deleting that directory would
    take out a published genome another design still references.
    """
    from primer3.web.services.genome_service import get_genome_service

    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    service = get_genome_service()
    fasta = ">seq0\nACGTACGTAC\n"
    first = service.store_fasta("shared-payload", fasta)
    names_before = sorted(entry["name"] for entry in service.list_genomes())
    assert names_before == ["shared-payload"]

    def fail_metadata(genome_id, info):
        raise OSError("metadata volume is read-only")

    monkeypatch.setattr(service, "_publish_genome_metadata", fail_metadata)
    with pytest.raises(OSError, match="read-only"):
        service.store_fasta("same-bytes-new-name", fasta)

    assert service._uploads.storage.get_path(first["genome_id"]) is not None
    assert sorted(entry["name"] for entry in service.list_genomes()) == ["shared-payload"]


def test_a_large_product_is_written_as_two_records(monkeypatch, tmp_path):
    """The long-product path must keep both records, not truncate to fit.

    A 30,000 aa product is ~90 kb; the 102 bp fixture used elsewhere never
    approaches any size boundary in the writer.
    """
    from primer3.web.services.genome_service import get_genome_service

    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    service = get_genome_service()
    baseline = "ATG" + "GCT" * 29_999 + "TAA"
    optimized = baseline[:30] + "GGC" + baseline[33:]
    fasta = (
        f">{'a' * 64} role=optimized derived_from={'b' * 64}\n{optimized}\n"
        f">{'b' * 16} role=baseline\n{baseline}\n"
    )

    result = service.store_fasta("large-derived", fasta)
    stored = service._uploads.storage.get_path(result["genome_id"])
    assert stored is not None, "the written FASTA must be retrievable by content hash"
    text = stored.read_text(encoding="utf-8")
    assert result["record_count"] == 2
    assert text.count(">") == 2
    assert "role=optimized" in text and "role=baseline" in text
    assert optimized in text and baseline in text
