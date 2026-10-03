"""Common response schemas."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

# Upper bound for sequence text accepted in a JSON body. Dict-body endpoints
# (sequence prep, low-level Primer3 calls, quality review) validate against
# this so a single request cannot materialize unbounded text in memory.
# File uploads use the separate PRIMER_MAX_PARSE_SIZE budget.
MAX_REQUEST_SEQUENCE_LENGTH: int = 10_000_000


class StatusResponse(BaseModel):
    """Generic status response."""
    status: str = "ok"
    message: str | None = None


class DataResponse[T](StatusResponse):
    """Response wrapping data payload."""
    data: T


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str | None = None


class ErrorResponse(BaseModel):
    status: str = "error"
    error: ErrorDetail


class PaginatedParams(BaseModel):
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=500)


class PaginatedResponse[T](BaseModel):
    items: list[T]
    total: int
    offset: int
    limit: int
    has_more: bool
