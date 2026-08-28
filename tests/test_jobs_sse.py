"""Regression tests for the named job SSE wire contract."""
import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

import primer3.web.api.v1.jobs as jobs_api
from primer3.web import create_app


class _CompletedJob:
    job_id = "sse-test"
    status = "completed"
    def subscribe(self, callback): pass
    def unsubscribe(self, callback): pass
    def to_dict(self):
        return {"job_id": "sse-test", "job_type": "test", "status": "completed",
                "progress": {"percent": 100, "message": "Completed", "stage": "",
                             "items_processed": 1, "items_total": 1},
                "created_at": datetime.now(timezone.utc).isoformat(),
                "started_at": None, "completed_at": None, "result": {"ok": True},
                "error": None, "metadata": {}}


class _Repo:
    def get_job(self, job_id, owner_id=None):
        return _CompletedJob() if job_id == "sse-test" else None


def test_sse_named_terminal_contract(monkeypatch):
    monkeypatch.setattr(jobs_api, "get_job_repository", lambda: _Repo())
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/jobs/sse-test/events")
    assert response.headers["content-type"].startswith("text/event-stream")
    blocks = [b for b in response.text.split("\n\n") if b]
    assert len(blocks) == 2
    assert blocks[0].startswith("event: status\ndata: ")
    assert blocks[1].startswith("event: completed\ndata: ")
    payload = json.loads(blocks[1].split("data: ", 1)[1])
    assert payload["status"] == "completed"
    assert payload["job_id"] == "sse-test"



def test_queue_status_endpoint_exposes_scheduler_metrics(monkeypatch):
    class _QueueExecutor:
        @staticmethod
        def queue_stats():
            return {
                "max_workers": 4,
                "queue_size": 32,
                "capacity": 36,
                "queued": 3,
                "running": 4,
                "in_flight": 7,
                "available_slots": 29,
                "accepting": True,
                "resources": {},
            }

    class _QueueRepo:
        executor = _QueueExecutor()

    monkeypatch.setattr(jobs_api, "get_job_repository", lambda: _QueueRepo())
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/jobs/queue")
    assert response.status_code == 200
    assert response.json()["queued"] == 3
    assert response.json()["capacity"] == 36


def test_concurrent_persistence_uses_unique_temp_files(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from primer3.web.workers.executor import JobExecutor

    ex = object.__new__(JobExecutor)
    ex._jobs_dir = tmp_path
    job = _CompletedJob()
    # Exercise simultaneous writers; final file must always be valid JSON and
    # no temporary artifacts may remain.
    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(lambda _: ex._persist(job), range(100)))
    data = json.loads((tmp_path / "sse-test.json").read_text())
    assert data["job_id"] == "sse-test"
    assert not list(tmp_path.glob("*.json.tmp"))


def test_request_body_limit_rejects_oversized_multipart(monkeypatch, tmp_path):
    """The real ASGI body guard rejects oversized requests before handlers."""
    monkeypatch.setenv("PRIMER_MAX_UPLOAD_SIZE", "64")
    monkeypatch.setenv("PRIMER_MAX_PARSE_SIZE", "64")
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    with TestClient(create_app()) as client:
        response = client.post("/api/v1/genomes", files={"file": ("x.fa", b">x\n" + b"A" * 256, "text/plain")})
    assert response.status_code == 413


def test_upload_storage_stream_limit_rejects_oversized_content(tmp_path, monkeypatch):
    from io import BytesIO

    from primer3.web.storage.uploads import UploadStorage
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PRIMER_MAX_UPLOAD_SIZE", "8")
    monkeypatch.setenv("PRIMER_MAX_PARSE_SIZE", "8")
    storage = UploadStorage(tmp_path)
    try:
        storage.save_stream("x.bin", BytesIO(b"123456789"), "application/octet-stream")
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 413
    else:
        raise AssertionError("oversized stream was accepted")


def test_concurrent_chunks_cannot_bypass_declared_quota(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from primer3.web.storage.uploads import UploadStorage

    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PRIMER_MAX_UPLOAD_SIZE", "32")
    monkeypatch.setenv("PRIMER_MAX_PARSE_SIZE", "32")
    storage = UploadStorage(tmp_path / "uploads")
    meta = storage.init_upload("quota.bin", 8)
    def put(index):
        try:
            storage.write_chunk(meta["upload_id"], index, b"12345678")
            return True
        except Exception:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(put, (0, 1)))
    assert sum(results) == 1
    assert not storage._upload_locks
