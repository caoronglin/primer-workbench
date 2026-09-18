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
