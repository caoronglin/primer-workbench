"""Single source for the web application version.

`pyproject.toml` remains the authoritative version; installed packages expose
it through importlib.metadata. The fallback keeps source-tree runs and frozen
bundles (which may not ship dist-info) working, and CI checks that it matches
`pyproject.toml`.
"""
from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

FALLBACK_VERSION = "3.8.3"


def app_version() -> str:
    """Return the installed distribution version, or the source fallback."""
    try:
        return version("primer-web")
    except PackageNotFoundError:
        return FALLBACK_VERSION
