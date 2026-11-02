#!/usr/bin/env python3
"""Validate an explicit, reviewed main-branch release intent.

On main, the portable workflow reads the version from this file only after
all release gates pass. The workflow may create one annotated version tag;
it never publishes an untested or arbitrary caller-supplied ref.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEMVER = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z")


def release_tag(root: Path = ROOT) -> str | None:
    intent = root / ".github" / "release-intent.json"
    if not intent.exists():
        return None
    request = json.loads(intent.read_text(encoding="utf-8"))
    if not isinstance(request, dict) or set(request) != {"version"}:
        raise ValueError("release intent must contain exactly one 'version' key")
    version = request["version"]
    if not isinstance(version, str) or not SEMVER.fullmatch(version):
        raise ValueError("release version must be a stable semantic version X.Y.Z")
    with (root / "pyproject.toml").open("rb") as file:
        current = tomllib.load(file)["project"]["version"]
    if version != current:
        raise ValueError(f"release intent {version} does not match pyproject.toml {current}")
    return f"v{version}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        tag = release_tag(args.root)
    except (ValueError, OSError, json.JSONDecodeError, KeyError) as exc:
        print(f"invalid release intent: {exc}", file=sys.stderr)
        return 1
    if tag:
        print(tag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
