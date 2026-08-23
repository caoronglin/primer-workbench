"""Thin repository wrapper around JobExecutor."""
from __future__ import annotations

from typing import Any

from ..workers.executor import JobExecutor, get_executor, Job


class JobRepository:
    """Provides typed access to the JobExecutor."""

    def __init__(self, executor: JobExecutor | None = None):
        self._executor = executor or get_executor()

    def get(self, job_id: str) -> dict[str, Any] | None:
        """Get job dict by id, or None if not found."""
        job = self._executor.get(job_id)
        if job is None:
            return None
        return job.to_dict()

    def get_job(self, job_id: str) -> Job | None:
        """Get the raw Job object (for internal use by services)."""
        return self._executor.get(job_id)

    def list(
        self,
        job_type: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List jobs with optional filters."""
        return self._executor.list_jobs(job_type=job_type, status=status, limit=limit)

    def cancel(self, job_id: str) -> bool:
        """Cancel a job. Returns True if cancelled, False if not found."""
        return self._executor.cancel(job_id)

    def submit(
        self,
        job_type: str,
        func,
        *,
        metadata: dict[str, Any] | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """Submit a new job and return its dict representation."""
        job = self._executor.submit(job_type, func, metadata=metadata, **kwargs)
        return job.to_dict()

    @property
    def executor(self) -> JobExecutor:
        return self._executor


# Singleton
_repo: JobRepository | None = None


def get_job_repository() -> JobRepository:
    global _repo
    if _repo is None:
        _repo = JobRepository()
    return _repo
