"""Bounded, resource-aware job scheduler with progress tracking and cancellation."""
from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import re
import tempfile
import threading
import uuid
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Any

from ..errors import AppError, JobQueueFullError
from ..genome.references import get_genome_reference_registry
from ..job_owner import current_job_owner
from ..settings import get_settings
from ..storage import get_jobs_dir

logger = logging.getLogger(__name__)


def _normalize_persisted_validation_status(value: Any) -> Any:
    """Normalize legacy primer validation statuses without changing other job data."""
    if isinstance(value, list):
        return [_normalize_persisted_validation_status(item) for item in value]
    if not isinstance(value, dict):
        return value

    normalized = {key: _normalize_persisted_validation_status(item) for key, item in value.items()}
    status = normalized.get("validation_status")
    is_pair = "pair_id" in normalized and ("left_seq" in normalized or "left_sequence" in normalized)
    if is_pair and (status is None or status == "unknown"):
        # A legacy result without the explicit status has no trustworthy
        # screening state. Normalize it conservatively rather than allowing an
        # old nested pass value to survive the new contract.
        normalized["validation_status"] = "not_screened"
        validation = normalized.get("validation")
        if isinstance(validation, dict):
            normalized["validation"] = {**validation, "status": "not_screened"}
    return normalized


_TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled", "interrupted"})
_PRIORITY_LEVELS = {"background": 0, "normal": 1, "interactive": 2}
_DEFAULT_PRIORITY_AGING_SECONDS = 30.0
_MAX_DEDUPE_KEY_BYTES = 4096
_RESOURCE_BY_JOB_TYPE = {
    "batch_design": "cpu",
    "primer_design": "cpu",
    "promoter_design": "cpu",
    "specificity_check": "external",
    "genome_upload": "io",
    "genome_resource_install": "io",
    "gene_cds_extract": "io",
    "outward_design": "cpu",
    "annotation_upload": "io",
}

# Terminal history records keep a compact envelope and archive large result
# payloads separately. This prevents history lists from loading complete
# batch/design JSON while preserving full detail for GET and export.
_HISTORY_FORMAT_VERSION = 2
_RESULT_ARCHIVE_SUFFIX = ".result.json.gz"
_SUMMARY_SCALAR_KEYS = (
    "pair_count", "candidate_count", "screening_candidate_count",
    "total_rows", "successful_rows", "failed_rows",
    "on_target_amplicons", "off_target_amplicons",
    "specificity_status", "validation_status", "status",
)


def _history_summary(result: Any) -> dict[str, Any]:
    """Return a safe, bounded description of an arbitrary job result."""
    if result is None:
        return {}
    if isinstance(result, list):
        return {"kind": "list", "item_count": len(result)}
    if not isinstance(result, dict):
        return {"kind": type(result).__name__}

    summary: dict[str, Any] = {"kind": "object"}
    for key in _SUMMARY_SCALAR_KEYS:
        value = result.get(key)
        if isinstance(value, (str, int, float, bool)) and len(str(value)) <= 120:
            summary[key] = value
    for key, label in (("pairs", "pair_count"), ("rows", "row_count"), ("reports", "report_count"), ("results", "result_count")):
        value = result.get(key)
        if isinstance(value, list):
            summary.setdefault(label, len(value))
    return summary


def _history_label(job_type: str, metadata: dict[str, Any]) -> str:
    """Choose a concise non-sequence label for history lists."""
    for key in ("history_label", "filename", "genome_name", "sequence_id"):
        value = metadata.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:120]
    return job_type.replace("_", " ")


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
        priority: str = "normal",
        dedupe_key: str | None = None,
        enqueue_seq: int = 0,
    ):
        self.job_id = job_id
        self.job_type = job_type
        self.status = "pending"
        self.progress = ProgressReporter(job_id)
        self.created_at = datetime.now(UTC)
        self.started_at: datetime | None = None
        self.completed_at: datetime | None = None
        self.result: Any = None
        self.result_summary: dict[str, Any] = {}
        self.result_storage: dict[str, Any] | None = None
        self._result_loader: Callable[[], Any] | None = None
        self.error: str | None = None
        # The machine-readable companion to `error`. A bare message is enough to
        # read but not to act on: the client can show "infeasible" differently
        # from "timed out" only if the code is on the payload, and `error` is a
        # plain string that `error.message` can never read.
        self.error_code: str | None = None
        self.metadata: dict = metadata or {}
        self.resource_class = resource_class
        self.priority = priority
        self.dedupe_key = dedupe_key
        self.enqueue_seq = enqueue_seq
        self.deduplicated_submissions = 0
        self.queue_position: int | None = None
        self._token = CancellationToken()
        self._future: Future | None = None
        self._subscribers: list[Callable] = []
        self._lock = threading.RLock()
        self._persist_lock = threading.Lock()
        self._progress_persist_lock = threading.Lock()
        self._last_progress_persist = 0.0
        self._persist_hook: Callable[[Job, dict], None] | None = None
        self._cancel_hook: Callable[[Job], None] | None = None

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
                self.completed_at = datetime.now(UTC)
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

    def get_result(self) -> Any:
        """Load an archived result only when a caller explicitly needs detail."""
        with self._lock:
            loader = self._result_loader
            result = self.result
        if loader is None:
            return result
        loaded = loader()
        with self._lock:
            self.result = loaded
            self._result_loader = None
            return self.result

    def restore_result_archive(self, storage: dict[str, Any], loader: Callable[[], Any]):
        """Attach a lazy loader for a compressed result restored from disk."""
        with self._lock:
            self.result_storage = dict(storage)
            self.result_summary = dict(storage.get("summary") or {})
            self._result_loader = loader
            self.result = None

    def to_status_dict(self) -> dict:
        """Return lifecycle state without resolving or summarizing the result payload."""
        with self._lock:
            return {
                "job_id": self.job_id,
                "job_type": self.job_type,
                "status": self.status,
                "progress": self.progress.to_dict(),
                "created_at": self.created_at.isoformat(),
                "started_at": self.started_at.isoformat() if self.started_at else None,
                "completed_at": self.completed_at.isoformat() if self.completed_at else None,
                "error": self.error,
                "error_code": self.error_code,
                "resource_class": self.resource_class,
                "priority": self.priority,
                "queue_position": self.queue_position,
                "deduplicated_submissions": self.deduplicated_submissions,
            }

    def to_summary(self) -> dict:
        """Return the bounded list projection used by the history page."""
        with self._lock:
            metadata = dict(self.metadata)
            summary = dict(self.result_summary) or _history_summary(self.result)
            storage = dict(self.result_storage) if self.result_storage else None
            return {
                "job_id": self.job_id,
                "job_type": self.job_type,
                "label": _history_label(self.job_type, metadata),
                "status": self.status,
                "progress": self.progress.to_dict(),
                "created_at": self.created_at.isoformat(),
                "started_at": self.started_at.isoformat() if self.started_at else None,
                "completed_at": self.completed_at.isoformat() if self.completed_at else None,
                "summary": summary,
                "has_result": self.result is not None or self._result_loader is not None,
                "has_error": bool(self.error),
                "has_metadata": bool(metadata),
                "result_storage": storage,
                "resource_class": self.resource_class,
                "priority": self.priority,
                "queue_position": self.queue_position,
                "deduplicated_submissions": self.deduplicated_submissions,
            }

    def to_persistence_dict(self) -> dict:
        """Return a disk snapshot without triggering an archived-result load."""
        with self._lock:
            summary = dict(self.result_summary) or _history_summary(self.result)
            return {
                "job_id": self.job_id,
                "job_type": self.job_type,
                "status": self.status,
                "progress": self.progress.to_dict(),
                "created_at": self.created_at.isoformat(),
                "started_at": self.started_at.isoformat() if self.started_at else None,
                "completed_at": self.completed_at.isoformat() if self.completed_at else None,
                # Do not call get_result(): a restored sidecar must remain lazy
                # during unrelated persistence (for example restart recovery).
                "result": self.result,
                "result_summary": summary,
                "result_storage": dict(self.result_storage) if self.result_storage else None,
                "error": self.error,
                "error_code": self.error_code,
                "metadata": dict(self.metadata),
                "resource_class": self.resource_class,
                "priority": self.priority,
                "dedupe_key": self.dedupe_key,
                "enqueue_seq": self.enqueue_seq,
                "queue_position": self.queue_position,
                "deduplicated_submissions": self.deduplicated_submissions,
            }

    def to_dict(self, include_result: bool = True) -> dict:
        result = self.get_result() if include_result else None
        with self._lock:
            summary = dict(self.result_summary) or _history_summary(self.result)
            return {
                "job_id": self.job_id,
                "job_type": self.job_type,
                "status": self.status,
                "progress": self.progress.to_dict(),
                "created_at": self.created_at.isoformat(),
                "started_at": self.started_at.isoformat() if self.started_at else None,
                "completed_at": self.completed_at.isoformat() if self.completed_at else None,
                "result": result,
                "result_summary": summary,
                "result_storage": dict(self.result_storage) if self.result_storage else None,
                "error": self.error,
                "error_code": self.error_code,
                "metadata": dict(self.metadata),
                "resource_class": self.resource_class,
                "priority": self.priority,
                "queue_position": self.queue_position,
                "deduplicated_submissions": self.deduplicated_submissions,
            }


@dataclass(frozen=True)
class _WorkItem:
    job: Job
    func: Callable
    kwargs: dict[str, Any]
    resource_class: str
    enqueued_at: float
    enqueue_seq: int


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
    """Bounded, aging priority scheduler with resource-aware worker selection.

    The scheduler owns a bounded deque and a fixed set of worker threads.
    Runnable jobs are ordered by effective priority with immutable FIFO
    sequence tie-breaking; monotonic aging prevents background starvation.
    A saturated resource lane can be skipped so other CPU, I/O, or external
    work continues without head-of-line blocking.
    """

    def __init__(
        self,
        max_workers: int | None = None,
        queue_size: int | None = None,
        progress_persist_interval: float | None = None,
        resource_limits: dict[str, int] | None = None,
        priority_aging_seconds: float = _DEFAULT_PRIORITY_AGING_SECONDS,
        genome_references=None,
    ):
        settings = get_settings()
        # A job that names a genome in its metadata holds a reader reference on
        # that genome for as long as it runs, so a concurrent delete returns 409
        # instead of pulling indexed bytes out from under the reader.
        self.genome_references = (
            get_genome_reference_registry() if genome_references is None else genome_references
        )
        self._max_workers = settings.max_workers if max_workers is None else int(max_workers)
        self._queue_size = settings.job_queue_size if queue_size is None else int(queue_size)
        self._progress_persist_interval = (
            settings.job_progress_persist_interval
            if progress_persist_interval is None
            else float(progress_persist_interval)
        )
        self._job_ttl_hours = int(settings.job_ttl_hours)
        self._history_max_records = int(settings.job_history_max_records)
        self._history_inline_result_bytes = int(settings.job_history_inline_result_bytes)
        self._history_cleanup_lock = threading.Lock()
        self._priority_aging_seconds = float(priority_aging_seconds)
        if self._max_workers < 1:
            raise ValueError("max_workers must be at least 1")
        if self._queue_size < 0:
            raise ValueError("queue_size must not be negative")
        if self._progress_persist_interval < 0:
            raise ValueError("progress_persist_interval must not be negative")
        if self._priority_aging_seconds <= 0:
            raise ValueError("priority_aging_seconds must be greater than zero")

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
        self._running_by_priority = {name: 0 for name in _PRIORITY_LEVELS}

        self._capacity = self._max_workers + self._queue_size
        self._in_flight = 0
        self._running_jobs = 0
        self._pending: deque[_WorkItem] = deque()
        self._running_items: dict[str, _WorkItem] = {}
        self._enqueue_seq = 0
        self._active_dedupe: dict[tuple[str, str, str], str] = {}
        self._accepted_submissions = 0
        self._rejected_submissions = 0
        self._deduplicated_submissions = 0
        self._accepting = True
        self._shutdown_requested = False
        self._stop_workers = False
        self._jobs: dict[str, Job] = {}
        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._jobs_dir = get_jobs_dir()
        self._jobs_dir.mkdir(parents=True, exist_ok=True)
        self._workers: list[threading.Thread] = []
        self._cleanup_persisted_history()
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

    def _result_archive_path(self, job_id: str):
        return self._jobs_dir / f"{job_id}{_RESULT_ARCHIVE_SUFFIX}"

    def _remove_persisted_job_files(self, job_id: str):
        (self._jobs_dir / f"{job_id}.json").unlink(missing_ok=True)
        self._result_archive_path(job_id).unlink(missing_ok=True)

    def _write_result_archive(self, job_id: str, payload: bytes) -> int:
        """Atomically write a compressed immutable result sidecar."""
        destination = self._result_archive_path(job_id)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{job_id}.", suffix=".gz.tmp", dir=self._jobs_dir)
        try:
            with os.fdopen(fd, "wb") as raw:
                with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as archive:
                    archive.write(payload)
                raw.flush()
                os.fsync(raw.fileno())
            os.replace(tmp_name, destination)
            return destination.stat().st_size
        finally:
            try:
                os.unlink(tmp_name)
            except FileNotFoundError:
                pass

    def _read_result_archive(self, job_id: str) -> Any:
        with gzip.open(self._result_archive_path(job_id), "rt", encoding="utf-8") as handle:
            return _normalize_persisted_validation_status(json.load(handle))

    def _history_header(self, job_file) -> tuple[datetime, str] | None:
        """Read just the stable JSON envelope header, never a large result blob."""
        with job_file.open(encoding="utf-8") as handle:
            prefix = handle.read(16 * 1024)
        values = {}
        for key in ("job_id", "status", "completed_at", "created_at"):
            match = re.search(rf'"{key}"\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)"', prefix)
            if match:
                values[key] = bytes(match.group(1), "utf-8").decode("unicode_escape")
        if values.get("status") not in _TERMINAL_STATUSES:
            return None
        job_id = values.get("job_id")
        # Legacy snapshots without a terminal timestamp are retained
        # conservatively: their creation time is not proof that the recorded
        # payload is safe to prune. New terminal envelopes always include it.
        stamp = values.get("completed_at")
        if not job_id or not stamp:
            return None
        completed_at = datetime.fromisoformat(stamp)
        if completed_at.tzinfo is None:
            completed_at = completed_at.replace(tzinfo=UTC)
        return completed_at, job_id

    def cleanup_expired(self, now: datetime | None = None) -> int:
        """Remove only terminal envelopes past the configured retention policy."""
        now = now or datetime.now(UTC)
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        ttl = getattr(self, "_job_ttl_hours", 0)
        max_records = getattr(self, "_history_max_records", 0)
        terminal: list[tuple[datetime, str]] = []
        expired: set[str] = set()
        # Global lock order is ``_lock`` -> ``_history_cleanup_lock``. Callers
        # already holding ``_lock`` (``_persist`` on a terminal job, reached
        # from ``submit``/``_take_item`` under ``_condition``) would otherwise
        # race a cleanup that took the history lock first and deadlock AB-BA.
        # ``_lock`` is an RLock, so the nested acquisition in the pop loop and
        # the glob/header scan stay reentrant for those callers.
        with getattr(self, "_lock", nullcontext()), getattr(self, "_history_cleanup_lock", nullcontext()):
            for job_file in self._jobs_dir.glob("*.json"):
                try:
                    header = self._history_header(job_file)
                    if header is None:
                        continue
                    completed_at, job_id = header
                    terminal.append((completed_at, job_id))
                    if ttl > 0 and completed_at < now - timedelta(hours=ttl):
                        expired.add(job_id)
                except Exception:
                    logger.warning("Skipping unreadable job history file %s during cleanup", job_file, exc_info=True)

            retained = sorted((item for item in terminal if item[1] not in expired), key=lambda item: item[0])
            if max_records > 0 and len(retained) > max_records:
                expired.update(job_id for _stamp, job_id in retained[: len(retained) - max_records])

            for job_id in expired:
                self._remove_persisted_job_files(job_id)
                with self._lock:
                    self._jobs.pop(job_id, None)
        if expired:
            logger.info("Pruned %s terminal job history record(s)", len(expired))
        return len(expired)

    def _cleanup_persisted_history(self):
        """Startup alias retained for a descriptive executor lifecycle."""
        return self.cleanup_expired()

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
                priority = data.get("priority") if data.get("priority") in _PRIORITY_LEVELS else "normal"
                try:
                    enqueue_seq = max(0, int(data.get("enqueue_seq") or 0))
                except (TypeError, ValueError):
                    enqueue_seq = 0
                job = self._attach_job(Job(
                    job_id,
                    data.get("job_type", "unknown"),
                    metadata=metadata,
                    resource_class=resource_class,
                    priority=priority,
                    dedupe_key=data.get("dedupe_key") if isinstance(data.get("dedupe_key"), str) else None,
                    enqueue_seq=enqueue_seq,
                ))
                with job._lock:
                    job.status = original_status
                    if data.get("created_at"):
                        job.created_at = datetime.fromisoformat(data["created_at"])
                    if data.get("started_at"):
                        job.started_at = datetime.fromisoformat(data["started_at"])
                    if data.get("completed_at"):
                        job.completed_at = datetime.fromisoformat(data["completed_at"])
                    job.progress.restore(data.get("progress"))
                    storage = data.get("result_storage")
                    summary = data.get("result_summary")
                    if isinstance(storage, dict) and storage.get("mode") == "gzip_json":
                        job.result = None
                        job.result_summary = dict(summary or storage.get("summary") or {})
                        job.result_storage = dict(storage)
                        job._result_loader = lambda stored_job_id=job_id: self._read_result_archive(stored_job_id)
                    else:
                        job.result = _normalize_persisted_validation_status(data.get("result"))
                        job.result_summary = dict(summary or _history_summary(job.result))
                        job.result_storage = dict(storage) if isinstance(storage, dict) else None
                    job.error = data.get("error")
                    job.error_code = data.get("error_code")
                    try:
                        job.deduplicated_submissions = max(0, int(data.get("deduplicated_submissions") or 0))
                    except (TypeError, ValueError):
                        job.deduplicated_submissions = 0
                    job.queue_position = None
                if original_status in recoverable_statuses:
                    with job._lock:
                        job.status = "interrupted"
                        job.error = "The server restarted before this job completed."
                        job.completed_at = datetime.now(UTC)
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

    def _dedupe_index_key(self, job: Job) -> tuple[str, str, str] | None:
        owner_id = job.metadata.get("owner_id")
        if not isinstance(owner_id, str) or not owner_id or not job.dedupe_key:
            return None
        return owner_id, job.job_type, job.dedupe_key

    def _release_dedupe_locked(self, job: Job):
        key = self._dedupe_index_key(job)
        if key is not None and self._active_dedupe.get(key) == job.job_id:
            self._active_dedupe.pop(key, None)

    def _effective_priority(self, item: _WorkItem, now: float | None = None) -> int:
        current = monotonic() if now is None else now
        age = max(0.0, current - item.enqueued_at)
        promotion = int(age // self._priority_aging_seconds)
        return min(_PRIORITY_LEVELS["interactive"], _PRIORITY_LEVELS[item.job.priority] + promotion)

    def _ordered_pending_locked(self) -> list[_WorkItem]:
        now = monotonic()
        return sorted(
            self._pending,
            key=lambda item: (-self._effective_priority(item, now), item.enqueue_seq),
        )

    def _reindex_pending_locked(self):
        for position, item in enumerate(self._ordered_pending_locked(), start=1):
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
            job.completed_at = datetime.now(UTC)
            job.queue_position = None
        return True

    def _cancel_pending(self, job: Job) -> bool:
        """Remove a queued cancellation and release its admission slot."""
        with self._condition:
            removed = self._remove_pending_locked(job)
            if removed:
                self._in_flight = max(0, self._in_flight - 1)
                self._release_dedupe_locked(job)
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
                            self._release_dedupe_locked(job)
                            cancelled.append(job)
                            continue
                        index += 1
                    if self._running_jobs < self._max_workers:
                        now = monotonic()
                        runnable = [
                            (index, item)
                            for index, item in enumerate(self._pending)
                            if self._running_by_resource.get(item.resource_class, 0)
                            < self._resource_limits.get(item.resource_class, self._max_workers)
                        ]
                        if runnable:
                            selected_index, selected = min(
                                runnable,
                                key=lambda candidate: (
                                    -self._effective_priority(candidate[1], now),
                                    candidate[1].enqueue_seq,
                                ),
                            )
                            del self._pending[selected_index]
                            selected.job.queue_position = None
                            self._running_items[selected.job.job_id] = selected
                            resource = selected.resource_class
                            self._running_jobs += 1
                            self._running_by_resource[resource] = self._running_by_resource.get(resource, 0) + 1
                            priority = selected.job.priority
                            self._running_by_priority[priority] = self._running_by_priority.get(priority, 0) + 1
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
            self._running_items.pop(item.job.job_id, None)
            self._running_jobs = max(0, self._running_jobs - 1)
            resource = item.resource_class
            self._running_by_resource[resource] = max(0, self._running_by_resource.get(resource, 0) - 1)
            priority = item.job.priority
            self._running_by_priority[priority] = max(0, self._running_by_priority.get(priority, 0) - 1)
            self._in_flight = max(0, self._in_flight - 1)
            self._release_dedupe_locked(item.job)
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
                job.started_at = datetime.now(UTC)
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
                job.completed_at = datetime.now(UTC)
                completed = False
            else:
                job.status = "completed"
                job.result = result
                job.completed_at = datetime.now(UTC)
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
                # Only an AppError carries a code. An unexpected exception must
                # not borrow one, or a crash would reach the client dressed as a
                # tidy business outcome it can branch on.
                job.error_code = error.error_code if isinstance(error, AppError) else None
                cancelled = False
            job.completed_at = datetime.now(UTC)
            job.queue_position = None
        return not cancelled

    def _finish_cancelled(self, job: Job) -> bool:
        with job._lock:
            if job.status in _TERMINAL_STATUSES:
                return False
            job.status = "cancelled"
            job.completed_at = datetime.now(UTC)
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
            # Hold the genome reader reference across the whole job body, and
            # release it on every exit path including a raise.
            genome_id = self.genome_references.genome_id_from_metadata(job.metadata)
            reference = (
                self.genome_references.reference(genome_id, job.job_type, job_id=job.job_id)
                if genome_id
                else nullcontext()
            )
            try:
                with reference:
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
        priority: str = "normal",
        dedupe_key: str | None = None,
        **kwargs,
    ) -> Job:
        """Submit a bounded priority job or reuse the owner's matching active job."""
        if priority not in _PRIORITY_LEVELS:
            raise ValueError(f"Unsupported job priority: {priority!r}")
        normalized_dedupe_key = None
        if dedupe_key is not None:
            if not isinstance(dedupe_key, str):
                raise ValueError("dedupe_key must be a string when provided")
            if len(dedupe_key) > _MAX_DEDUPE_KEY_BYTES:
                raise ValueError(f"dedupe_key must not exceed {_MAX_DEDUPE_KEY_BYTES} UTF-8 bytes")
            normalized_key = dedupe_key.strip()
            if not normalized_key:
                raise ValueError("dedupe_key must be a non-empty string when provided")
            encoded_key = normalized_key.encode("utf-8")
            if len(encoded_key) > _MAX_DEDUPE_KEY_BYTES:
                raise ValueError(f"dedupe_key must not exceed {_MAX_DEDUPE_KEY_BYTES} UTF-8 bytes")
            normalized_dedupe_key = hashlib.sha256(encoded_key).hexdigest()
        job_metadata = dict(metadata or {})
        owner_id = current_job_owner()
        if owner_id:
            job_metadata["owner_id"] = owner_id
        resource_class = self._resource_for(job_type, job_metadata)
        job_metadata["scheduler_resource"] = resource_class
        dedupe_index_key = None
        metadata_owner = job_metadata.get("owner_id")
        if normalized_dedupe_key and isinstance(metadata_owner, str) and metadata_owner:
            dedupe_index_key = (metadata_owner, job_type, normalized_dedupe_key)

        # Admission, dedupe reservation, and enqueue are one atomic operation.
        # Duplicate active requests reuse a slot even when the queue is full.
        with self._condition:
            if not self._accepting:
                self._rejected_submissions += 1
                raise AppError(
                    "Job executor is shutting down.",
                    status_code=503,
                    error_code="job_executor_unavailable",
                )
            if dedupe_index_key is not None:
                existing_id = self._active_dedupe.get(dedupe_index_key)
                existing = self._jobs.get(existing_id) if existing_id else None
                if existing is not None and existing.status not in _TERMINAL_STATUSES:
                    existing.deduplicated_submissions += 1
                    self._deduplicated_submissions += 1
                    self._persist(existing)
                    return existing
                if existing_id is not None:
                    self._active_dedupe.pop(dedupe_index_key, None)
            if self._in_flight >= self._capacity:
                self._rejected_submissions += 1
                stats = self._queue_stats_locked()
                raise JobQueueFullError(self._queue_size, stats["running"], stats["queued"])
            self._enqueue_seq += 1
            enqueue_seq = self._enqueue_seq
            job = self._attach_job(Job(
                str(uuid.uuid4()),
                job_type,
                metadata=job_metadata,
                resource_class=resource_class,
                priority=priority,
                dedupe_key=normalized_dedupe_key,
                enqueue_seq=enqueue_seq,
            ))
            future = Future()
            job._future = future
            future.add_done_callback(lambda completed_future: self._on_future_done(job, completed_future))
            self._in_flight += 1
            self._accepted_submissions += 1
            job.status = "queued"
            self._jobs[job.job_id] = job
            if dedupe_index_key is not None:
                self._active_dedupe[dedupe_index_key] = job.job_id
            enqueued_at = monotonic()
            self._pending.append(_WorkItem(job, func, dict(kwargs), resource_class, enqueued_at, enqueue_seq))
            self._reindex_pending_locked()
            # Keep the condition held while persisting so a queued snapshot can
            # never overwrite a running or terminal state.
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
        now = datetime.now(UTC)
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

    def reuse_active(self, job_type: str, dedupe_key: str) -> Job | None:
        """复用当前所有者的活动任务，供请求在检查易变文件前调用。"""
        owner_id = current_job_owner()
        if not owner_id:
            return None
        key = (owner_id, job_type, hashlib.sha256(dedupe_key.strip().encode("utf-8")).hexdigest())
        with self._condition:
            job_id = self._active_dedupe.get(key)
            job = self._jobs.get(job_id) if job_id else None
            if not self._accepting or job is None or job.status in _TERMINAL_STATUSES:
                return None
            job.deduplicated_submissions += 1
            self._deduplicated_submissions += 1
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
        include_details: bool = False,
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
            result.append(job.to_dict() if include_details else job.to_summary())
            if len(result) >= limit:
                break
        return result

    def _queue_stats_locked(self) -> dict[str, Any]:
        now = monotonic()
        queued_by_priority = {name: 0 for name in _PRIORITY_LEVELS}
        oldest_by_priority = {name: 0.0 for name in _PRIORITY_LEVELS}
        queued_by_resource = {name: 0 for name in self._resource_limits}
        blocked_by_resource = {name: 0 for name in self._resource_limits}
        for item in self._pending:
            priority = item.job.priority
            resource = item.resource_class
            wait_seconds = max(0.0, now - item.enqueued_at)
            queued_by_priority[priority] = queued_by_priority.get(priority, 0) + 1
            oldest_by_priority[priority] = max(oldest_by_priority.get(priority, 0.0), wait_seconds)
            queued_by_resource[resource] = queued_by_resource.get(resource, 0) + 1
            limit = self._resource_limits.get(resource, self._max_workers)
            if self._running_by_resource.get(resource, 0) >= limit:
                blocked_by_resource[resource] = blocked_by_resource.get(resource, 0) + 1
        return {
            "max_workers": self._max_workers,
            "queue_size": self._queue_size,
            "capacity": self._capacity,
            "queued": len(self._pending),
            "running": self._running_jobs,
            "in_flight": self._in_flight,
            "available_slots": max(0, self._capacity - self._in_flight),
            "accepting": self._accepting,
            "oldest_queued_wait_seconds": round(max(oldest_by_priority.values(), default=0.0), 3),
            "priority_aging_seconds": self._priority_aging_seconds,
            "active_dedupe_keys": len(self._active_dedupe),
            "submissions": {
                "accepted": self._accepted_submissions,
                "rejected": self._rejected_submissions,
                "deduplicated": self._deduplicated_submissions,
            },
            "priorities": {
                name: {
                    "queued": queued_by_priority.get(name, 0),
                    "running": self._running_by_priority.get(name, 0),
                    "oldest_wait_seconds": round(oldest_by_priority.get(name, 0.0), 3),
                }
                for name in _PRIORITY_LEVELS
            },
            "resources": {
                name: {
                    "queued": queued_by_resource.get(name, 0),
                    "blocked_queued": blocked_by_resource.get(name, 0),
                    "running": self._running_by_resource.get(name, 0),
                    "limit": limit,
                    "available": max(0, limit - self._running_by_resource.get(name, 0)),
                }
                for name, limit in self._resource_limits.items()
            },
        }

    def _owner_queue_stats_locked(self, owner_id: str | None) -> dict[str, Any]:
        """Return active queue telemetry for one browser capability only."""
        owner = owner_id if isinstance(owner_id, str) and owner_id else None
        pending = [item for item in self._pending if owner and item.job.metadata.get("owner_id") == owner]
        running = [item for item in self._running_items.values() if owner and item.job.metadata.get("owner_id") == owner]
        now = monotonic()
        oldest_by_priority = {name: 0.0 for name in _PRIORITY_LEVELS}
        priorities = {}
        for name in _PRIORITY_LEVELS:
            priority_pending = [item for item in pending if item.job.priority == name]
            oldest = max((max(0.0, now - item.enqueued_at) for item in priority_pending), default=0.0)
            oldest_by_priority[name] = oldest
            priorities[name] = {
                "queued": len(priority_pending),
                "running": sum(1 for item in running if item.job.priority == name),
                "oldest_wait_seconds": round(oldest, 3),
            }
        active_items = [*pending, *running]
        return {
            "scope": "owner",
            "max_workers": self._max_workers,
            "queue_size": self._queue_size,
            "capacity": self._capacity,
            "queued": len(pending),
            "running": len(running),
            "in_flight": len(active_items),
            # Global free slots would reveal activity belonging to other owners.
            "available_slots": None,
            "accepting": self._accepting,
            "oldest_queued_wait_seconds": round(max(oldest_by_priority.values(), default=0.0), 3),
            "priority_aging_seconds": self._priority_aging_seconds,
            "active_dedupe_keys": sum(1 for key in self._active_dedupe if owner and key[0] == owner),
            "submissions": {
                "deduplicated": sum(item.job.deduplicated_submissions for item in active_items),
            },
            "priorities": priorities,
            "resources": {
                name: {
                    "queued": sum(1 for item in pending if item.resource_class == name),
                    "running": sum(1 for item in running if item.resource_class == name),
                    "limit": limit,
                }
                for name, limit in self._resource_limits.items()
            },
        }

    def owner_queue_stats(self, owner_id: str | None) -> dict[str, Any]:
        """Return queue metrics without disclosing other owners' workload."""
        with self._condition:
            return self._owner_queue_stats_locked(owner_id)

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
        """Persist active progress at a bounded rate while keeping SSE live."""
        with job._lock:
            if job.status in _TERMINAL_STATUSES:
                # The caller persists the terminal envelope immediately after
                # this notification; do not rewrite an immutable archive twice.
                return
        now = monotonic()
        with job._progress_persist_lock:
            if (
                self._progress_persist_interval > 0
                and now - job._last_progress_persist < self._progress_persist_interval
            ):
                return
            job._last_progress_persist = now
        self._persist(job)

    def _persistence_snapshot(self, job: Job) -> dict[str, Any]:
        """Build a small mutable envelope and archive an oversized result once."""
        snapshot_method = getattr(job, "to_persistence_dict", None)
        snapshot = snapshot_method() if snapshot_method is not None else job.to_dict()
        snapshot["history_format"] = _HISTORY_FORMAT_VERSION
        result = snapshot.get("result")
        if result is None:
            return snapshot

        encoded_result = json.dumps(result, default=str, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        summary = _history_summary(result)
        inline_limit = getattr(self, "_history_inline_result_bytes", 64 * 1024)
        if len(encoded_result) <= inline_limit:
            self._result_archive_path(job.job_id).unlink(missing_ok=True)
            storage = {"mode": "inline", "bytes": len(encoded_result), "summary": summary}
        else:
            compressed_bytes = self._write_result_archive(job.job_id, encoded_result)
            storage = {
                "mode": "gzip_json",
                "bytes": len(encoded_result),
                "compressed_bytes": compressed_bytes,
                "summary": summary,
            }
            snapshot["result"] = None
        if hasattr(job, "result_summary"):
            job.result_summary = dict(summary)
        if hasattr(job, "result_storage"):
            job.result_storage = dict(storage)
        snapshot["result_summary"] = summary
        snapshot["result_storage"] = storage
        return snapshot

    def _persist(self, job: Job):
        """Persist a compact job envelope atomically and serialize writers per job."""
        persisted = False
        try:
            persist_lock = getattr(job, "_persist_lock", None)
            context = persist_lock if persist_lock is not None else nullcontext()
            with context:
                path = self._jobs_dir / f"{job.job_id}.json"
                snapshot = self._persistence_snapshot(job)
                fd, tmp_name = tempfile.mkstemp(
                    dir=self._jobs_dir,
                    prefix=f".{job.job_id}.",
                    suffix=".json.tmp",
                )
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as handle:
                        json.dump(snapshot, handle, default=str, ensure_ascii=False)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(tmp_name, path)
                    persisted = True
                finally:
                    try:
                        os.unlink(tmp_name)
                    except FileNotFoundError:
                        pass
        except Exception:
            logger.warning("Failed to persist job %s", job.job_id, exc_info=True)

        if persisted and getattr(job, "status", None) in _TERMINAL_STATUSES and hasattr(self, "_history_cleanup_lock"):
            try:
                self.cleanup_expired()
            except Exception:
                logger.warning("Failed to clean terminal job history", exc_info=True)

    def _interrupt_pending_jobs(self):
        """Terminalize queued work when a non-waiting shutdown stops workers."""
        with self._condition:
            pending = list(self._pending)
            self._pending.clear()
            for item in pending:
                item.job.queue_position = None
                self._release_dedupe_locked(item.job)
            self._in_flight = max(0, self._in_flight - len(pending))
            self._condition.notify_all()
        for item in pending:
            job = item.job
            with job._lock:
                if job.status not in _TERMINAL_STATUSES:
                    job.status = "interrupted"
                    job.error = "The server shut down before this job started."
                    job.completed_at = datetime.now(UTC)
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
