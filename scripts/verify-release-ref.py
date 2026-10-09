#!/usr/bin/env python3
"""Gate immutable release provenance before any write-capable release job.

Run this only on a version tag. Unlike check-version-sync.py, this also
checks Git's actual tag object and its relationship to the reviewed main.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z")


def validate_tag(tag: str, project_version: str) -> None:
    if not VERSION_TAG.fullmatch(tag):
        raise ValueError(f"release tag must be a stable semantic version (vX.Y.Z): {tag!r}")
    if tag != f"v{project_version}":
        raise ValueError(f"release tag {tag!r} disagrees with pyproject.toml version {project_version!r}")


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(ROOT), *args], text=True, stderr=subprocess.STDOUT
    ).strip()


def verify_tag_provenance(tag: str, expected_sha: str | None = None) -> None:
    tag_ref = f"refs/tags/{tag}"
    if git("cat-file", "-t", tag_ref) != "tag":
        raise ValueError(f"{tag} must be an annotated tag (lightweight tags are not releases)")
    commit = git("rev-parse", f"{tag_ref}^{{commit}}")
    if expected_sha and commit != expected_sha:
        raise ValueError("release tag commit differs from the workflow triggering SHA")
    # A complete checkout is required so the reviewed main commit is available.
    try:
        git("rev-parse", "--verify", "refs/remotes/origin/main")
        git("merge-base", "--is-ancestor", commit, "refs/remotes/origin/main")
    except subprocess.CalledProcessError as exc:
        raise ValueError("release tag must point to a commit already contained in origin/main") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True, help="release tag, e.g. v3.8.5")
    parser.add_argument("--expected-sha", default=None, help="workflow GITHUB_SHA")
    args = parser.parse_args()
    try:
        with (ROOT / "pyproject.toml").open("rb") as file:
            project_version = tomllib.load(file)["project"]["version"]
        validate_tag(args.tag, project_version)
        verify_tag_provenance(args.tag, args.expected_sha)
    except (OSError, ValueError, subprocess.CalledProcessError, KeyError) as exc:
        print(f"release provenance gate failed: {exc}", file=sys.stderr)
        return 1
    print(f"release provenance verified: {args.tag} -> {args.expected_sha or 'reviewed main commit'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
