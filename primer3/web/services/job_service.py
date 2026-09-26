"""Job management service with SSE event stream support."""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

from ..repositories.job_repository import JobRepository, get_job_repository

logger = logging.getLogger(__name__)


class JobService:
    """Manages job lifecycle and provides SSE streaming of job updates."""

    def __init__(self, repo: JobRepository | None = None):
        self._repo = repo or get_job_repository()

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        return self._repo.get(job_id)

    def require_job(self, job_id: str) -> dict[str, Any]:
        job = self._repo.get(job_id)
        if job is None:
            from ..errors import NotFoundError
            raise NotFoundError("Job", job_id)
        return job

    def list_jobs(
        self,
        job_type: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        return self._repo.list(job_type=job_type, status=status, limit=limit)

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        job = self._repo.get_job(job_id)
        if job is None:
            from ..errors import NotFoundError
            raise NotFoundError("Job", job_id)
        cancelled = self._repo.cancel(job_id)
        return {"job_id": job_id, "cancelled": cancelled}

    def submit_job(
        self,
        job_type: str,
        func,
        *,
        metadata: dict[str, Any] | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        return self._repo.submit(job_type, func, metadata=metadata, **kwargs)

    async def event_stream(
        self,
        job_id: str,
        poll_interval: float = 0.5,
        timeout: float = 3600.0,
    ) -> AsyncGenerator[str]:
        """Async generator yielding Server-Sent Events for a job.

        Yields SSE-formatted strings (data: ...\\n\\n) for progress updates
        and final completion/failure.

        Args:
            job_id: Job ID to stream.
            poll_interval: Seconds between polls.
            timeout: Maximum time to wait in seconds.
        """
        job = self._repo.get_job(job_id)
        if job is None:
            yield self._sse_event({"error": "job_not_found", "job_id": job_id})
            return

        # Send current state immediately
        yield self._sse_event(self._repo.get(job_id))

        # Subscribe to progress updates via callback on the raw Job object
        # Keep the newest progress snapshots for slow consumers.
        queue: asyncio.Queue = asyncio.Queue(maxsize=32)
        raw_job = self._repo.get_job(job_id)  # Returns Job object or None
        loop = asyncio.get_running_loop()

        def enqueue_progress(data: dict):
            try:
                if queue.full():
                    queue.get_nowait()
                queue.put_nowait(data)
            except asyncio.QueueEmpty:
                queue.put_nowait(data)
            except asyncio.QueueFull:
                pass

        def on_progress(data: dict):
            loop.call_soon_threadsafe(enqueue_progress, {"type": "progress", "data": data})

        if raw_job is not None:
            raw_job.subscribe(on_progress)

        try:
            start_time = asyncio.get_running_loop().time()
            last_status = self._repo.get(job_id)
            last_status_str = json.dumps(last_status, default=str) if last_status else ""

            while True:
                elapsed = asyncio.get_running_loop().time() - start_time
                if elapsed > timeout:
                    yield self._sse_event({"type": "timeout", "job_id": job_id})
                    break

                try:
                    # Wait for event or timeout
                    event = await asyncio.wait_for(queue.get(), timeout=poll_interval)
                    if event["type"] == "progress":
                        current = self._repo.get(job_id)
                        yield self._sse_event(current)
                        if current and current.get("status") in ("completed", "failed", "cancelled", "interrupted"):
                            break
                except TimeoutError:
                    # Poll for status change
                    current = self._repo.get(job_id)
                    current_str = json.dumps(current, default=str) if current else ""
                    if current_str != last_status_str:
                        last_status_str = current_str
                        yield self._sse_event(current)
                    if current and current.get("status") in ("completed", "failed", "cancelled", "interrupted"):
                        break

                # Check if job is done
                current = self._repo.get(job_id)
                if current and current.get("status") in ("completed", "failed", "cancelled", "interrupted"):
                    yield self._sse_event(current)
                    break
        finally:
            if raw_job is not None:
                raw_job.unsubscribe(on_progress)

    @staticmethod
    def _sse_event(data: Any) -> str:
        """Format data as SSE event string."""
        if data is None:
            return ""
        return f"data: {json.dumps(data, default=str)}\n\n"


# Singleton
_service: JobService | None = None


def get_job_service() -> JobService:
    global _service
    if _service is None:
        _service = JobService()
    return _service
