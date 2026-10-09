"""Contract for explicit, stable release tags generated after reviewed main CI."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts" / "release-intent.py"
SPEC = importlib.util.spec_from_file_location("release_intent", SOURCE)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def make_repo(tmp_path: Path, request: str | None, version: str = "3.9.0") -> Path:
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "example"\nversion = "{version}"\n'.replace("\n", "\n"),
        encoding="utf-8",
    )
    if request is not None:
        directory = tmp_path / ".github"
        directory.mkdir()
        (directory / "release-intent.json").write_text(request, encoding="utf-8")
    return tmp_path


def test_current_release_intent_matches_project_version():
    assert MODULE.release_tag(ROOT) == "v3.9.0"


def test_release_intent_is_missing_for_normal_repositories(tmp_path):
    assert MODULE.release_tag(make_repo(tmp_path, None)) is None


@pytest.mark.parametrize("request", [
    '{"version":"3.9.0-rc.1"}',
    '{"version":"3.9.0","force":true}',
    '{"version":"3.9.1"}',
    '{"version":"v3.9.0"}',
    '{"version":3.9}',
    '[3,9,0]',
])
def test_reject_unsafe_release_intent(tmp_path, request):
    with pytest.raises(ValueError):
        MODULE.release_tag(make_repo(tmp_path, request))


def test_valid_semver_requires_exact_version(tmp_path):
    assert MODULE.release_tag(make_repo(tmp_path, '{"version":"3.9.0"}')) == "v3.9.0"


def test_invalid_json_does_not_fall_back(tmp_path):
    with pytest.raises(ValueError):
        MODULE.release_tag(make_repo(tmp_path, "{invalid"))
