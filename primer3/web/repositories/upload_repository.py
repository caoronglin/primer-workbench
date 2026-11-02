"""Thin repository wrapper around UploadStorage."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any, BinaryIO

from ..storage.uploads import UploadStorage as _UploadStorage
from ..storage.uploads import get_settings

_CONTENT_ID_RE = re.compile(r"^[0-9a-f]{64}$", re.IGNORECASE)

# Exact migrations for browser drafts created before genome IDs became content hashes.
# Do not broaden this map with substring matching: a genome name identifies biological
# data and must never be guessed from a loosely similar label.
_LEGACY_DISPLAY_NAME_ALIASES = {
    "玉米b73_v5_genome": "mazie_b73_v5_gnome",
}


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

    def write_chunk_file(
        self, upload_id: str, chunk_index: int, staged_path: Path, expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Publish a server-staged chunk without loading it into memory."""
        return self._storage.write_chunk_file(upload_id, chunk_index, staged_path, expected_sha256)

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

    def resolve_genome_id(self, genome_id: str) -> str:
        """Resolve a legacy display-name reference to a canonical content ID.

        Normal requests already carry a 64-character content hash and remain a
        constant-time pass-through.  Older browser drafts used display names as
        ``genome_id`` values, so only non-hash identifiers inspect the small
        per-genome metadata files.  A name must resolve uniquely; otherwise the
        original value is returned and normal validation reports the bad ID.
        """
        identifier = str(genome_id or "").strip()
        if _CONTENT_ID_RE.fullmatch(identifier):
            return identifier.lower()
        if not identifier:
            return identifier

        exact_matches: set[str] = set()
        identifier_folded = identifier.casefold()
        migrated_name = _LEGACY_DISPLAY_NAME_ALIASES.get(identifier_folded)
        try:
            metadata_paths = self._storage.uploads_dir.glob("*/*/genome_meta.json")
            for meta_path in metadata_paths:
                try:
                    with meta_path.open(encoding="utf-8") as handle:
                        metadata = json.load(handle)
                except (OSError, ValueError, TypeError):
                    continue
                candidate_id = str(metadata.get("genome_id") or meta_path.parent.name)
                if not _CONTENT_ID_RE.fullmatch(candidate_id):
                    continue
                name = str(metadata.get("name") or "").strip()
                persisted_aliases = {
                    str(alias).strip().casefold()
                    for alias in metadata.get("legacy_aliases", [])
                    if isinstance(alias, str) and alias.strip()
                }
                if (
                    name.casefold() == identifier_folded
                    or identifier_folded in persisted_aliases
                    or (migrated_name is not None and name.casefold() == migrated_name)
                ):
                    exact_matches.add(candidate_id.lower())
        except OSError:
            return identifier

        return next(iter(exact_matches)) if len(exact_matches) == 1 else identifier

    def get_path(self, file_hash: str) -> Path | None:
        """Resolve stored file path by canonical hash or a unique legacy name."""
        return self._storage.get_path(self.resolve_genome_id(file_hash))

    def genome_dir(self, genome_id: str) -> Path:
        """Resolve the genome directory for a read; never creates it."""
        return self._storage.genome_dir(self.resolve_genome_id(genome_id))

    def get_genome_dir(self, genome_id: str, *, create: bool = True) -> Path:
        """Resolve the genome directory, creating it unless ``create=False``.

        ``create`` mirrors :meth:`UploadStorage.get_genome_dir`: it stays True by
        default so index/annotation writes keep working, while read callers use
        :meth:`genome_dir` or pass ``create=False``.
        """
        return self._storage.get_genome_dir(self.resolve_genome_id(genome_id), create=create)

    def delete_genome(self, genome_id: str) -> bool:
        """Delete a genome payload and its derived sidecars."""
        return self._storage.delete_genome(self.resolve_genome_id(genome_id))

    def cleanup_old(self, ttl_hours: int | None = None) -> int:
        """Remove uploads older than TTL. Returns count cleaned."""
        if ttl_hours is None:
            ttl_hours = get_settings().upload_ttl_hours
        return self._storage.cleanup_old(ttl_hours)

    @property
    def storage(self) -> _UploadStorage:
        return self._storage


# Process-local repository for the currently configured data root. TestClient and
# embedded callers may construct sequential apps with different PRIMER_DATA_DIR
# values in one Python process, so the singleton must not retain the first app's
# storage paths after the environment changes.
_repo: UploadRepository | None = None
_repo_data_dir: Path | None = None
_repo_lock = threading.Lock()


def get_upload_repository() -> UploadRepository:
    global _repo, _repo_data_dir
    data_dir = get_settings().data_dir.resolve()
    if _repo is None or _repo_data_dir != data_dir:
        with _repo_lock:
            if _repo is None or _repo_data_dir != data_dir:
                _repo = UploadRepository()
                _repo_data_dir = data_dir
    return _repo
