#!/usr/bin/env python3
"""Check that every current-facing version source matches pyproject.toml.

Machine-readable sources must match exactly; README.md and SECURITY.md are
checked because they carry the supported-version statement. Historical
documents (CHANGELOG, release records, packaging examples) may keep older
versions on purpose and are not checked.
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def pyproject_version() -> str:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return data["project"]["version"]


def package_json_version() -> str:
    return json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))["version"]


def fallback_version() -> str | None:
    match = re.search(r'FALLBACK_VERSION\s*=\s*"([^"]+)"', (ROOT / "primer3" / "web" / "_version.py").read_text(encoding="utf-8"))
    return match.group(1) if match else None


def dockerfile_label_version() -> str | None:
    match = re.search(r'version="([0-9][^"]*)"', (ROOT / "Dockerfile").read_text(encoding="utf-8"))
    return match.group(1) if match else None


def compose_image_version() -> str | None:
    match = re.search(r"image:\s*primer-workbench:([0-9][^\s]+)", (ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    return match.group(1) if match else None


def doc_versions(relative: str) -> set[str]:
    text = (ROOT / relative).read_text(encoding="utf-8")
    return set(re.findall(r"v(\d+\.\d+\.\d+)", text))


def main() -> int:
    version = pyproject_version()
    checks = {
        "pyproject.toml": version,
        "frontend/package.json": package_json_version(),
        "primer3/web/_version.py": fallback_version(),
        "Dockerfile": dockerfile_label_version(),
        "docker-compose.yml": compose_image_version(),
    }
    failures = {name: value for name, value in checks.items() if value != version}
    doc_mismatches = {
        relative: sorted(versions - {version})
        for relative in ("README.md", "SECURITY.md")
        if (versions := doc_versions(relative)) - {version}
    }

    print(f"Authoritative version (pyproject.toml): {version}")
    for name, value in checks.items():
        print(f"  {'OK ' if value == version else 'BAD'} {name}: {value}")
    for relative, versions in doc_mismatches.items():
        print(f"  BAD {relative} mentions {versions}")

    if failures or doc_mismatches:
        print("ERROR: version sources are out of sync.", file=sys.stderr)
        return 1
    print("Version sources are in sync.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
