"""Retention sweeps for caches that would otherwise grow without bound.

Two on-disk caches are created while the workbench runs and are not tied to a
job's lifetime:

* ``tmp/<upload_id>`` staging directories for chunked uploads that the client
  abandoned mid-flight;
* ``uploads/<xx>/<genome>/bowtie_windows/<key>`` per-window Bowtie indexes.

Both are swept at startup and then periodically by the app lifespan. The sweep
is idempotent and safe to run while the server is serving requests: entries
belonging to an in-flight upload or index build are recent and therefore kept
(plan.md 2026-09-16 P2-4).
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from .settings import Settings, get_settings
from .storage import UploadStorage

logger = logging.getLogger(__name__)

# Directory name used by BowtieService for cached 10 KB window indexes. Kept
# here so both the writer and the sweeper agree without importing the service
# (which pulls in the native primer3 bindings).
WINDOW_CACHE_DIRNAME = "bowtie_windows"


def prune_directory_cache(directory: Path, limit: int) -> int:
    """Keep the ``limit`` newest child directories, remove the rest.

    ``limit <= 0`` disables pruning. Files directly under ``directory`` are
    never removed: a partially written cache entry may still be in use.
    """
    if limit <= 0 or not directory.is_dir():
        return 0
    entries: list[tuple[int, Path]] = []
    try:
        children = list(directory.iterdir())
    except OSError:
        return 0
    for child in children:
        if not child.is_dir():
            continue
        try:
            entries.append((child.stat().st_mtime_ns, child))
        except OSError:
            continue
    excess = len(entries) - limit
    if excess <= 0:
        return 0
    entries.sort(key=lambda item: item[0])
    removed = 0
    for _stamp, child in entries[:excess]:
        try:
            shutil.rmtree(child, ignore_errors=True)
            removed += 1
        except OSError:
            logger.warning("Could not remove cache directory %s", child, exc_info=True)
    return removed


def prune_all_window_caches(uploads_dir: Path, limit: int) -> int:
    """Prune every per-genome window cache under ``uploads_dir``."""
    if limit <= 0 or not uploads_dir.is_dir():
        return 0
    removed = 0
    for cache_dir in uploads_dir.glob(f"*/*/{WINDOW_CACHE_DIRNAME}"):
        removed += prune_directory_cache(cache_dir, limit)
    return removed


def run_maintenance(settings: Settings | None = None) -> dict[str, int]:
    """Run one retention sweep and return the number of entries removed.

    Synchronous by design: the caller decides whether to offload it to a
    worker thread (the lifespan loop does).
    """
    settings = settings or get_settings()
    storage = UploadStorage()
    summary = {
        "uploads": storage.cleanup_old(ttl_hours=settings.upload_ttl_hours),
        "windows": prune_all_window_caches(storage.uploads_dir, settings.bowtie_window_cache_limit),
    }
    if any(summary.values()):
        logger.info(
            "Retention sweep removed %d abandoned upload(s) and %d window cache(s)",
            summary["uploads"],
            summary["windows"],
        )
    return summary
