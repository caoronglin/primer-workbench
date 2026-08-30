"""Thin repository wrapper around JobExecutor."""
from __future__ import annotations

from typing import Any

from ..workers.executor import Job, JobExecutor, get_executor


class JobRepository:
    """Provides typed access to the JobExecutor."""

    def __init__(self, executor: JobExecutor | None = None):
        self._executor = executor

    def get(self, job_id: str, owner_id: str | None = None) -> dict[str, Any] | None:
        """Get an owned job dict by id, or None if not found."""
        job = self.executor.get(job_id, owner_id=owner_id)
        if job is None:
            return None
        return job.to_dict()

    def get_job(self, job_id: str, owner_id: str | None = None) -> Job | None:
        """Get the raw owned Job object for internal streaming."""
        return self.executor.get(job_id, owner_id=owner_id)

    def list(
        self,
        job_type: str | None = None,
        status: str | None = None,
        limit: int = 50,
        owner_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """List bounded, compact history summaries."""
        return self.executor.list_jobs(
            job_type=job_type,
            status=status,
            limit=limit,
            owner_id=owner_id,
        )

    def cancel(self, job_id: str, owner_id: str | None = None) -> bool:
        """Cancel an owned job. Returns False when it is not visible."""
        return self.executor.cancel(job_id, owner_id=owner_id)

    def submit(
        self,
        job_type: str,
        func,
        *,
        metadata: dict[str, Any] | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        """Submit a new job and return its dict representation."""
        job = self.executor.submit(job_type, func, metadata=metadata, **kwargs)
        return job.to_dict()

    @property
    def executor(self) -> JobExecutor:
        return self._executor or get_executor()


# Singleton
_repo: JobRepository | None = None


def get_job_repository() -> JobRepository:
    global _repo
    if _repo is None:
        _repo = JobRepository()
    return _repo
