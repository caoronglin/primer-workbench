"""Job management service with SSE event stream support."""
from __future__ import annotations

import logging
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

# Singleton
_service: JobService | None = None


def get_job_service() -> JobService:
    global _service
    if _service is None:
        _service = JobService()
    return _service
