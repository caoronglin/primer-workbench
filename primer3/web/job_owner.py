"""Per-browser ownership for persisted jobs.

The owner token is an opaque HttpOnly cookie. It is only used as a capability
inside the server and is never returned in job payloads.
"""
from __future__ import annotations

import secrets
from contextvars import ContextVar

from fastapi import Request

JOB_OWNER_COOKIE = "primer_job_owner"
_job_owner: ContextVar[str | None] = ContextVar("primer_job_owner", default=None)


def new_owner_token() -> str:
    return secrets.token_urlsafe(32)


def set_job_owner(owner: str | None):
    return _job_owner.set(owner)


def reset_job_owner(token) -> None:
    _job_owner.reset(token)


def current_job_owner() -> str | None:
    return _job_owner.get()


def request_job_owner(request: Request) -> str | None:
    return getattr(request.state, "job_owner", None) or current_job_owner()


def owns_job(job: dict | None, owner: str | None) -> bool:
    if not job or not owner:
        return False
    return (job.get("metadata") or {}).get("owner_id") == owner
