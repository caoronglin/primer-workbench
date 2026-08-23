"""Bounded multipart parsing helpers."""
from __future__ import annotations

from fastapi import UploadFile

from .errors import FileTooLargeError
from .settings import get_settings


async def read_upload_limited(upload: UploadFile, limit: int | None = None) -> bytes:
    """Read an UploadFile in bounded chunks, rejecting oversized payloads."""
    limit = limit if limit is not None else get_settings().max_parse_size
    if limit < 0:
        raise ValueError("parse size limit must be non-negative")
    total = 0
    parts: list[bytes] = []
    chunk_size = min(get_settings().chunk_size, max(1, limit))
    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise FileTooLargeError(total, limit)
        parts.append(chunk)
    return b"".join(parts)
