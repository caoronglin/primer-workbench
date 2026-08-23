#!/usr/bin/env python3
"""Fail when a Primer3 Workbench wheel omits runtime-critical artifacts."""
from __future__ import annotations

import sys
from pathlib import Path
from zipfile import ZipFile


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: verify-wheel.py path/to/primer_web-*.whl", file=sys.stderr)
        return 2

    wheel = Path(sys.argv[1])
    with ZipFile(wheel) as archive:
        names = set(archive.namelist())

    required = {"primer3/web_assets/index.html"}
    assets = {
        name for name in names
        if name.startswith("primer3/web_assets/assets/")
        and name.endswith((".js", ".css"))
    }
    extensions = {
        name for name in names
        if name.startswith("primer3/") and name.endswith((".so", ".pyd"))
    }
    license_files = {
        name for name in names
        if ".dist-info/licenses/" in name and name.endswith("LICENSE.txt")
    }

    missing = sorted(required - names)
    canonical_dir = Path("frontend/dist/assets")
    canonical_assets = set()
    if canonical_dir.is_dir():
        canonical_assets = {
            f"primer3/web_assets/assets/{path.name}"
            for path in canonical_dir.iterdir()
            if path.is_file() and path.suffix in {".js", ".css"}
        }
    stale_assets = sorted(assets - canonical_assets) if canonical_assets else []
    omitted_assets = sorted(canonical_assets - assets) if canonical_assets else []

    if missing or not assets or len(extensions) < 2 or not license_files or stale_assets or omitted_assets:
        print(f"wheel verification failed: {wheel}", file=sys.stderr)
        if missing:
            print(f"missing: {missing}", file=sys.stderr)
        if not assets:
            print("missing hashed frontend assets", file=sys.stderr)
        if len(extensions) < 2:
            print(f"expected two native extensions, found: {sorted(extensions)}", file=sys.stderr)
        if not license_files:
            print("missing packaged GPL license", file=sys.stderr)
        if stale_assets:
            print(f"stale frontend assets: {stale_assets}", file=sys.stderr)
        if omitted_assets:
            print(f"omitted frontend assets: {omitted_assets}", file=sys.stderr)
        return 1

    print(
        f"wheel verified: {wheel.name}; "
        f"{len(assets)} frontend assets; {len(extensions)} native extensions"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
