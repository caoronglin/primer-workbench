from __future__ import annotations

import importlib.util
import io
import tarfile
from pathlib import Path

_MODULE_PATH = Path(__file__).parents[1] / "scripts" / "prepare_tools.py"
_SPEC = importlib.util.spec_from_file_location("prepare_tools", _MODULE_PATH)
assert _SPEC and _SPEC.loader
prepare_tools = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(prepare_tools)


def _write_blast_archive(path: Path, executable_suffix: str = "") -> None:
    with tarfile.open(path, "w:gz") as archive:
        for executable in ("blastn", "makeblastdb"):
            name = f"ncbi-blast/bin/{executable}{executable_suffix}"
            payload = name.encode("ascii")
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, fileobj=io.BytesIO(payload))


def test_tool_manifest_keeps_all_external_tools_under_bin():
    manifest = Path("bin/tools-manifest.json").read_text(encoding="utf-8")
    assert "blast" in manifest
    assert "bowtie" in manifest
    assert "samtools" in manifest
    assert "seqkit" in manifest


def test_prepare_blast_reuses_valid_archive_offline(tmp_path):
    tool_root = tmp_path / "bin"
    archive = tool_root / "blast" / "ncbi-blast-2.17.0+-x64-linux.tar.gz"
    archive.parent.mkdir(parents=True)
    _write_blast_archive(archive)

    assert prepare_tools.prepare_blast(tool_root, "linux-x86_64", offline=True) == archive


def test_prepare_blast_reuses_windows_executable_archive_offline(tmp_path):
    tool_root = tmp_path / "bin"
    archive = tool_root / "blast" / "ncbi-blast-2.17.0+-x64-win64.tar.gz"
    archive.parent.mkdir(parents=True)
    _write_blast_archive(archive, executable_suffix=".exe")

    assert prepare_tools.prepare_blast(tool_root, "windows-x86_64", offline=True) == archive


def test_prepare_blast_rejects_unsupported_native_arm64_target(tmp_path):
    try:
        prepare_tools.prepare_blast(tmp_path / "bin", "macos-arm64", offline=True)
    except SystemExit as exc:
        assert "Supported release targets" in str(exc)
    else:
        raise AssertionError("macOS arm64 should not claim native BLAST support")


def test_prepare_blast_requires_archive_in_offline_mode(tmp_path):
    try:
        prepare_tools.prepare_blast(tmp_path / "bin", "linux-x86_64", offline=True)
    except SystemExit as exc:
        assert "--offline" in str(exc)
    else:
        raise AssertionError("missing offline archive should fail")
