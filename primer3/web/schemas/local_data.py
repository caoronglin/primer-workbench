"""Schemas for local-first directory data discovery."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class LocalDataCatalogRequest(BaseModel):
    directory: str | None = Field(default=None, max_length=4096)


class LocalDataEntry(BaseModel):
    name: str
    relative_path: str
    kind: str
    size: int
    modified_at: datetime


class LocalDataCatalogResponse(BaseModel):
    root: str
    configured_root: str
    files: list[LocalDataEntry]
    counts: dict[str, int]
    truncated: bool = False
