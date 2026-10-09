"""Offline contract checks for the tag release trust boundary."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "verify-release-ref.py"
SPEC = importlib.util.spec_from_file_location("verify_release_ref", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)


@pytest.mark.parametrize("tag", ["v3", "v3.8", "v3.8.5-rc1", "v03.8.5", "v3x8x5", "v3.8.5/foo"])
def test_release_rejects_non_stable_tags(tag):
    with pytest.raises(ValueError, match="stable semantic version"):
        release.validate_tag(tag, "3.8.5")


def test_release_tag_must_equal_project_version():
    release.validate_tag("v3.8.5", "3.8.5")
    with pytest.raises(ValueError, match="disagrees"):
        release.validate_tag("v3.8.6", "3.8.5")


def test_release_checks_annotation_commit_and_main_ancestry(monkeypatch):
    calls = []

    def git(*args):
        calls.append(args)
        if args[:2] == ("cat-file", "-t"):
            return "tag"
        if args[:1] == ("rev-parse",) and "^{commit}" in args[-1]:
            return "a" * 40
        return ""

    monkeypatch.setattr(release, "git", git)
    release.verify_tag_provenance("v3.8.5", "a" * 40)
    assert ("merge-base", "--is-ancestor", "a" * 40, "refs/remotes/origin/main") in calls
    assert ("cat-file", "-t", "refs/tags/v3.8.5") in calls


def test_release_rejects_lightweight_tag(monkeypatch):
    monkeypatch.setattr(release, "git", lambda *_args: "commit")
    with pytest.raises(ValueError, match="annotated"):
        release.verify_tag_provenance("v3.8.5")


def test_release_rejects_tag_moved_after_workflow_event(monkeypatch):
    def git(*args):
        return "tag" if args[:2] == ("cat-file", "-t") else "b" * 40

    monkeypatch.setattr(release, "git", git)
    with pytest.raises(ValueError, match="triggering SHA"):
        release.verify_tag_provenance("v3.8.5", "a" * 40)


def test_release_rejects_unreviewed_branch_tag(monkeypatch):
    import subprocess

    def git(*args):
        if args[:2] == ("cat-file", "-t"):
            return "tag"
        if args[:1] == ("rev-parse",) and "^{commit}" in args[-1]:
            return "a" * 40
        if args[:1] == ("merge-base",):
            raise subprocess.CalledProcessError(1, args)
        return ""

    monkeypatch.setattr(release, "git", git)
    with pytest.raises(ValueError, match="contained in origin/main"):
        release.verify_tag_provenance("v3.8.5", "a" * 40)
