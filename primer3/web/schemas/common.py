"""Common response schemas."""
from __future__ import annotations

from typing import Any, Generic, TypeVar
from pydantic import BaseModel, Field

T = TypeVar("T")


class StatusResponse(BaseModel):
    """Generic status response."""
    status: str = "ok"
    message: str | None = None


class DataResponse(StatusResponse, Generic[T]):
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


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    offset: int
    limit: int
    has_more: bool
