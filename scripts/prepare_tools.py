#!/usr/bin/env python3
"""Prepare reproducible third-party tool assets under bin/ for a release build.

The repository intentionally does not commit the large NCBI BLAST+ archives. This
script reuses a validated local archive when present, otherwise downloads the
host-platform archive from the official NCBI FTP endpoint. It never writes
credentials or private URLs.
"""
from __future__ import annotations

import argparse
import os
import platform as host_platform
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

BLAST_VERSION = "2.17.0+"
BLAST_BASE_URL = "https://ftp.ncbi.nlm.nih.gov/blast/executables/blast+/2.17.0/"

PLATFORMS = {
    "linux-x86_64": {
        "token": "linux",
        "filename": f"ncbi-blast-{BLAST_VERSION}-x64-linux.tar.gz",
    },
    "windows-x86_64": {
        "token": "win64",
        "filename": f"ncbi-blast-{BLAST_VERSION}-x64-win64.tar.gz",
    },
    "macos-x86_64": {
        "token": "macosx",
        "filename": f"ncbi-blast-{BLAST_VERSION}-x64-macosx.tar.gz",
    },
}
REQUIRED_BLAST_BINARIES = {"blastn", "makeblastdb"}


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _archive_contains_required_tools(path: Path) -> bool:
    try:
        with tarfile.open(path, mode="r:gz") as archive:
            names = {
                Path(member.name).name.removesuffix(".exe")
                for member in archive.getmembers()
                if member.isfile()
            }
    except (OSError, tarfile.TarError):
        return False
    return REQUIRED_BLAST_BINARIES.issubset(names)


def _existing_archive(directory: Path, token: str) -> Path | None:
    candidates = sorted(
        path
        for path in directory.iterdir()
        if (
            path.is_file()
            and BLAST_VERSION in path.name
            and token in path.name
            and path.name.endswith((".gz", ".tgz"))
        )
    )
    for candidate in candidates:
        if _archive_contains_required_tools(candidate):
            return candidate
    return None


def _download(url: str, destination: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "primer3-workbench-release-builder"})
    with urllib.request.urlopen(request, timeout=120) as response, destination.open("wb") as output:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            output.write(chunk)


def prepare_blast(destination: Path, platform_id: str, offline: bool) -> Path:
    spec = PLATFORMS.get(platform_id)
    if spec is None:
        supported = ", ".join(PLATFORMS)
        raise SystemExit(
            f"No native NCBI BLAST+ archive is configured for {platform_id}. "
            f"Supported release targets: {supported}."
        )

    directory = destination / "blast"
    directory.mkdir(parents=True, exist_ok=True)
    existing = _existing_archive(directory, spec["token"])
    if existing:
        print(f"Using validated BLAST+ archive: {existing}")
        return existing
    if offline:
        raise SystemExit(
            f"No validated BLAST+ archive for {platform_id} in {directory}; "
            "rerun without --offline to download it."
        )

    target = directory / spec["filename"]
    url = BLAST_BASE_URL + spec["filename"]
    fd, temporary_name = tempfile.mkstemp(prefix="blast-", suffix=".download", dir=directory)
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        print(f"Downloading BLAST+ {BLAST_VERSION} for {platform_id}...")
        _download(url, temporary)
        if not _archive_contains_required_tools(temporary):
            raise SystemExit(f"Downloaded archive is invalid or missing blastn/makeblastdb: {url}")
        os.replace(temporary, target)
    except (OSError, urllib.error.URLError) as exc:
        raise SystemExit(f"Unable to download BLAST+ from {url}: {exc}") from exc
    finally:
        temporary.unlink(missing_ok=True)
    print(f"Prepared BLAST+ archive: {target}")
    return target


def detect_platform() -> str:
    system = host_platform.system().lower()
    machine = host_platform.machine().lower()
    if system == "linux" and machine in {"x86_64", "amd64"}:
        return "linux-x86_64"
    if system == "windows" and machine in {"x86_64", "amd64"}:
        return "windows-x86_64"
    if system == "darwin" and machine in {"x86_64", "amd64"}:
        return "macos-x86_64"
    raise SystemExit(f"Unsupported native release host: {host_platform.system()} {host_platform.machine()}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=sorted(PLATFORMS), default=None)
    parser.add_argument("--dest", type=Path, default=_repo_root() / "bin")
    parser.add_argument("--offline", action="store_true", help="Use only an existing validated archive")
    args = parser.parse_args()
    platform_id = args.platform or detect_platform()
    prepare_blast(args.dest.expanduser().resolve(), platform_id, args.offline)
    return 0


if __name__ == "__main__":
    sys.exit(main())
