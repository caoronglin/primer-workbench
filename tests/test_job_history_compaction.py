"""Regression coverage for compact, durable job history envelopes."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from primer3.web.workers.executor import JobExecutor


def _executor(tmp_path: Path, monkeypatch, **env: str) -> JobExecutor:
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return JobExecutor(max_workers=1, queue_size=1)


def test_large_result_uses_archive_and_summary_list(tmp_path, monkeypatch):
    executor = _executor(tmp_path, monkeypatch, PRIMER_JOB_HISTORY_INLINE_RESULT_BYTES="128")
    result = {"rows": [{"id": index, "sequence": "A" * 96} for index in range(20)]}
    try:
        job = executor.record_terminal(
            "batch_design",
            result=result,
            metadata={"history_label": "Batch design fixture", "owner_id": "owner-a"},
        )
        summary = executor.list_jobs(owner_id="owner-a")[0]

        assert summary["label"] == "Batch design fixture"
        assert summary["summary"]["row_count"] == 20
        assert summary["has_result"] is True
        assert "result" not in summary
        assert "metadata" not in summary
        assert summary["result_storage"]["mode"] == "gzip_json"
        assert executor._result_archive_path(job.job_id).is_file()
        assert executor.get(job.job_id, owner_id="owner-a").to_dict()["result"] == result
        assert executor.list_jobs(owner_id="owner-a", include_details=True)[0]["result"] == result
    finally:
        executor.shutdown(wait=False)

    restored = _executor(tmp_path, monkeypatch, PRIMER_JOB_HISTORY_INLINE_RESULT_BYTES="128")
    try:
        summary = restored.list_jobs(owner_id="owner-a")[0]
        assert summary["has_result"] is True
        assert summary["summary"]["row_count"] == 20
        restored_job = restored.get(job.job_id, owner_id="owner-a")
        assert restored_job is not None
        assert restored_job.to_dict()["result"] == result
    finally:
        restored.shutdown(wait=False)


def test_persisting_restored_archive_keeps_sidecar_lazy(tmp_path, monkeypatch):
    executor = _executor(tmp_path, monkeypatch, PRIMER_JOB_HISTORY_INLINE_RESULT_BYTES="128")
    result = {"rows": [{"sequence": "C" * 96} for _ in range(20)]}
    try:
        job = executor.record_terminal("batch_design", result=result)
        archive_path = executor._result_archive_path(job.job_id)
        archive_bytes = archive_path.read_bytes()
    finally:
        executor.shutdown(wait=False)

    restored = _executor(tmp_path, monkeypatch, PRIMER_JOB_HISTORY_INLINE_RESULT_BYTES="128")
    try:
        restored_job = restored.get(job.job_id)
        assert restored_job is not None
        assert restored_job.result is None
        assert restored_job._result_loader is not None

        restored._persist(restored_job)

        assert restored_job.result is None
        assert restored_job._result_loader is not None
        assert archive_path.read_bytes() == archive_bytes
        envelope = json.loads((tmp_path / "jobs" / f"{job.job_id}.json").read_text())
        assert envelope["result"] is None
        assert envelope["result_storage"]["mode"] == "gzip_json"
        assert restored_job.to_dict()["result"] == result
    finally:
        restored.shutdown(wait=False)


def test_record_cap_prunes_oldest_terminal_job_during_normal_operation(tmp_path, monkeypatch):
    executor = _executor(
        tmp_path,
        monkeypatch,
        PRIMER_JOB_TTL_HOURS="0",
        PRIMER_JOB_HISTORY_MAX_RECORDS="1",
    )
    try:
        executor.record_terminal("primer_design", result={"pair_count": 1})
        executor.record_terminal("primer_design", result={"pair_count": 2})

        records = executor.list_jobs(limit=10)
        assert len(records) == 1
        assert records[0]["summary"]["pair_count"] == 2
        assert len(list((tmp_path / "jobs").glob("*.json"))) == 1
    finally:
        executor.shutdown(wait=False)


def test_retention_only_removes_expired_terminal_envelopes(tmp_path, monkeypatch):
    jobs_dir = tmp_path / "jobs"
    jobs_dir.mkdir(parents=True)
    old = (datetime.now(UTC) - timedelta(hours=3)).isoformat()
    now = datetime.now(UTC).isoformat()

    def write_job(job_id: str, status: str, stamp: str):
        (jobs_dir / f"{job_id}.json").write_text(json.dumps({
            "job_id": job_id,
            "job_type": "primer_design",
            "status": status,
            "progress": {"percent": 0, "message": "", "stage": "", "items_processed": 0, "items_total": 0},
            "created_at": stamp,
            "completed_at": stamp if status == "completed" else None,
            "metadata": {},
        }), encoding="utf-8")

    write_job("expired-terminal", "completed", old)
    write_job("active-record", "running", now)
    (jobs_dir / "legacy-no-completed-at.json").write_text(json.dumps({
        "job_id": "legacy-no-completed-at",
        "job_type": "primer_design",
        "status": "completed",
        "created_at": old,
        "metadata": {},
    }), encoding="utf-8")
    executor = _executor(tmp_path, monkeypatch, PRIMER_JOB_TTL_HOURS="1")
    try:
        assert not (jobs_dir / "expired-terminal.json").exists()
        assert (jobs_dir / "active-record.json").exists()
        assert (jobs_dir / "legacy-no-completed-at.json").exists()
        restored = executor.get("active-record")
        assert restored is not None
        assert restored.status == "interrupted"
    finally:
        executor.shutdown(wait=False)
