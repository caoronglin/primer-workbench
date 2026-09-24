"""Integrity and layout checks for downloaded Bowtie and BLAST archives."""
from __future__ import annotations

import hashlib
import json
import re
import tarfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

MANIFEST_PATH = Path(__file__).with_name("tool_checksums.json")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
REQUIRED_BLAST_BINARIES = {"blastn", "makeblastdb"}
REQUIRED_BOWTIE_BINARIES = {"bowtie", "bowtie-build"}
OPTIONAL_BOWTIE_BINARIES = {
    "bowtie-align-s",
    "bowtie-align-l",
    "bowtie-build-s",
    "bowtie-build-l",
    "bowtie-inspect",
    "bowtie-inspect-s",
    "bowtie-inspect-l",
}


class ArchiveIntegrityError(ValueError):
    """Raised when an archive has an untrusted digest or invalid layout."""


def load_manifest() -> dict[str, Any]:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(path: Path, expected_sha256: str | None) -> None:
    require_expected_sha256(expected_sha256)
    try:
        actual_sha256 = sha256_file(path)
    except OSError as exc:
        raise ArchiveIntegrityError(f"cannot read archive for SHA256 verification: {path}") from exc
    if actual_sha256 != expected_sha256:
        raise ArchiveIntegrityError(
            f"SHA256 mismatch for {path.name}: expected {expected_sha256}, "
            f"got {actual_sha256}"
        )


def require_expected_sha256(expected_sha256: str | None) -> None:
    if not isinstance(expected_sha256, str) or not _SHA256_RE.fullmatch(expected_sha256):
        raise ArchiveIntegrityError(
            "no verified SHA256 is configured for this pinned tool archive"
        )


def validate_blast_archive(path: Path, expected_sha256: str | None) -> None:
    """Verify digest first, then require blastn and makeblastdb tar members."""
    verify_sha256(path, expected_sha256)
    try:
        with tarfile.open(path, mode="r:gz") as archive:
            names = {
                PurePosixPath(member.name).name.removesuffix(".exe")
                for member in archive.getmembers()
                if member.isfile()
            }
    except (EOFError, OSError, tarfile.TarError, ValueError) as exc:
        raise ArchiveIntegrityError(f"invalid BLAST archive {path.name}: {exc}") from exc
    missing = REQUIRED_BLAST_BINARIES - names
    if missing:
        raise ArchiveIntegrityError(
            "BLAST archive is missing required binaries: " + ", ".join(sorted(missing))
        )


def validate_bowtie_archive(path: Path, expected_sha256: str | None) -> None:
    """Verify digest first, then require the release's Bowtie executable set."""
    verify_sha256(path, expected_sha256)
    try:
        with zipfile.ZipFile(path) as archive:
            names = {
                PurePosixPath(member.filename).name
                for member in archive.infolist()
                if not member.is_dir()
            }
    except (EOFError, OSError, ValueError, zipfile.BadZipFile) as exc:
        raise ArchiveIntegrityError(f"invalid Bowtie archive {path.name}: {exc}") from exc

    missing = REQUIRED_BOWTIE_BINARIES - names
    if missing:
        raise ArchiveIntegrityError(
            "Bowtie archive is missing required binaries: " + ", ".join(sorted(missing))
        )
    available_optional = names & OPTIONAL_BOWTIE_BINARIES
    if len(available_optional) < 2:
        raise ArchiveIntegrityError("Bowtie archive is missing its executable dispatch files")
