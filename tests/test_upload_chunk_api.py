from __future__ import annotations

from types import SimpleNamespace

from primer3.web.repositories.upload_repository import get_upload_repository
from primer3.web.settings import get_settings


def test_chunk_endpoint_accepts_a_bounded_raw_body(client):
    init = client.post("/api/v1/uploads", data={"filename": "reference.fa", "file_size": 8})
    assert init.status_code == 200
    init_data = init.json()
    upload_id = init_data["upload_id"]
    assert init_data["chunk_size"] == get_settings().chunk_size

    response = client.post(
        f"/api/v1/uploads/{upload_id}/chunks?chunk_index=0",
        content=b">chr1\nA",
        headers={"x-chunk-sha256": "afd38ef74f15c9984de8d1816f12c3ed4a466e0203220b881bb4e5883c21278d"},
    )

    assert response.status_code == 200
    assert response.json()["chunks"] == [0]


def test_chunk_endpoint_rejects_oversized_raw_body_before_storage(client):
    chunk_size = get_settings().chunk_size
    init = client.post("/api/v1/uploads", data={"filename": "reference.fa", "file_size": chunk_size + 1})
    assert init.status_code == 200
    upload_id = init.json()["upload_id"]

    response = client.post(
        f"/api/v1/uploads/{upload_id}/chunks?chunk_index=0",
        content=b"A" * (chunk_size + 1),
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_cancel_chunk_upload_removes_staged_data(client):
    init = client.post("/api/v1/uploads", data={"filename": "reference.fa", "file_size": 8})
    upload_id = init.json()["upload_id"]
    storage = get_upload_repository().storage
    chunk = client.post(f"/api/v1/uploads/{upload_id}/chunks?chunk_index=0", content=b">chr1\nA")
    assert chunk.status_code == 200
    assert (storage.tmp_dir / upload_id / "chunk_000000").exists()

    response = client.delete(f"/api/v1/uploads/{upload_id}")

    assert response.status_code == 200
    assert response.json() == {"deleted": True}
    assert not (storage.tmp_dir / upload_id).exists()
    assert client.delete(f"/api/v1/uploads/{upload_id}").json() == {"deleted": False}


def test_chunk_completion_returns_202_and_queues_one_finalize_job(client, tmp_path, monkeypatch):
    """``/complete`` must answer 202 immediately with one finalize+index job.

    This replaces the old synchronous assertion (200 + ``{upload,
    index_job, genome_id}``): finalize now runs inside the same background job
    as indexing, so the endpoint no longer returns a genome id and the executor
    must receive the module-level ``_complete_upload_job`` handler with an
    upload-scoped dedupe key.
    """
    from primer3.web.api.v1 import genome as genome_api
    from primer3.web.repositories.upload_repository import UploadRepository
    from primer3.web.services.genome_service import GenomeService
    from primer3.web.storage.uploads import UploadStorage

    storage = UploadStorage(tmp_path / "storage")
    repository = UploadRepository(storage)
    service = GenomeService(upload_repo=repository)
    queued = {}

    class Executor:
        def reuse_active(self, kind, dedupe_key):
            return None

        def submit(self, kind, worker, **kwargs):
            queued.update({"kind": kind, "worker": worker, **kwargs})
            return SimpleNamespace(job_id="finalize-job", status="queued")

    monkeypatch.setattr(genome_api, "get_upload_repository", lambda: repository)
    monkeypatch.setattr(genome_api, "get_genome_service", lambda: service)
    monkeypatch.setattr(genome_api, "get_executor", lambda: Executor())

    fasta = b">chr1\nACGT\n"
    init = client.post("/api/v1/uploads", data={"filename": "reference.fa", "file_size": len(fasta)})
    assert init.status_code == 200
    upload_id = init.json()["upload_id"]
    chunk = client.post(f"/api/v1/uploads/{upload_id}/chunks?chunk_index=0", content=fasta)
    assert chunk.status_code == 200
    assert chunk.json()["received_bytes"] == len(fasta)

    completed = client.post(f"/api/v1/uploads/{upload_id}/complete")
    assert completed.status_code == 202
    result = completed.json()
    assert result == {
        "job_id": "finalize-job",
        "status": "queued",
        "upload_id": upload_id,
        "phase": "finalizing",
    }
    # One job does finalize *and* indexing; no second submission and no
    # synchronous genome id anywhere in the response.
    assert queued["kind"] == "genome_upload"
    assert queued["worker"] is genome_api._complete_upload_job
    assert queued["upload_id"] == upload_id
    assert queued["dedupe_key"] == f"upload-finalize:{upload_id}"
    assert queued["metadata"]["upload_id"] == upload_id
    assert queued["metadata"]["filename"] == "reference.fa"
    # The staged chunks are still on disk: finalize is the job's first step, not
    # part of the request.
    assert (storage.tmp_dir / upload_id / "chunk_000000").read_bytes() == fasta
    assert not (storage.tmp_dir / upload_id / "final").exists()

    # A second complete while that job is active reuses it (executor dedupe is
    # simulated here by the stub, so assert the key is stable and identical).
    second = client.post(f"/api/v1/uploads/{upload_id}/complete")
    assert second.status_code == 202
    assert second.json()["job_id"] == "finalize-job"
    assert queued["dedupe_key"] == f"upload-finalize:{upload_id}"



def test_direct_gzip_upload_with_mid_stream_corruption_is_a_422(client):
    """A corrupt deflate body used to escape as ``zlib.error`` -> HTTP 500."""
    import gzip

    plain = b">chr1\n" + b"ACGT" * 1024 + b"\n"
    packed = bytearray(gzip.compress(plain, compresslevel=1))
    for offset in (20, 40, 60):
        if offset < len(packed):
            packed[offset] ^= 0xFF

    response = client.post(
        "/api/v1/uploads",
        files={"file": ("corrupt-body.fasta.gz", bytes(packed), "application/gzip")},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
