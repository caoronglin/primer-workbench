"""Job executor with thread pool, progress tracking, and cancellation."""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable

from ..errors import AppError
from ..settings import get_settings
from ..storage import get_jobs_dir
from ..job_owner import current_job_owner

logger = logging.getLogger(__name__)


class CancellationToken:
    """Thread-safe cancellation token."""

    def __init__(self):
        self._cancelled = threading.Event()

    def cancel(self):
        self._cancelled.set()

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def check(self):
        if self.cancelled:
            raise AppError("Operation cancelled", status_code=409, error_code="cancelled")


class ProgressReporter:
    """Reports progress for a job."""

    def __init__(self, job_id: str, on_update: Callable | None = None):
        self.job_id = job_id
        self._on_update = on_update
        self._lock = threading.Lock()
        self._percent = 0.0
        self._message = ""
        self._stage = ""
        self._items_processed = 0
        self._items_total = 0

    def update(self, percent: float | None = None, message: str = "", stage: str = "",
               items_processed: int | None = None, items_total: int | None = None):
        with self._lock:
            if percent is not None:
                self._percent = max(0, min(100, percent))
            if message:
                self._message = message
            if stage:
                self._stage = stage
            if items_processed is not None:
                self._items_processed = items_processed
            if items_total is not None:
                self._items_total = items_total
            data = self.to_dict()
        if self._on_update:
            try:
                self._on_update(self.job_id, data)
            except Exception:
                pass

    def to_dict(self) -> dict:
        return {
            "percent": self._percent,
            "message": self._message,
            "stage": self._stage,
            "items_processed": self._items_processed,
            "items_total": self._items_total,
        }

    def restore(self, data: dict | None):
        """Restore a persisted progress snapshot without emitting an update."""
        data = data or {}
        with self._lock:
            try:
                self._percent = max(0.0, min(100.0, float(data.get("percent", 0))))
            except (TypeError, ValueError):
                self._percent = 0.0
            self._message = str(data.get("message") or "")
            self._stage = str(data.get("stage") or "")
            self._items_processed = int(data.get("items_processed") or 0)
            self._items_total = int(data.get("items_total") or 0)


class Job:
    """Represents an async job."""

    def __init__(self, job_id: str, job_type: str, metadata: dict | None = None):
        self.job_id = job_id
        self.job_type = job_type
        self.status = "pending"
        self.progress = ProgressReporter(job_id)
        self.created_at = datetime.now(timezone.utc)
        self.started_at: datetime | None = None
        self.completed_at: datetime | None = None
        self.result: Any = None
        self.error: str | None = None
        self.metadata: dict = metadata or {}
        self._token = CancellationToken()
        self._future: Future | None = None
        self._subscribers: list[Callable] = []
        self._lock = threading.Lock()

        # Wire progress to persist
        self.progress._on_update = self._on_progress

    def subscribe(self, callback: Callable):
        """Subscribe to progress updates (for SSE)."""
        with self._lock:
            self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable):
        with self._lock:
            self._subscribers = [s for s in self._subscribers if s != callback]

    def _on_progress(self, job_id: str, data: dict):
        with self._lock:
            subs = list(self._subscribers)
        for cb in subs:
            try:
                cb(data)
            except Exception:
                pass

    @property
    def cancellation_token(self) -> CancellationToken:
        return self._token

    def cancel(self):
        self._token.cancel()
        if self._future and not self._future.done():
            self._future.cancel()

    def to_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "job_type": self.job_type,
            "status": self.status,
            "progress": self.progress.to_dict(),
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "result": self.result,
            "error": self.error,
            "metadata": self.metadata,
        }


class JobExecutor:
    """Thread pool job executor."""

    def __init__(self, max_workers: int | None = None):
        settings = get_settings()
        self._max_workers = max_workers or settings.max_workers
        self._pool = ThreadPoolExecutor(max_workers=self._max_workers, thread_name_prefix="primer-job")
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._jobs_dir = get_jobs_dir()
        self._jobs_dir.mkdir(parents=True, exist_ok=True)
        self._load_persisted_jobs()

    def _load_persisted_jobs(self):
        """Load persisted jobs and make interrupted work visible after restart."""
        recoverable_statuses = {"pending", "queued", "running", "starting", "processing"}
        restorable_statuses = {"completed", "failed", "cancelled", "interrupted", *recoverable_statuses}
        for jf in self._jobs_dir.glob("*.json"):
            try:
                with open(jf) as f:
                    data = json.load(f)
                if data.get("status") not in restorable_statuses:
                    continue
                job_id = data["job_id"]
                original_status = data.get("status")
                job = Job(job_id, data["job_type"], metadata=data.get("metadata", {}))
                job.status = original_status
                job.created_at = datetime.fromisoformat(data["created_at"])
                if data.get("started_at"):
                    job.started_at = datetime.fromisoformat(data["started_at"])
                if data.get("completed_at"):
                    job.completed_at = datetime.fromisoformat(data["completed_at"])
                job.progress.restore(data.get("progress"))
                job.result = data.get("result")
                job.error = data.get("error")
                recovered = original_status in recoverable_statuses
                if recovered:
                    job.status = "interrupted"
                    job.error = "The server restarted before this job completed."
                    job.completed_at = datetime.now(timezone.utc)
                    job.metadata = {
                        **job.metadata,
                        "recovery": "process_restarted",
                        "previous_status": original_status,
                    }
                    job.progress.restore({
                        **job.progress.to_dict(),
                        "message": "Interrupted after server restart",
                    })
                with self._lock:
                    self._jobs[job_id] = job
                if recovered:
                    self._persist(job)
            except Exception:
                logger.warning("Failed to restore persisted job %s", jf, exc_info=True)

    def submit(self, job_type: str, func: Callable, *, metadata: dict | None = None, **kwargs) -> Job:
        """Submit a new job. func receives (job: Job, **kwargs)."""
        job_id = str(uuid.uuid4())
        job_metadata = dict(metadata or {})
        owner_id = current_job_owner()
        if owner_id:
            job_metadata.setdefault("owner_id", owner_id)
        job = Job(job_id, job_type, metadata=job_metadata)

        def run_job():
            job.status = "running"
            job.started_at = datetime.now(timezone.utc)
            self._persist(job)
            try:
                result = func(job=job, **kwargs)
                if not job._token.cancelled:
                    job.status = "completed"
                    job.result = result
                    job.progress.update(percent=100, message="Completed")
            except Exception as e:
                if job._token.cancelled:
                    job.status = "cancelled"
                else:
                    job.status = "failed"
                    job.error = str(e)
                    logger.exception("Job %s failed: %s", job_id, e)
            finally:
                job.completed_at = datetime.now(timezone.utc)
                self._persist(job)

        # Register and persist the pending record before starting the worker.
        # Otherwise a very fast job can persist its completed result first, then
        # this submitter thread can overwrite it with the stale pending snapshot.
        with self._lock:
            self._jobs[job_id] = job
        self._persist(job)

        job._future = self._pool.submit(run_job)
        return job

    def record_terminal(
        self,
        job_type: str,
        *,
        status: str = "completed",
        result: Any = None,
        error: str | None = None,
        metadata: dict | None = None,
        progress: dict | None = None,
    ) -> Job:
        """Persist a synchronously completed operation in the job history."""
        if status not in {"completed", "failed", "cancelled", "interrupted"}:
            raise ValueError(f"Unsupported terminal job status: {status}")
        now = datetime.now(timezone.utc)
        job_metadata = dict(metadata or {})
        owner_id = current_job_owner()
        if owner_id:
            job_metadata.setdefault("owner_id", owner_id)
        job = Job(str(uuid.uuid4()), job_type, metadata=job_metadata)
        job.status = status
        job.started_at = now
        job.completed_at = now
        job.result = result
        job.error = error
        snapshot = dict(progress or {})
        snapshot.setdefault("percent", 100 if status == "completed" else 0)
        snapshot.setdefault("message", status.capitalize())
        job.progress.restore(snapshot)
        with self._lock:
            self._jobs[job.job_id] = job
        self._persist(job)
        return job

    def get(self, job_id: str, owner_id: str | None = None) -> Job | None:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None or (owner_id is not None and job.metadata.get("owner_id") != owner_id):
            return None
        return job

    def list_jobs(self, job_type: str | None = None, status: str | None = None, limit: int = 50, owner_id: str | None = None) -> list[dict]:
        with self._lock:
            jobs = list(self._jobs.values())
        jobs.sort(key=lambda j: j.created_at, reverse=True)
        result = []
        for job in jobs:
            if job_type and job.job_type != job_type:
                continue
            if status and job.status != status:
                continue
            if owner_id is not None and job.metadata.get("owner_id") != owner_id:
                continue
            result.append(job.to_dict())
            if len(result) >= limit:
                break
        return result

    def cancel(self, job_id: str, owner_id: str | None = None) -> bool:
        job = self.get(job_id, owner_id=owner_id)
        if not job:
            return False
        job.cancel()
        return True

    def _persist(self, job: Job):
        """Persist job metadata to disk."""
        try:
            path = self._jobs_dir / f"{job.job_id}.json"
            # Replace atomically so a crash cannot leave truncated JSON that
            # prevents all persisted jobs from loading on the next startup.
            # Each writer gets a unique temporary path; a fixed sibling .tmp
            # allows concurrent progress/final writers to truncate each other.
            fd, tmp_name = tempfile.mkstemp(
                dir=self._jobs_dir, prefix=f".{job.job_id}.", suffix=".json.tmp"
            )
            try:
                with os.fdopen(fd, "w") as f:
                    json.dump(job.to_dict(), f, default=str)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp_name, path)
            finally:
                try:
                    os.unlink(tmp_name)
                except FileNotFoundError:
                    pass
        except Exception:
            logger.warning("Failed to persist job %s", job.job_id)

    def shutdown(self, wait: bool = True):
        self._pool.shutdown(wait=wait)
        global _executor
        if _executor is self:
            _executor = None


# Global executor
_executor: JobExecutor | None = None


def get_executor() -> JobExecutor:
    global _executor
    if _executor is None:
        _executor = JobExecutor()
    return _executor
