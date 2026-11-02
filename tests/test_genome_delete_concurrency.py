"""Delete-vs-design concurrency protection for genome references.

The library previously deleted the payload and the metadata with no check
whether a background job was still reading those bytes. These tests pin the
reader-reference contract: a job that carries a genome_id holds the reference
for as long as it runs, and deletion inside that window must fail loudly with
409 and the offending job ids rather than succeed and break the reader.
"""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from primer3.web import create_app
from primer3.web.errors import ResourceBusyError
from primer3.web.genome.references import GenomeReferenceRegistry


def _wait_until(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


GENOME_A = "a" * 64
GENOME_B = "b" * 64
CONTENT_ID = "c" * 64


class TestRegistryPrimitives:
    def test_a_free_reference_does_not_block_a_delete(self):
        registry = GenomeReferenceRegistry()
        with registry.begin_delete(GENOME_A):
            pass  # No reader, so the delete window opens and closes cleanly.

    def test_a_reader_blocks_the_delete_with_its_job_id(self):
        registry = GenomeReferenceRegistry()
        with registry.reference(GENOME_A, "blast", job_id="job-7"):
            with pytest.raises(ResourceBusyError) as excinfo:
                with registry.begin_delete(GENOME_A):
                    pass
        assert excinfo.value.details["job_ids"] == ["job-7"]

    def test_releasing_the_reader_reopens_the_delete_window(self):
        registry = GenomeReferenceRegistry()
        with registry.reference(GENOME_A, "blast", job_id="job-7"):
            pass
        with registry.begin_delete(GENOME_A):
            pass

    def test_a_reader_does_not_block_a_different_genome(self):
        registry = GenomeReferenceRegistry()
        with registry.reference(GENOME_A, "blast", job_id="job-7"):
            with registry.begin_delete(GENOME_B):
                pass

    def test_two_readers_are_both_reported(self):
        registry = GenomeReferenceRegistry()
        with registry.reference(GENOME_A, "blast", job_id="job-7"), registry.reference(GENOME_A, "bowtie", job_id="job-8"):
            with pytest.raises(ResourceBusyError) as excinfo:
                with registry.begin_delete(GENOME_A):
                    pass
        assert sorted(excinfo.value.details["job_ids"]) == ["job-7", "job-8"]

    def test_a_reader_registered_while_a_delete_is_running_still_sees_the_delete(self):
        # The delete window is a mutex, not a flag: a reader that arrives during
        # it must fail fast rather than read bytes that are about to vanish.
        registry = GenomeReferenceRegistry()
        failure = {}

        def late_reader():
            try:
                with registry.reference(GENOME_A, "blast", job_id="job-9"):
                    pass
            except ResourceBusyError as exc:
                failure["exc"] = exc

        with registry.begin_delete(GENOME_A):
            thread = threading.Thread(target=late_reader)
            thread.start()
            thread.join()
        assert isinstance(failure.get("exc"), ResourceBusyError)

    def test_a_second_delete_does_not_enter_or_release_the_first_window(self):
        registry = GenomeReferenceRegistry()
        with registry.begin_delete(GENOME_A):
            with pytest.raises(ResourceBusyError) as excinfo:
                with registry.begin_delete(GENOME_A):
                    pytest.fail("overlapping delete entered the protected window")
            assert excinfo.value.details["operation"] == "delete"
            assert excinfo.value.details["job_ids"] == []
            with pytest.raises(ResourceBusyError):
                with registry.reference(GENOME_A, "late-reader"):
                    pytest.fail("competing delete released the first window")
            with registry.begin_delete(GENOME_B):
                pass
        with registry.reference(GENOME_A, "after-delete"):
            pass

    def test_a_failed_delete_releases_only_its_own_window(self):
        registry = GenomeReferenceRegistry()
        with pytest.raises(RuntimeError), registry.begin_delete(GENOME_A):
            raise RuntimeError("delete body failed")
        with registry.reference(GENOME_A, "after-failure"):
            pass
        with registry.begin_delete(GENOME_A):
            pass

    def test_a_reader_never_leaks_its_slot_when_the_body_raises(self):
        registry = GenomeReferenceRegistry()
        with pytest.raises(RuntimeError), registry.reference(GENOME_A, "blast", job_id="job-7"):
            raise RuntimeError("boom")
        assert registry.readers(GENOME_A) == {}
        with registry.begin_delete(GENOME_A):
            pass


class TestGenomeIdFromMetadata:
    """Content-addressed uploads name their genome by file hash.

    Uploads are stored under ``uploads/<hash[:2]>/<hash>`` and the API returns
    that digest as ``genome_id``, so an index job carrying only ``file_hash``
    is reading exactly the genome a DELETE targets.
    """

    def test_file_hash_names_the_genome(self):
        assert GenomeReferenceRegistry.genome_id_from_metadata({"file_hash": GENOME_A}) == GENOME_A

    def test_an_explicit_genome_id_wins_over_file_hash(self):
        metadata = {"genome_id": GENOME_A, "file_hash": GENOME_B}
        assert GenomeReferenceRegistry.genome_id_from_metadata(metadata) == GENOME_A
        # Order in the dict must not change the documented precedence.
        metadata = {"file_hash": GENOME_B, "genome_id": GENOME_A}
        assert GenomeReferenceRegistry.genome_id_from_metadata(metadata) == GENOME_A

    def test_unrelated_metadata_does_not_name_a_genome(self):
        assert GenomeReferenceRegistry.genome_id_from_metadata({"resource_id": GENOME_A}) is None
        assert GenomeReferenceRegistry.genome_id_from_metadata({"filename": "genome.fa"}) is None
        assert GenomeReferenceRegistry.genome_id_from_metadata(None) is None


@pytest.fixture
def client_with_genome(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def _register_genome(client, genome_id=CONTENT_ID):
    """Create a real genome directory with a metadata file on disk.

    `get_genome_info` treats the directory as authoritative, so a genome that
    only existed in the in-memory cache would 404 on delete and prove nothing.
    """
    import json

    from primer3.web.services.genome_service import get_genome_service

    service = get_genome_service()
    genome_dir = service._uploads.genome_dir(genome_id)
    genome_dir.mkdir(parents=True, exist_ok=True)
    (genome_dir / "genome_meta.json").write_text(
        json.dumps(
            {
                "genome_id": genome_id,
                "name": "Concurrency genome",
                "format": "fasta",
                "indexed": True,
                "sequence_count": 1,
            }
        ),
        encoding="utf-8",
    )
    service._list_cache = None
    return genome_id


class TestDeleteEndpointContract:
    def test_a_competing_delete_returns_409_until_the_first_delete_finishes(self, client_with_genome, monkeypatch):
        from concurrent.futures import ThreadPoolExecutor

        from primer3.web.services.genome_service import get_genome_service

        genome_id = _register_genome(client_with_genome)
        service = get_genome_service()
        genome_dir = service._uploads.genome_dir(genome_id)
        original_delete = service._uploads.delete_genome
        entered = threading.Event()
        release = threading.Event()

        def paused_delete(identifier):
            if not entered.is_set():
                entered.set()
                assert release.wait(10), "test never released the first deletion"
            return original_delete(identifier)

        monkeypatch.setattr(service._uploads, "delete_genome", paused_delete)
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(client_with_genome.delete, f"/api/v1/genomes/{genome_id}")
            try:
                assert entered.wait(5), "first deletion never entered storage"
                second = client_with_genome.delete(f"/api/v1/genomes/{genome_id}")
                assert second.status_code == 409, second.text
                assert second.json()["error"]["code"] == "resource_busy"
                assert second.json()["error"]["details"]["job_ids"] == []
                assert genome_dir.exists(), "competing delete removed the payload"
                with pytest.raises(ResourceBusyError):
                    with client_with_genome.app.state.genome_references.reference(genome_id, "probe"):
                        pytest.fail("reader entered during storage deletion")
            finally:
                release.set()
                completed = first.result(timeout=5)
        assert completed.status_code == 200, completed.text
        assert completed.json()["deleted"] is True
        assert not genome_dir.exists()

    def test_deleting_an_unreferenced_genome_still_works(self, client_with_genome):
        genome_id = _register_genome(client_with_genome)
        registry = client_with_genome.app.state.genome_references
        with registry.reference(genome_id, "test", job_id="job-a"):
            pass
        response = client_with_genome.request("DELETE", f"/api/v1/genomes/{genome_id}")
        assert response.status_code in (200, 404)

    def test_delete_during_an_active_job_returns_409_with_the_job_id(self, client_with_genome):
        genome_id = _register_genome(client_with_genome)
        registry = client_with_genome.app.state.genome_references
        with registry.reference(genome_id, "blast", job_id="job-busy"):
            response = client_with_genome.request("DELETE", f"/api/v1/genomes/{genome_id}")
        assert response.status_code == 409
        body = response.json()
        assert body["status"] == "error"
        assert body["error"]["code"] == "resource_busy"
        assert "job-busy" in body["error"]["details"]["job_ids"]
        # The genome must still be listed: a refused delete may not look like a
        # successful one in the library view.
        assert genome_id in {item["genome_id"] for item in client_with_genome.get("/api/v1/genomes").json()["genomes"]}

    def test_a_background_job_holds_the_reference_while_it_runs(self, client_with_genome):
        genome_id = _register_genome(client_with_genome)
        executor = client_with_genome.app.state.executor
        started = threading.Event()

        def slow_job(job=None, **kwargs):
            started.set()
            time.sleep(0.4)
            return {"ok": True}

        executor.submit("index", slow_job, metadata={"genome_id": genome_id, "seqid": "chr1"})
        assert started.wait(5), "job never started"
        try:
            response = client_with_genome.request("DELETE", f"/api/v1/genomes/{genome_id}")
            assert response.status_code == 409
        finally:
            executor.wait_for_idle(timeout=10) if hasattr(executor, "wait_for_idle") else None
        # Once the job is gone the same delete must succeed.
        assert _wait_until(lambda: client_with_genome.request("DELETE", f"/api/v1/genomes/{genome_id}").status_code != 409)
        assert genome_id not in {item["genome_id"] for item in client_with_genome.get("/api/v1/genomes").json()["genomes"]}

    def test_a_file_hash_job_holds_the_reference_while_it_runs(self, client_with_genome):
        # Upload indexing jobs carry only ``metadata={"file_hash": ...}`` but the
        # API exposes that same hash as ``genome_id``; the delete guard must
        # resolve it, or a DELETE deletes the payload under the running job.
        genome_id = _register_genome(client_with_genome)
        registry = client_with_genome.app.state.genome_references
        executor = client_with_genome.app.state.executor
        started = threading.Event()
        release = threading.Event()

        def blocked_index_job(job=None, **kwargs):
            started.set()
            assert release.wait(10), "test never released the index job"
            return {"indexed": True}

        executor.submit("index", blocked_index_job, metadata={"file_hash": genome_id}, priority="background")
        assert started.wait(5), "job never started"
        try:
            assert registry.readers(genome_id), "file_hash job did not hold the genome reference"
            response = client_with_genome.request("DELETE", f"/api/v1/genomes/{genome_id}")
            assert response.status_code == 409, response.text
            assert response.json()["error"]["details"]["job_ids"], "409 did not name the blocking job"
        finally:
            release.set()
        # The reference is released when the job exits, so the same delete that
        # was refused above now succeeds.
        assert _wait_until(lambda: not registry.readers(genome_id), timeout=10), "job leaked its reference"
        response = client_with_genome.request("DELETE", f"/api/v1/genomes/{genome_id}")
        assert response.status_code == 200, response.text
        assert response.json()["deleted"] is True
        assert genome_id not in {item["genome_id"] for item in client_with_genome.get("/api/v1/genomes").json()["genomes"]}
