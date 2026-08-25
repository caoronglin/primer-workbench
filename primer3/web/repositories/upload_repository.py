"""Thin repository wrapper around UploadStorage."""
from __future__ import annotations

from pathlib import Path
from typing import Any, BinaryIO

from ..storage.uploads import UploadStorage as _UploadStorage, get_settings


class UploadRepository:
    """Provides typed access to upload storage."""

    def __init__(self, storage: _UploadStorage | None = None):
        self._storage = storage or _UploadStorage()

    def init_upload(
        self,
        filename: str,
        file_size: int,
        content_type: str | None = None,
        file_hash: str | None = None,
    ) -> dict[str, Any]:
        """Initialize a chunked upload."""
        return self._storage.init_upload(filename, file_size, content_type)

    def write_chunk(self, upload_id: str, chunk_index: int, data: bytes, expected_sha256: str | None = None) -> dict[str, Any]:
        """Write a single chunk."""
        return self._storage.write_chunk(upload_id, chunk_index, data, expected_sha256)

    def complete_upload(
        self,
        upload_id: str,
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Finalize an upload, returning file_hash and stored_path."""
        return self._storage.complete_upload(upload_id, expected_sha256)

    def save_stream(
        self,
        filename: str,
        stream: BinaryIO,
        content_type: str | None = None,
        format_hint: str | None = None,
    ) -> dict[str, Any]:
        return self._storage.save_stream(filename, stream, content_type, format_hint)

    def save_file(
        self,
        filename: str,
        data: bytes,
        content_type: str | None = None,
    ) -> dict[str, Any]:
        """Save a complete file (small uploads via multipart)."""
        return self._storage.save_multipart(filename, data, content_type)

    def get_path(self, file_hash: str) -> Path | None:
        """Resolve stored file path by content hash."""
        return self._storage.get_path(file_hash)

    def get_genome_dir(self, genome_id: str) -> Path:
        """Get (create if needed) the directory for genome data."""
        return self._storage.get_genome_dir(genome_id)

    def delete_genome(self, genome_id: str) -> bool:
        """Delete a genome payload and its derived sidecars."""
        return self._storage.delete_genome(genome_id)

    def cleanup_old(self, ttl_hours: int | None = None) -> int:
        """Remove uploads older than TTL. Returns count cleaned."""
        if ttl_hours is None:
            ttl_hours = get_settings().upload_ttl_hours
        return self._storage.cleanup_old(ttl_hours)

    @property
    def storage(self) -> _UploadStorage:
        return self._storage


# Singleton
_repo: UploadRepository | None = None


def get_upload_repository() -> UploadRepository:
    global _repo
    if _repo is None:
        _repo = UploadRepository()
    return _repo
