"""Version sources must agree with pyproject.toml.

`scripts/check-version-sync.py` is the CI gate for machine-readable version
strings; these tests run it and also compare the runtime lookup the app uses.
"""
from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_version_sync_script_passes():
    result = subprocess.run(
        [sys.executable, "scripts/check-version-sync.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "Version sources are in sync." in result.stdout


def test_app_version_matches_pyproject():
    from primer3.web._version import app_version

    declared = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert app_version() == declared


def test_no_stale_build_metadata_shadows_the_version():
    """A leftover `*.egg-info` in the repo root outranks site-packages.

    The working directory is first on `sys.path`, so a stale egg-info from an
    earlier editable install is what `importlib.metadata` finds. Every previous
    bump got away with it because the leftover happened to carry the same
    version being installed; 3.9.0 exposed it. The application then reports a
    version that no released artifact has ever carried, and nothing in CI says
    so because the real dist-info is correct.
    """
    for stale in sorted(ROOT.glob("*.egg-info")) + sorted(ROOT.glob("*.dist-info")):
        pkg_info = stale / "PKG-INFO"
        if not pkg_info.exists():
            continue
        version_line = next(
            (line for line in pkg_info.read_text(encoding="utf-8").splitlines() if line.startswith("Version:")),
            None,
        )
        assert version_line is not None, f"{stale.name} has no Version: line"
        raise AssertionError(
            f"{stale.name} in the repo root shadows the installed metadata and reports "
            f"{version_line.removeprefix('Version:').strip()}. Delete it (it is a build "
            f"artefact and git-ignored) so app_version() reads the real dist-info."
        )
