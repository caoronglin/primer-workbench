"""Safe discovery of local reference and template files."""
from __future__ import annotations

import os
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from ..errors import ValidationError
from ..settings import get_settings

MAX_CATALOG_FILES = 5000
FASTA_SUFFIXES = (".fa", ".fasta", ".fna", ".fas", ".faa", ".ffn", ".frn")
ANNOTATION_SUFFIXES = (".gff", ".gff3", ".gtf", ".bed", ".cds")
TABLE_SUFFIXES = (".csv", ".tsv", ".txt", ".json", ".xlsx")


def _kind_for(path: Path) -> str:
    name = path.name.lower()
    if name.endswith(FASTA_SUFFIXES) or name.endswith(tuple(f"{suffix}.gz" for suffix in FASTA_SUFFIXES)):
        return "genome"
    if "cds" in name or path.suffix.lower() in ANNOTATION_SUFFIXES:
        return "cds-reference"
    if "probe" in name or "primer" in name:
        return "primer-template"
    if path.suffix.lower() in TABLE_SUFFIXES:
        return "table"
    return "other"


def _configured_root() -> Path:
    return get_settings().local_data_dir.expanduser().resolve()


def _resolve_allowed(directory: str | None) -> tuple[Path, Path]:
    configured = _configured_root()
    candidate = Path(directory).expanduser().resolve() if directory else configured
    try:
        candidate.relative_to(configured)
    except ValueError as exc:
        raise ValidationError(
            "Directory is outside the configured local data root. Set PRIMER_LOCAL_DATA_ROOT to allow another root."
        ) from exc
    if not candidate.exists() or not candidate.is_dir():
        raise ValidationError(f"Local data directory does not exist: {candidate}")
    return candidate, configured


def catalog_local_data(directory: str | None = None) -> dict:
    root, configured = _resolve_allowed(directory)
    entries: list[dict] = []
    truncated = False
    # Sort one directory at a time rather than materializing and sorting the
    # entire filesystem tree. Stop as soon as a (MAX + 1)th valid file exists.
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(
            (name for name in dirnames if not (Path(dirpath) / name).is_symlink()),
            key=str.lower,
        )
        for name in sorted(filenames, key=str.lower):
            path = Path(dirpath) / name
            if path.is_symlink():
                continue
            try:
                if not path.is_file():
                    continue
                stat = path.stat()
            except OSError:
                continue
            if len(entries) >= MAX_CATALOG_FILES:
                truncated = True
                break
            relative = path.relative_to(root)
            entries.append({
                "name": path.name,
                "relative_path": relative.as_posix(),
                "kind": _kind_for(path),
                "size": stat.st_size,
                "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=UTC),
            })
        if truncated:
            break
    counts = dict(Counter(entry["kind"] for entry in entries))
    return {
        "root": str(root),
        "configured_root": str(configured),
        "files": entries,
        "counts": counts,
        "truncated": truncated,
    }
