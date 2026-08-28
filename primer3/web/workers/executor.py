"""Bounded, resource-aware job scheduler with progress tracking and cancellation."""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import uuid
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
from time import monotonic
from typing import Any, Callable

from ..errors import AppError, JobQueueFullError
from ..job_owner import current_job_owner
from ..settings import get_settings
from ..storage import get_jobs_dir

logger = logging.getLogger(__name__)

_TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled", "interrupted"})
_RESOURCE_BY_JOB_TYPE = {
    "batch_design": "cpu",
    "primer_design": "cpu",
    "promoter_design": "cpu",
    "specificity_check": "external",
    "genome_upload": "io",
    "genome_resource_install": "io",
    "annotation_upload": "io",
}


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
        self._lock = threading.RLock()
        self._percent = 0.0
        self._message = ""
        self._stage = ""
        self._items_processed = 0
        self._items_total = 0

    def update(
        self,
        percent: float | None = None,
        message: str = "",
        stage: str = "",
        items_processed: int | None = None,
        items_total: int | None = None,
    ):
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
                # A progress subscriber must never stop the worker.
                pass

    def to_dict(self) -> dict:
        with self._lock:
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
            try:
                self._items_processed = int(data.get("items_processed") or 0)
            except (TypeError, ValueError):
                self._items_processed = 0
            try:
                self._items_total = int(data.get("items_total") or 0)
            except (TypeError, ValueError):
                self._items_total = 0


class Job:
    """Represents an async job with a thread-safe lifecycle snapshot."""

    def __init__(
        self,
        job_id: str,
        job_type: str,
        metadata: dict | None = None,
        resource_class: str = "cpu",
    ):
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
        self.resource_class = resource_class
        self.queue_position: int | None = None
        self._token = CancellationToken()
        self._future: Future | None = None
        self._subscribers: list[Callable] = []
        self._lock = threading.RLock()
        self._persist_lock = threading.Lock()
        self._progress_persist_lock = threading.Lock()
        self._last_progress_persist = 0.0
        self._persist_hook: Callable[["Job", dict], None] | None = None
        self._cancel_hook: Callable[["Job"], None] | None = None

        # Wire progress to subscribers and the executor's throttled persistence hook.
        self.progress._on_update = self._on_progress

    def subscribe(self, callback: Callable):
        """Subscribe to progress updates (for SSE)."""
        with self._lock:
            if callback not in self._subscribers:
                self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable):
        with self._lock:
            self._subscribers = [s for s in self._subscribers if s != callback]

    def _on_progress(self, job_id: str, data: dict):
        with self._lock:
            subscribers = list(self._subscribers)
            persist_hook = self._persist_hook
        for callback in subscribers:
            try:
                callback(data)
            except Exception:
                pass
        if persist_hook:
            try:
                persist_hook(self, data)
            except Exception:
                # Progress persistence is best effort and cannot break a job.
                pass

    @property
    def cancellation_token(self) -> CancellationToken:
        return self._token

    def cancel(self) -> bool:
        """Request cancellation and atomically cancel work that has not started."""
        with self._lock:
            if self.status in _TERMINAL_STATUSES:
                return False
            self._token.cancel()
            queued = self.status in {"pending", "queued"}
            if queued:
                self.status = "cancelled"
                self.completed_at = datetime.now(timezone.utc)
            future = self._future
            cancel_hook = self._cancel_hook
        if queued:
            self.progress.update(message="Cancelled")
        if future and not future.done():
            # This succeeds for a queued Future and is harmless if the worker won
            # the race and already transitioned it to running.
            future.cancel()
        if cancel_hook:
            try:
                cancel_hook(self)
            except Exception:
                logger.debug("Failed to remove cancelled job %s from queue", self.job_id, exc_info=True)
        return True

    def to_dict(self) -> dict:
        with self._lock:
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
                "metadata": dict(self.metadata),
                "resource_class": self.resource_class,
                "queue_position": self.queue_position,
            }


@dataclass(frozen=True)
class _WorkItem:
    job: Job
    func: Callable
    kwargs: dict[str, Any]
    resource_class: str


class BoundedThreadPoolExecutor(ThreadPoolExecutor):
    """ThreadPoolExecutor with non-blocking, bounded admission."""

    def __init__(self, max_workers: int, queue_size: int):
        if max_workers < 1:
            raise ValueError("max_workers must be at least 1")
        if queue_size < 0:
            raise ValueError("queue_size must not be negative")
        super().__init__(max_workers=max_workers, thread_name_prefix="primer-io")
        self._queue_size = queue_size
        self._capacity = max_workers + queue_size
        self._slots = threading.BoundedSemaphore(self._capacity)
        self._in_flight = 0
        self._admission_lock = threading.Lock()
        self._max_workers_for_stats = max_workers

    def submit(self, fn, /, *args, **kwargs):
        if not self._slots.acquire(blocking=False):
            with self._admission_lock:
                in_flight = self._in_flight
            raise JobQueueFullError(
                self._queue_size,
                min(in_flight, self._max_workers_for_stats),
                max(0, in_flight - self._max_workers_for_stats),
            )
        with self._admission_lock:
            self._in_flight += 1
        try:
            future = super().submit(fn, *args, **kwargs)
        except Exception:
            with self._admission_lock:
                self._in_flight = max(0, self._in_flight - 1)
            self._slots.release()
            raise
        future.add_done_callback(self._release_slot)
        return future

    def _release_slot(self, _future: Future):
        with self._admission_lock:
            self._in_flight = max(0, self._in_flight - 1)
        self._slots.release()

    def queue_stats(self) -> dict[str, Any]:
        with self._admission_lock:
            in_flight = self._in_flight
        return {
            "max_workers": self._max_workers_for_stats,
            "queue_size": self._queue_size,
            "capacity": self._capacity,
            "in_flight": in_flight,
            "running": min(in_flight, self._max_workers_for_stats),
            "queued": max(0, in_flight - self._max_workers_for_stats),
            "available_slots": max(0, self._capacity - in_flight),
        }


class JobExecutor:
    """Bounded FIFO scheduler with resource-aware worker selection.

    The scheduler owns a bounded deque and a fixed set of worker threads. Jobs
    remain FIFO within each resource class, while a blocked class can be
    skipped so available workers continue processing runnable CPU, I/O, or
    external-tool jobs. This avoids both ThreadPoolExecutor's unbounded queue
    and head-of-line blocking when an external-tool lane is saturated.
    """

    def __init__(
        self,
        max_workers: int | None = None,
        queue_size: int | None = None,
        progress_persist_interval: float | None = None,
        resource_limits: dict[str, int] | None = None,
    ):
        settings = get_settings()
        self._max_workers = settings.max_workers if max_workers is None else int(max_workers)
        self._queue_size = settings.job_queue_size if queue_size is None else int(queue_size)
        self._progress_persist_interval = (
            settings.job_progress_persist_interval
            if progress_persist_interval is None
            else float(progress_persist_interval)
        )
        if self._max_workers < 1:
            raise ValueError("max_workers must be at least 1")
        if self._queue_size < 0:
            raise ValueError("queue_size must not be negative")
        if self._progress_persist_interval < 0:
            raise ValueError("progress_persist_interval must not be negative")

        configured_limits = {
            "cpu": self._max_workers,
            "io": min(self._max_workers, max(1, int(settings.job_io_workers))),
            "external": min(self._max_workers, max(1, int(settings.job_external_workers))),
        }
        if resource_limits:
            for name, limit in resource_limits.items():
                if int(limit) < 1:
                    raise ValueError(f"resource limit for {name} must be at least 1")
                configured_limits[name] = min(self._max_workers, int(limit))
        self._resource_limits = configured_limits
        self._running_by_resource = {name: 0 for name in configured_limits}

        self._capacity = self._max_workers + self._queue_size
        self._in_flight = 0
        self._running_jobs = 0
        self._pending: deque[_WorkItem] = deque()
        self._accepting = True
        self._shutdown_requested = False
        self._stop_workers = False
        self._jobs: dict[str, Job] = {}
        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._jobs_dir = get_jobs_dir()
        self._jobs_dir.mkdir(parents=True, exist_ok=True)
        self._workers: list[threading.Thread] = []
        self._load_persisted_jobs()
        for index in range(self._max_workers):
            worker = threading.Thread(
                target=self._worker_loop,
                name=f"primer-job-{index + 1}",
                daemon=True,
            )
            worker.start()
            self._workers.append(worker)

    def _resource_for(self, job_type: str, metadata: dict | None = None) -> str:
        metadata = metadata or {}
        requested = metadata.get("scheduler_resource") or metadata.get("resource_class")
        if isinstance(requested, str) and requested in self._resource_limits:
            return requested
        mapped = _RESOURCE_BY_JOB_TYPE.get(job_type, "cpu")
        return mapped if mapped in self._resource_limits else "cpu"

    def _attach_job(self, job: Job) -> Job:
        job._persist_hook = self._persist_progress
        job._cancel_hook = self._cancel_pending
        return job

    def _load_persisted_jobs(self):
        """Load persisted jobs and make unfinished work visible after restart."""
        recoverable_statuses = {"pending", "queued", "running", "starting", "processing"}
        restorable_statuses = {"completed", "failed", "cancelled", "interrupted", *recoverable_statuses}
        for job_file in self._jobs_dir.glob("*.json"):
            try:
                with job_file.open(encoding="utf-8") as handle:
                    data = json.load(handle)
                original_status = data.get("status")
                if original_status not in restorable_statuses:
                    continue
                job_id = data["job_id"]
                metadata = data.get("metadata", {})
                resource_class = data.get("resource_class") or self._resource_for(data.get("job_type", "unknown"), metadata)
                job = self._attach_job(Job(job_id, data.get("job_type", "unknown"), metadata=metadata, resource_class=resource_class))
                with job._lock:
                    job.status = original_status
                    if data.get("created_at"):
                        job.created_at = datetime.fromisoformat(data["created_at"])
                    if data.get("started_at"):
                        job.started_at = datetime.fromisoformat(data["started_at"])
                    if data.get("completed_at"):
                        job.completed_at = datetime.fromisoformat(data["completed_at"])
                    job.progress.restore(data.get("progress"))
                    job.result = data.get("result")
                    job.error = data.get("error")
                    job.queue_position = None
                if original_status in recoverable_statuses:
                    with job._lock:
                        job.status = "interrupted"
                        job.error = "The server restarted before this job completed."
                        job.completed_at = datetime.now(timezone.utc)
                        job.metadata = {
                            **job.metadata,
                            "recovery": "process_restarted",
                            "previous_status": original_status,
                        }
                        progress = job.progress.to_dict()
                    job.progress.restore({**progress, "message": "Interrupted after server restart"})
                with self._lock:
                    self._jobs[job_id] = job
                if original_status in recoverable_statuses:
                    self._persist(job)
            except Exception:
                logger.warning("Failed to restore persisted job %s", job_file, exc_info=True)

    def _reindex_pending_locked(self):
        for position, item in enumerate(self._pending, start=1):
            item.job.queue_position = position

    def _remove_pending_locked(self, job: Job) -> bool:
        for index, item in enumerate(self._pending):
            if item.job.job_id == job.job_id:
                del self._pending[index]
                job.queue_position = None
                self._reindex_pending_locked()
                return True
        job.queue_position = None
        return False

    def _mark_cancelled(self, job: Job) -> bool:
        """Move a not-yet-terminal job to a persisted cancelled state."""
        with job._lock:
            if job.status in _TERMINAL_STATUSES:
                return False
            job._token.cancel()
            job.status = "cancelled"
            job.completed_at = datetime.now(timezone.utc)
            job.queue_position = None
        return True

    def _cancel_pending(self, job: Job) -> bool:
        """Remove a queued cancellation and release its admission slot."""
        with self._condition:
            removed = self._remove_pending_locked(job)
            if removed:
                self._in_flight = max(0, self._in_flight - 1)
                self._condition.notify_all()
        if removed:
            self._mark_cancelled(job)
            self._persist(job)
        return removed

    def _take_item(self) -> _WorkItem | None:
        # The outer loop lets us clean cancelled entries without recursive
        # calls, even when a large queue is cancelled during shutdown.
        while True:
            cancelled: list[Job] = []
            with self._condition:
                while True:
                    if self._stop_workers:
                        return None
                    selected: _WorkItem | None = None
                    index = 0
                    while index < len(self._pending):
                        item = self._pending[index]
                        job = item.job
                        if job.status in _TERMINAL_STATUSES or job.cancellation_token.cancelled:
                            del self._pending[index]
                            job.queue_position = None
                            self._in_flight = max(0, self._in_flight - 1)
                            cancelled.append(job)
                            continue
                        resource = item.resource_class
                        limit = self._resource_limits.get(resource, self._max_workers)
                        if selected is None and (
                            self._running_jobs < self._max_workers
                            and self._running_by_resource.get(resource, 0) < limit
                        ):
                            selected = item
                            del self._pending[index]
                            job.queue_position = None
                            self._running_jobs += 1
                            self._running_by_resource[resource] = self._running_by_resource.get(resource, 0) + 1
                            break
                        index += 1
                    self._reindex_pending_locked()
                    if selected is not None or cancelled:
                        break
                    if self._shutdown_requested and not self._pending:
                        return None
                    self._condition.wait()

            for job in cancelled:
                self._mark_cancelled(job)
                future = job._future
                if future is not None and not future.done():
                    future.cancel()
                self._persist(job)
            if selected is not None:
                return selected
            # Only cancelled entries were found; rescan for runnable work.


    def _release_running(self, item: _WorkItem):
        with self._condition:
            self._running_jobs = max(0, self._running_jobs - 1)
            resource = item.resource_class
            self._running_by_resource[resource] = max(0, self._running_by_resource.get(resource, 0) - 1)
            self._in_flight = max(0, self._in_flight - 1)
            self._condition.notify_all()

    def _activate_item(self, item: _WorkItem) -> bool:
        job = item.job
        future = job._future
        with job._lock:
            if job.status != "queued" or job.cancellation_token.cancelled:
                should_run = False
            elif future is not None and not future.set_running_or_notify_cancel():
                should_run = False
            else:
                job.status = "running"
                job.started_at = datetime.now(timezone.utc)
                should_run = True
        if should_run:
            self._persist(job)
            return True

        if future is not None and not future.done():
            future.cancel()
        self._finish_cancelled(job)
        self._persist(job)
        self._release_running(item)
        return False

    def _finish_success(self, job: Job, result: Any) -> bool:
        with job._lock:
            if job.status in _TERMINAL_STATUSES:
                return False
            if job.cancellation_token.cancelled:
                job.status = "cancelled"
                job.completed_at = datetime.now(timezone.utc)
                completed = False
            else:
                job.status = "completed"
                job.result = result
                job.completed_at = datetime.now(timezone.utc)
                completed = True
            job.queue_position = None
        if completed:
            job.progress.update(percent=100, message="Completed")
        return completed

    def _finish_failure(self, job: Job, error: Exception | str) -> bool:
        with job._lock:
            if job.status in _TERMINAL_STATUSES:
                return False
            if job.cancellation_token.cancelled:
                job.status = "cancelled"
                cancelled = True
            else:
                job.status = "failed"
                job.error = str(error)
                cancelled = False
            job.completed_at = datetime.now(timezone.utc)
            job.queue_position = None
        return not cancelled

    def _finish_cancelled(self, job: Job) -> bool:
        with job._lock:
            if job.status in _TERMINAL_STATUSES:
                return False
            job.status = "cancelled"
            job.completed_at = datetime.now(timezone.utc)
            job.queue_position = None
        return True

    def _safe_set_result(self, future: Future | None, result: Any):
        if future is not None and not future.done():
            try:
                future.set_result(result)
            except Exception:
                pass

    def _safe_set_exception(self, future: Future | None, error: Exception):
        if future is not None and not future.done():
            try:
                future.set_exception(error)
            except Exception:
                pass

    def _on_future_done(self, job: Job, future: Future):
        if future.cancelled():
            removed = self._cancel_pending(job)
            if not removed and self._mark_cancelled(job):
                # The scheduler may have selected the item just before this
                # callback ran; the worker still owns accounting in that case.
                self._persist(job)

    def _worker_loop(self):
        while True:
            item = self._take_item()
            if item is None:
                return
            if not self._activate_item(item):
                continue
            job = item.job
            future = job._future
            try:
                result = item.func(job=job, **item.kwargs)
            except Exception as exc:
                is_failure = self._finish_failure(job, exc)
                self._persist(job)
                if is_failure:
                    logger.exception("Job %s failed: %s", job.job_id, exc)
                    self._safe_set_exception(future, exc)
                else:
                    self._safe_set_result(future, None)
            else:
                completed = self._finish_success(job, result)
                self._persist(job)
                self._safe_set_result(future, result if completed else None)
            finally:
                self._release_running(item)

    def submit(
        self,
        job_type: str,
        func: Callable,
        *,
        metadata: dict | None = None,
        **kwargs,
    ) -> Job:
        """Submit a FIFO job, rejecting admission when the bounded queue is full."""
        job_metadata = dict(metadata or {})
        owner_id = current_job_owner()
        if owner_id:
            job_metadata.setdefault("owner_id", owner_id)
        resource_class = self._resource_for(job_type, job_metadata)
        job_metadata["scheduler_resource"] = resource_class

        # Keep the admission check and enqueue atomic with shutdown. Rejected
        # submissions never allocate a Future or appear in job history.
        with self._condition:
            if not self._accepting:
                raise AppError(
                    "Job executor is shutting down.",
                    status_code=503,
                    error_code="job_executor_unavailable",
                )
            if self._in_flight >= self._capacity:
                stats = self._queue_stats_locked()
                raise JobQueueFullError(self._queue_size, stats["running"], stats["queued"])
            job = self._attach_job(Job(str(uuid.uuid4()), job_type, metadata=job_metadata, resource_class=resource_class))
            future = Future()
            job._future = future
            future.add_done_callback(lambda completed_future: self._on_future_done(job, completed_future))
            self._in_flight += 1
            job.status = "queued"
            self._jobs[job.job_id] = job
            self._pending.append(_WorkItem(job, func, dict(kwargs), resource_class))
            self._reindex_pending_locked()
            # Keep the condition held while persisting. A different worker may
            # be finishing another job and notify at any time; making this item
            # visible only after its queued snapshot is durable prevents a
            # stale queued write from overwriting running or terminal state.
            self._persist(job)
            self._condition.notify()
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
        if status not in _TERMINAL_STATUSES:
            raise ValueError(f"Unsupported terminal job status: {status}")
        now = datetime.now(timezone.utc)
        job_metadata = dict(metadata or {})
        owner_id = current_job_owner()
        if owner_id:
            job_metadata.setdefault("owner_id", owner_id)
        resource_class = self._resource_for(job_type, job_metadata)
        job_metadata["scheduler_resource"] = resource_class
        job = self._attach_job(Job(str(uuid.uuid4()), job_type, metadata=job_metadata, resource_class=resource_class))
        with job._lock:
            job.status = status
            job.started_at = now
            job.completed_at = now
            job.result = result
            job.error = error
            job.queue_position = None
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
        if job is None:
            return None
        if owner_id is not None:
            with job._lock:
                if job.metadata.get("owner_id") != owner_id:
                    return None
        return job

    def list_jobs(
        self,
        job_type: str | None = None,
        status: str | None = None,
        limit: int = 50,
        owner_id: str | None = None,
    ) -> list[dict]:
        if limit <= 0:
            return []
        with self._lock:
            jobs = list(self._jobs.values())
        jobs.sort(key=lambda job: job.created_at, reverse=True)
        result = []
        for job in jobs:
            with job._lock:
                matches = (
                    (not job_type or job.job_type == job_type)
                    and (not status or job.status == status)
                    and (owner_id is None or job.metadata.get("owner_id") == owner_id)
                )
            if not matches:
                continue
            result.append(job.to_dict())
            if len(result) >= limit:
                break
        return result

    def _queue_stats_locked(self) -> dict[str, Any]:
        return {
            "max_workers": self._max_workers,
            "queue_size": self._queue_size,
            "capacity": self._capacity,
            "queued": len(self._pending),
            "running": self._running_jobs,
            "in_flight": self._in_flight,
            "available_slots": max(0, self._capacity - self._in_flight),
            "accepting": self._accepting,
            "resources": {
                name: {
                    "running": self._running_by_resource.get(name, 0),
                    "limit": limit,
                    "available": max(0, limit - self._running_by_resource.get(name, 0)),
                }
                for name, limit in self._resource_limits.items()
            },
        }

    def queue_stats(self) -> dict[str, Any]:
        """Return bounded queue, resource lane, and worker utilization metrics."""
        with self._condition:
            return self._queue_stats_locked()

    def cancel(self, job_id: str, owner_id: str | None = None) -> bool:
        job = self.get(job_id, owner_id=owner_id)
        if not job:
            return False
        cancelled = job.cancel()
        if cancelled:
            self._persist(job)
        return cancelled

    def _persist_progress(self, job: Job, data: dict):
        """Persist progress at a bounded rate while keeping SSE updates live."""
        now = monotonic()
        try:
            force = float(data.get("percent", 0) or 0) >= 100
        except (TypeError, ValueError):
            force = False
        with job._progress_persist_lock:
            if (
                not force
                and self._progress_persist_interval > 0
                and now - job._last_progress_persist < self._progress_persist_interval
            ):
                return
            job._last_progress_persist = now
        self._persist(job)

    def _persist(self, job: Job):
        """Persist job metadata atomically and serialize writers per job."""
        try:
            persist_lock = getattr(job, "_persist_lock", None)
            context = persist_lock if persist_lock is not None else nullcontext()
            with context:
                path = self._jobs_dir / f"{job.job_id}.json"
                fd, tmp_name = tempfile.mkstemp(
                    dir=self._jobs_dir,
                    prefix=f".{job.job_id}.",
                    suffix=".json.tmp",
                )
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as handle:
                        json.dump(job.to_dict(), handle, default=str)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(tmp_name, path)
                finally:
                    try:
                        os.unlink(tmp_name)
                    except FileNotFoundError:
                        pass
        except Exception:
            logger.warning("Failed to persist job %s", job.job_id, exc_info=True)

    def _interrupt_pending_jobs(self):
        """Terminalize queued work when a non-waiting shutdown stops workers."""
        with self._condition:
            pending = list(self._pending)
            self._pending.clear()
            for item in pending:
                item.job.queue_position = None
            self._in_flight = max(0, self._in_flight - len(pending))
            self._condition.notify_all()
        for item in pending:
            job = item.job
            with job._lock:
                if job.status not in _TERMINAL_STATUSES:
                    job.status = "interrupted"
                    job.error = "The server shut down before this job started."
                    job.completed_at = datetime.now(timezone.utc)
                    job.queue_position = None
                future = job._future
            self._persist(job)
            # A cancelled Future is the standard concurrent.futures signal for
            # work that never started; importantly, it is resolved, not left
            # pending forever while the job record remains interrupted.
            if future is not None and not future.done():
                future.cancel()

    def shutdown(self, wait: bool = True):
        with self._condition:
            if self._shutdown_requested:
                return
            self._accepting = False
            self._shutdown_requested = True
            # A graceful shutdown drains accepted work. The web app uses
            # wait=False, so queued records are explicitly interrupted and
            # their Futures are resolved before workers exit.
            self._stop_workers = not wait
            self._condition.notify_all()
        if not wait:
            self._interrupt_pending_jobs()
        else:
            for worker in self._workers:
                if worker is not threading.current_thread():
                    worker.join()
        global _executor
        with _executor_lock:
            if _executor is self:
                _executor = None


# Global executors (lazy init, thread-safe). The asyncio default executor is
# deliberately separate from persisted jobs so short upload/parser offloads
# cannot consume job slots or accidentally create an unbounded default pool.
_executor: JobExecutor | None = None
_executor_lock = threading.Lock()
_io_executor: ThreadPoolExecutor | None = None
_io_executor_lock = threading.Lock()


def get_executor() -> JobExecutor:
    global _executor
    if _executor is None:
        with _executor_lock:
            if _executor is None:
                _executor = JobExecutor()
    return _executor


def get_io_executor() -> ThreadPoolExecutor:
    """Return the bounded pool used by asyncio.run_in_executor(None, ...)."""
    global _io_executor
    if _io_executor is None:
        with _io_executor_lock:
            if _io_executor is None:
                settings = get_settings()
                _io_executor = BoundedThreadPoolExecutor(
                    max_workers=max(1, int(settings.job_io_workers)),
                    queue_size=max(0, int(settings.job_queue_size)),
                )
    return _io_executor


def shutdown_io_executor(wait: bool = True):
    """Stop the shared asyncio offload pool and allow a later app to recreate it."""
    global _io_executor
    with _io_executor_lock:
        executor = _io_executor
        _io_executor = None
    if executor is not None:
        executor.shutdown(wait=wait, cancel_futures=not wait)
