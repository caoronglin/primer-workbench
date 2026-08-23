#!/usr/bin/env python3
"""Verify that the source archive is complete but release-focused."""
from __future__ import annotations

import sys
from pathlib import Path, PurePosixPath
from tarfile import open as tar_open


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: verify-sdist.py path/to/primer_web-*.tar.gz", file=sys.stderr)
        return 2

    archive_path = Path(sys.argv[1])
    with tar_open(archive_path) as archive:
        members = [PurePosixPath(member.name) for member in archive.getmembers() if member.isfile()]

    relative = {PurePosixPath(*path.parts[1:]) for path in members if len(path.parts) > 1}
    required = {
        PurePosixPath("README.md"),
        PurePosixPath("pyproject.toml"),
        PurePosixPath("setup.py"),
        PurePosixPath("primer3/thermoanalysis.c"),
        PurePosixPath("primer3/p3helpers.c"),
        PurePosixPath("primer3/src/libprimer3/LICENSE.txt"),
        PurePosixPath("primer3/web_assets/index.html"),
    }
    missing = sorted(str(path) for path in required - relative)
    forbidden = sorted(
        str(path) for path in relative
        if path.parts and path.parts[0] == "tests"
        or path.suffix in {".so", ".pyd", ".o", ".a", ".pyc", ".gz"}
    )
    frontend_assets = [
        path for path in relative
        if str(path).startswith("primer3/web_assets/assets/")
        and path.suffix in {".js", ".css"}
    ]

    if missing or forbidden or not frontend_assets:
        print(f"sdist verification failed: {archive_path}", file=sys.stderr)
        if missing:
            print(f"missing: {missing}", file=sys.stderr)
        if forbidden:
            print(f"forbidden artifacts: {forbidden}", file=sys.stderr)
        if not frontend_assets:
            print("missing frontend assets", file=sys.stderr)
        return 1

    print(f"sdist verified: {archive_path.name}; {len(frontend_assets)} frontend assets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
