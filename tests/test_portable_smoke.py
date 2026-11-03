"""Archive safety and truthful failure reports for the frozen-feature gate."""
import importlib.util
import io
import json
import os
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("portable_smoke", Path("scripts/smoke-portable.py"))
_SMOKE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_SMOKE)
_BINARY_NAME = "primer-backend.exe" if os.name == "nt" else "primer-backend"


@pytest.mark.parametrize("archive_kind", ["zip", "tar"])
def test_extract_carrier_locates_only_the_native_backend(tmp_path, archive_kind):
    member = f"carrier/primer-backend/{_BINARY_NAME}"
    archive = tmp_path / f"carrier.{archive_kind}"
    if archive_kind == "zip":
        with zipfile.ZipFile(archive, "w") as source:
            source.writestr(member, b"fake executable")
    else:
        with tarfile.open(archive, "w") as source:
            entry = tarfile.TarInfo(member)
            entry.size = len(b"fake executable")
            entry.mode = 0o755
            source.addfile(entry, io.BytesIO(b"fake executable"))
    binary = _SMOKE.extract_archive(archive, tmp_path / "extracted")
    assert binary.name == _BINARY_NAME
    assert binary.read_bytes() == b"fake executable"


def test_zip_parent_escape_is_rejected_before_extraction(tmp_path):
    archive = tmp_path / "escape.zip"
    with zipfile.ZipFile(archive, "w") as source:
        source.writestr("../escape", b"unsafe")
    with pytest.raises(ValueError, match="Unsafe ZIP"):
        _SMOKE.extract_archive(archive, tmp_path / "extracted")
    assert not (tmp_path / "escape").exists()


def test_tar_parent_escape_is_rejected(tmp_path):
    archive = tmp_path / "escape.tar"
    with tarfile.open(archive, "w") as source:
        entry = tarfile.TarInfo("../escape")
        source.addfile(entry)
    with pytest.raises(tarfile.OutsideDestinationError):
        _SMOKE.extract_archive(archive, tmp_path / "extracted")
    assert not (tmp_path / "escape").exists()


def test_multiple_executables_cannot_silently_choose_the_wrong_one(tmp_path):
    archive = tmp_path / "duplicate.zip"
    with zipfile.ZipFile(archive, "w") as source:
        source.writestr(f"a/{_BINARY_NAME}", b"one")
        source.writestr(f"b/{_BINARY_NAME}", b"two")
    with pytest.raises(RuntimeError, match="Expected one frozen backend, found 2"):
        _SMOKE.extract_archive(archive, tmp_path / "extracted")


def test_native_calls_use_valid_arguments_not_platform_specific_usage_errors(tmp_path):
    commands = _SMOKE.companion_invocations(tmp_path)
    assert len(commands) == 6
    assert commands["ntdpal"] == [_SMOKE.SEQ[:20], _SMOKE.SEQ[:20], "g"]
    assert commands["long_seq_tm_test"] == [_SMOKE.SEQ, "0", "20"]
    assert "--help" not in [argument for arguments in commands.values() for argument in arguments]
    assert str(tmp_path / "primer3/src/libprimer3/primer3_config") in commands["ntthal"]


def test_nonexistent_binary_writes_failed_report_and_nonzero_exit(tmp_path, monkeypatch):
    report = tmp_path / "report.json"
    monkeypatch.setattr(sys, "argv", ["smoke-portable.py", "--binary", str(tmp_path / "missing"),
                                      "--output", str(report)])
    assert _SMOKE.main() == 1
    result = json.loads(report.read_text(encoding="utf-8"))
    assert result["status"] == "failed"
    assert "FileNotFoundError" in result["error"]
    assert result["checks"] == []
    assert not list(tmp_path.glob("primer-portable-*"))


def test_blast_timeout_budget_is_configurable(monkeypatch):
    """A slow CI container must not fail the frozen BLAST check on wall clock.

    The check still requires the bundled BLAST to build a database and find the
    reference; only the time budget adapts to the host.
    """
    monkeypatch.delenv("PRIMER_SMOKE_BLAST_TIMEOUT", raising=False)
    assert _SMOKE._blast_timeout() == 180

    monkeypatch.setenv("PRIMER_SMOKE_BLAST_TIMEOUT", "600")
    assert _SMOKE._blast_timeout() == 600

    monkeypatch.setenv("PRIMER_SMOKE_BLAST_TIMEOUT", "not-a-number")
    assert _SMOKE._blast_timeout() == 180

    monkeypatch.setenv("PRIMER_SMOKE_BLAST_TIMEOUT", "0")
    assert _SMOKE._blast_timeout() == 180
