"""Storage path utilities."""
from __future__ import annotations

from pathlib import Path

from ..settings import get_settings


def get_data_dir() -> Path:
    return get_settings().data_dir


def get_uploads_dir() -> Path:
    return get_settings().uploads_dir


def get_jobs_dir() -> Path:
    return get_settings().jobs_dir


def get_tmp_dir() -> Path:
    return get_settings().tmp_dir
