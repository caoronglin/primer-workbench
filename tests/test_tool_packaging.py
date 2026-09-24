from __future__ import annotations

import importlib.util
import io
import shutil
import sys
import tarfile
import zipfile
from pathlib import Path

_MODULE_PATH = Path(__file__).parents[1] / "scripts" / "prepare_tools.py"
_SCRIPTS_PATH = _MODULE_PATH.parent
if str(_SCRIPTS_PATH) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_PATH))
_ARCHIVE_SPEC = importlib.util.spec_from_file_location(
    "tool_archive", _SCRIPTS_PATH / "tool_archive.py"
)
assert _ARCHIVE_SPEC and _ARCHIVE_SPEC.loader
tool_archive = importlib.util.module_from_spec(_ARCHIVE_SPEC)
sys.modules["tool_archive"] = tool_archive
_ARCHIVE_SPEC.loader.exec_module(tool_archive)
_SPEC = importlib.util.spec_from_file_location("prepare_tools", _MODULE_PATH)
assert _SPEC and _SPEC.loader
prepare_tools = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(prepare_tools)


def _write_blast_archive(
    path: Path,
    executable_suffix: str = "",
    binaries: tuple[str, ...] = ("blastn", "makeblastdb"),
) -> None:
    with tarfile.open(path, "w:gz") as archive:
        for executable in binaries:
            name = f"ncbi-blast/bin/{executable}{executable_suffix}"
            payload = name.encode("ascii")
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, fileobj=io.BytesIO(payload))


def _sha256(path: Path) -> str:
    return tool_archive.sha256_file(path)


def _set_blast_sha256(monkeypatch, platform_id: str, sha256: str) -> None:
    monkeypatch.setitem(prepare_tools.PLATFORMS[platform_id], "sha256", sha256)


def test_tool_manifest_keeps_all_external_tools_under_bin():
    manifest = Path("bin/tools-manifest.json").read_text(encoding="utf-8")
    assert "blast" in manifest
    assert "bowtie" in manifest
    assert "samtools" in manifest
    assert "seqkit" in manifest


def test_checksum_manifest_covers_pinned_platforms_and_official_urls():
    manifest = tool_archive.load_manifest()
    assert manifest["bowtie"]["version"] == "1.3.1"
    assert manifest["bowtie"]["platform"] == "linux-x86_64"
    assert manifest["bowtie"]["url"].startswith(
        "https://sourceforge.net/projects/bowtie-bio/files/bowtie/1.3.1/"
    )
    blast_platforms = manifest["blast"]["platforms"]
    assert set(blast_platforms) == {
        "linux-x86_64",
        "windows-x86_64",
        "macos-x86_64",
    }
    assert all(
        spec["url"].startswith("https://ftp.ncbi.nlm.nih.gov/blast/executables/")
        for spec in blast_platforms.values()
    )
    assert all(len(spec["sha256"]) == 64 for spec in blast_platforms.values())
    assert len(manifest["bowtie"]["sha256"]) == 64
    assert manifest["bowtie"]["sha256"] == (
        "e538cf41bc1661981ea19dd187d5feea50a48664e6c879bd0fd2bcde80aa91ca"
    )
    assert manifest["bowtie"]["sha256_provenance"]["kind"] == "upstream-published"
    assert blast_platforms["linux-x86_64"]["sha256"] == (
        "3888112d8207831aa47371d93583c601f058f88b5db22dc782438b039a3a411b"
    )
    assert blast_platforms["windows-x86_64"]["sha256"] == (
        "ccde8788641e8f4137536aaadedfeac2f3599dbbc6166e701b5d89d19fa79038"
    )
    assert blast_platforms["macos-x86_64"]["sha256"] == (
        "0f4cc34dec108ac92a55df676365ce6751171f8377d195c13ee2f59f5e01770c"
    )
    assert all(
        spec["sha256_provenance"]["kind"] == "project-captured-pin"
        for spec in blast_platforms.values()
    )


def test_prepare_blast_reuses_valid_archive_offline(tmp_path, monkeypatch):
    tool_root = tmp_path / "bin"
    archive = tool_root / "blast" / "ncbi-blast-2.17.0+-x64-linux.tar.gz"
    archive.parent.mkdir(parents=True)
    _write_blast_archive(archive)
    _set_blast_sha256(monkeypatch, "linux-x86_64", _sha256(archive))

    assert prepare_tools.prepare_blast(tool_root, "linux-x86_64", offline=True) == archive


def test_prepare_blast_reuses_windows_executable_archive_offline(tmp_path, monkeypatch):
    tool_root = tmp_path / "bin"
    archive = tool_root / "blast" / "ncbi-blast-2.17.0+-x64-win64.tar.gz"
    archive.parent.mkdir(parents=True)
    _write_blast_archive(archive, executable_suffix=".exe")
    _set_blast_sha256(monkeypatch, "windows-x86_64", _sha256(archive))

    assert prepare_tools.prepare_blast(tool_root, "windows-x86_64", offline=True) == archive


def test_prepare_blast_rejects_corrupt_archive_offline(tmp_path, monkeypatch):
    tool_root = tmp_path / "bin"
    archive = tool_root / "blast" / "ncbi-blast-2.17.0+-x64-linux.tar.gz"
    archive.parent.mkdir(parents=True)
    _write_blast_archive(archive)
    expected_sha256 = _sha256(archive)
    with archive.open("ab") as corrupted:
        corrupted.write(b"corruption")
    _set_blast_sha256(monkeypatch, "linux-x86_64", expected_sha256)

    try:
        prepare_tools.prepare_blast(tool_root, "linux-x86_64", offline=True)
    except SystemExit as exc:
        assert "SHA256 mismatch" in str(exc)
    else:
        raise AssertionError("corrupt local archive must be rejected offline")


def test_prepare_blast_rejects_wrong_expected_sha256(tmp_path, monkeypatch):
    tool_root = tmp_path / "bin"
    archive = tool_root / "blast" / "ncbi-blast-2.17.0+-x64-linux.tar.gz"
    archive.parent.mkdir(parents=True)
    _write_blast_archive(archive)
    _set_blast_sha256(monkeypatch, "linux-x86_64", "0" * 64)

    try:
        prepare_tools.prepare_blast(tool_root, "linux-x86_64", offline=True)
    except SystemExit as exc:
        assert "SHA256 mismatch" in str(exc)
    else:
        raise AssertionError("wrong expected checksum must reject the archive")


def test_prepare_blast_rejects_archive_missing_required_binary(tmp_path, monkeypatch):
    tool_root = tmp_path / "bin"
    archive = tool_root / "blast" / "ncbi-blast-2.17.0+-x64-linux.tar.gz"
    archive.parent.mkdir(parents=True)
    _write_blast_archive(archive, binaries=("blastn",))
    _set_blast_sha256(monkeypatch, "linux-x86_64", _sha256(archive))

    try:
        prepare_tools.prepare_blast(tool_root, "linux-x86_64", offline=True)
    except SystemExit as exc:
        assert "makeblastdb" in str(exc)
    else:
        raise AssertionError("archive missing makeblastdb must be rejected")


def test_prepare_blast_verifies_download_before_installing_archive(tmp_path, monkeypatch):
    tool_root = tmp_path / "bin"
    valid_archive = tmp_path / "valid.tar.gz"
    _write_blast_archive(valid_archive)
    expected_sha256 = _sha256(valid_archive)
    _set_blast_sha256(monkeypatch, "linux-x86_64", expected_sha256)

    def write_corrupt_download(url: str, destination: Path) -> None:
        shutil.copyfile(valid_archive, destination)
        with destination.open("ab") as downloaded:
            downloaded.write(b"changed in transit")

    monkeypatch.setattr(prepare_tools, "_download", write_corrupt_download)

    try:
        prepare_tools.prepare_blast(tool_root, "linux-x86_64", offline=False)
    except SystemExit as exc:
        assert "SHA256 mismatch" in str(exc)
    else:
        raise AssertionError("downloaded archive with an incorrect digest must fail")

    assert not (tool_root / "blast" / prepare_tools.PLATFORMS["linux-x86_64"]["filename"]).exists()


def test_prepare_blast_rejects_unsupported_native_arm64_target(tmp_path):
    try:
        prepare_tools.prepare_blast(tmp_path / "bin", "macos-arm64", offline=True)
    except SystemExit as exc:
        assert "Supported release targets" in str(exc)
    else:
        raise AssertionError("macOS arm64 should not claim native BLAST support")


def test_prepare_blast_requires_archive_in_offline_mode(tmp_path, monkeypatch):
    _set_blast_sha256(monkeypatch, "linux-x86_64", "0" * 64)
    try:
        prepare_tools.prepare_blast(tmp_path / "bin", "linux-x86_64", offline=True)
    except SystemExit as exc:
        assert "--offline" in str(exc)
    else:
        raise AssertionError("missing offline archive should fail")


def _write_bowtie_archive(path: Path, members: tuple[str, ...] | None = None) -> None:
    required = (
        "bowtie",
        "bowtie-build",
        "bowtie-align-s",
        "bowtie-build-s",
    )
    with zipfile.ZipFile(path, "w") as archive:
        for name in members or required:
            archive.writestr(f"bowtie-1.3.1-linux-x86_64/{name}", b"fixture")


def test_bowtie_archive_accepts_valid_checksum_and_required_files(tmp_path):
    archive = tmp_path / "bowtie.zip"
    _write_bowtie_archive(archive)

    tool_archive.validate_bowtie_archive(archive, _sha256(archive))


def test_bowtie_archive_rejects_wrong_checksum_before_layout_check(tmp_path, monkeypatch):
    archive = tmp_path / "bowtie.zip"
    _write_bowtie_archive(archive)

    def fail_if_archive_opened(*_args, **_kwargs):
        raise AssertionError("archive was parsed before its checksum was verified")

    monkeypatch.setattr(tool_archive.zipfile, "ZipFile", fail_if_archive_opened)

    try:
        tool_archive.validate_bowtie_archive(archive, "0" * 64)
    except tool_archive.ArchiveIntegrityError as exc:
        assert "SHA256 mismatch" in str(exc)
    else:
        raise AssertionError("Bowtie archive with the wrong digest must be rejected")


def test_bowtie_archive_rejects_missing_required_files(tmp_path):
    archive = tmp_path / "bowtie.zip"
    _write_bowtie_archive(archive, members=("bowtie", "bowtie-align-s", "bowtie-build-s"))

    try:
        tool_archive.validate_bowtie_archive(archive, _sha256(archive))
    except tool_archive.ArchiveIntegrityError as exc:
        assert "bowtie-build" in str(exc)
    else:
        raise AssertionError("Bowtie archive missing bowtie-build must be rejected")


def test_bowtie_archive_rejects_missing_configured_checksum(tmp_path):
    archive = tmp_path / "bowtie.zip"
    _write_bowtie_archive(archive)

    try:
        tool_archive.validate_bowtie_archive(archive, None)
    except tool_archive.ArchiveIntegrityError as exc:
        assert "no verified SHA256" in str(exc)
    else:
        raise AssertionError("archive without a verified digest must be rejected")
