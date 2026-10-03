"""Bounded multipart parsing helpers."""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import Request, UploadFile
from starlette.requests import ClientDisconnect

from .errors import FileTooLargeError
from .settings import get_settings


async def stage_request_limited(request: Request, directory: Path, limit: int) -> tuple[Path, int]:
    """Stream a raw request body into a bounded on-disk staging file."""
    try:
        declared_size = int(request.headers.get("content-length", "0"))
    except ValueError:
        declared_size = 0
    if declared_size > limit:
        raise FileTooLargeError(declared_size, limit)

    directory.mkdir(parents=True, exist_ok=True)
    staged_path: Path | None = None
    total = 0
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=directory, prefix=".chunk-request-", suffix=".part", delete=False,
        ) as staged:
            staged_path = Path(staged.name)
            async for chunk in request.stream():
                total += len(chunk)
                if total > limit:
                    raise FileTooLargeError(total, limit)
                staged.write(chunk)
        return staged_path, total
    except ClientDisconnect:
        # The client aborted the request body (refresh, cancel, network drop).
        # Nobody can receive a response, and the partial staging file must never
        # survive as ``.chunk-request-*.part`` garbage: drop it, and let the
        # caller decide the (unobservable) reply while the upload stays
        # retryable.  Re-raising after cleanup keeps this helper free of any
        # route-layer response dependency.
        if staged_path is not None:
            staged_path.unlink(missing_ok=True)
        raise
    except Exception:
        if staged_path is not None:
            staged_path.unlink(missing_ok=True)
        raise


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
