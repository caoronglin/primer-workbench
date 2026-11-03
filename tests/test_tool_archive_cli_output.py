"""The tool-archive verifier must keep stdout free of log lines.

`scripts/prepare_bowtie.sh --print-env` is consumed by `eval "$(...)"`, so the
script may only write `export ...` lines to stdout. A human-readable message on
stdout is captured by the caller and executed as a shell command, which aborts
the CNB backend gate with `sh: 1: eval: Verified: not found` (exit 127).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _sandbox(tmp_path: Path) -> tuple[Path, Path]:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    shutil.copy2(SCRIPTS / "verify_tool_archive.py", sandbox / "verify_tool_archive.py")
    shutil.copy2(SCRIPTS / "tool_archive.py", sandbox / "tool_archive.py")

    archive = tmp_path / "bowtie.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        for name in ("bowtie", "bowtie-build", "bowtie-align-s", "bowtie-align-l"):
            handle.writestr(name, "#!/bin/sh\n")

    manifest = json.loads((SCRIPTS / "tool_checksums.json").read_text(encoding="utf-8"))
    manifest["bowtie"]["sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    (sandbox / "tool_checksums.json").write_text(json.dumps(manifest), encoding="utf-8")
    return sandbox, archive


def test_verified_archive_message_goes_to_stderr(tmp_path):
    sandbox, archive = _sandbox(tmp_path)

    result = subprocess.run(
        [sys.executable, str(sandbox / "verify_tool_archive.py"), "bowtie", str(archive)],
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout == "", f"stdout must stay machine-readable, got {result.stdout!r}"
    assert "Verified bowtie archive" in result.stderr


def test_failed_verification_reports_on_stderr(tmp_path):
    sandbox, archive = _sandbox(tmp_path)
    archive.write_bytes(b"not the pinned archive")

    result = subprocess.run(
        [sys.executable, str(sandbox / "verify_tool_archive.py"), "bowtie", str(archive)],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert result.stdout == ""
    assert result.stderr.strip()
