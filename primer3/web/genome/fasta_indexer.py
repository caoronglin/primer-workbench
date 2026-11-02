"""FASTA index backend selection and standard .fai interoperability.

The workbench keeps its JSON metadata index for API compatibility, while using
mature external tools when available to build a standard samtools/FAIDX
sidecar. SeqKit is supported as an opt-in or auto fallback; it is a FASTA/Q
utility, not a replacement for BLAST or the annotation index.
"""
from __future__ import annotations

import logging
import os
import platform
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from .bgzf import is_bgzf
from .fasta_stream import FastaIndex, FastaIndexEntry, payload_sha256
from .fasta_stream import index_fasta as python_index_fasta

logger = logging.getLogger(__name__)


class FastaIndexBackendError(RuntimeError):
    """Raised when an explicitly selected external indexer cannot run."""


def _source_state(path: Path) -> dict[str, Any]:
    """Describe the bytes an index was built from, including a content digest.

    ``size`` + ``mtime_ns`` alone cannot detect an in-place edit that restores
    mtime, and for BGZF such an edit (a rewritten ``ISIZE`` trailer, which the
    member CRC32 does not cover) silently shifts every later random-access read
    -- see ``.ai-memory/20260926/ablation/verify-BGZF-V12.md`` S1.  The
    ``sha256`` recorded here is the SHA-256 of the stored payload, i.e. exactly
    the digest the content-addressed upload store already computes
    (``uploads._sha256_file``, stored as ``file_hash``/genome id).

    Tradeoff: the hash is recomputed from the payload rather than trusted from
    the upload record.  ``index_fasta_with_backend`` is called by
    ``GenomeService`` with a path only, so the already-known ``file_hash`` is
    not available here, and trusting a recorded digest without reading the bytes
    would not detect the same-size in-place tamper this fix is about.  Cost is
    one extra sequential read per index build: for BGZF it is fused with the
    verified block-table scan and reads only the compressed payload; measured
    35.7 ms for a 50 MB plain FASTA and 0 ms extra for a 16 MB / 51 MB BGZF at
    index time.  Nothing is paid per read.
    """
    stat = path.stat()
    return {
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "sha256": payload_sha256(path),
    }


def _bundled_binary_candidates(tool: str, name: str) -> Iterator[Path]:
    roots: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass) / "bin" / tool)
    source_root = Path(__file__).resolve().parents[3]
    roots.extend([source_root / "bin" / tool, Path.cwd() / "bin" / tool])
    seen: set[Path] = set()
    for root in roots:
        for candidate in (root / name, root / "bin" / name):
            if candidate not in seen:
                seen.add(candidate)
                yield candidate
        if not root.is_dir():
            continue
        try:
            children = sorted(root.iterdir())
        except OSError:
            continue
        for child in children:
            if not child.is_dir():
                continue
            for candidate in (child / name, child / "bin" / name):
                if candidate not in seen:
                    seen.add(candidate)
                    yield candidate


def _binary(value: str | Path | None, name: str, tool: str) -> Path | None:
    candidate = Path(value).expanduser() if value else None
    if candidate and candidate.is_dir():
        candidate = candidate / name
    if candidate and candidate.is_file():
        return candidate
    found = shutil.which(str(value)) if value else None
    if found:
        return Path(found)
    for bundled in _bundled_binary_candidates(tool, name):
        if bundled.is_file():
            return bundled
    found = shutil.which(name)
    return Path(found) if found else None


def _sidecar_candidates(file_path: Path) -> list[Path]:
    candidates = [
        Path(str(file_path) + ".fai"),
        Path(str(file_path) + ".seqkit.fai"),
        file_path.with_suffix(file_path.suffix + ".seqkit.fai"),
        file_path.with_suffix(".fai"),
    ]
    return list(dict.fromkeys(candidates))


def _parse_fai(fai_path: Path, fasta_path: Path) -> FastaIndex:
    entries: dict[str, FastaIndexEntry] = {}
    with fai_path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            fields = line.rstrip("\r\n").split("\t")
            if len(fields) < 5:
                raise FastaIndexBackendError(f"Invalid .fai line {line_number}: expected 5 columns")
            seqid = fields[0]
            if not seqid:
                raise FastaIndexBackendError(f"Invalid .fai line {line_number}: empty sequence ID")
            if seqid in entries:
                raise FastaIndexBackendError(f"Duplicate sequence ID in .fai: {seqid}")
            try:
                # samtools .fai columns: NAME, LENGTH, OFFSET, LINEBASES, LINEWIDTH.
                # LINEBASES counts bases per line; LINEWIDTH counts bytes per line
                # (including embedded whitespace and the newline).  They differ
                # whenever a sequence line carries intra-line spaces/tabs.
                length, offset, line_bases, line_bytes = (int(value) for value in fields[1:5])
            except ValueError as exc:
                raise FastaIndexBackendError(f"Invalid numeric value in .fai line {line_number}") from exc
            if min(length, offset, line_bases, line_bytes) < 0:
                raise FastaIndexBackendError(f"Negative value in .fai line {line_number}")
            if length and (line_bases <= 0 or line_bytes < line_bases):
                raise FastaIndexBackendError(f"Invalid line geometry in .fai line {line_number}")
            entries[seqid] = FastaIndexEntry(
                seqid=seqid,
                description="",
                length=length,
                offset=offset,
                line_width=line_bases,
                line_bytes=line_bytes,
            )
    if not entries:
        raise FastaIndexBackendError("FASTA index is empty")
    return FastaIndex(entries=entries, path=fasta_path)


def _copy_sidecar(source: Path, destination: Path | None) -> Path:
    if destination is None:
        return source
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != destination.resolve():
        shutil.copy2(source, destination)
    return destination


def _tool_version(binary: Path, backend: str) -> str | None:
    """Read the version from an external FASTA indexer without assuming a build."""
    patterns = (
        re.compile(
            rf"\b{re.escape(backend)}(?:\s+version)?\s+v?([0-9]+(?:\.[0-9]+){{1,3}}(?:[+-][0-9A-Za-z.-]+)?)",
            re.IGNORECASE,
        ),
        re.compile(r"\bv?([0-9]+(?:\.[0-9]+){1,3}(?:[+-][0-9A-Za-z.-]+)?)\b"),
    )
    for args in (("--version",), ("version",)):
        try:
            completed = subprocess.run(
                [str(binary), *args], capture_output=True, text=True, timeout=10, check=False
            )
        except (OSError, subprocess.SubprocessError):
            continue
        text = f"{completed.stdout}\n{completed.stderr}"
        for pattern in patterns:
            match = pattern.search(text)
            if match:
                return match.group(1)
    return None


def _run_external(
    backend: str,
    binary: Path,
    file_path: Path,
    sidecar_path: Path | None,
    progress_callback: Callable[[float, str], None] | None,
) -> tuple[FastaIndex, dict[str, Any]]:
    before = {candidate: candidate.stat().st_mtime_ns if candidate.exists() else None for candidate in _sidecar_candidates(file_path)}
    if progress_callback:
        progress_callback(5.0, f"Building FASTA index with {backend}...")

    if backend in {"samtools", "htslib"}:
        command = [str(binary), "faidx", str(file_path)]
    else:
        command = [str(binary), "faidx", "--update-faidx", str(file_path), "-o", os.devnull]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=3600, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise FastaIndexBackendError(f"{backend} could not start: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()[-800:]
        raise FastaIndexBackendError(f"{backend} faidx failed: {detail}")

    candidates = _sidecar_candidates(file_path)
    changed = [candidate for candidate in candidates if candidate.exists() and (before[candidate] is None or candidate.stat().st_mtime_ns != before[candidate])]
    sidecar = next((candidate for candidate in changed if candidate.name.endswith(".fai")), None)
    if sidecar is None:
        sidecar = next((candidate for candidate in candidates if candidate.exists()), None)
    if sidecar is None:
        raise FastaIndexBackendError(f"{backend} completed without producing a .fai sidecar")

    index = _parse_fai(sidecar, file_path)
    stored_sidecar = _copy_sidecar(sidecar, sidecar_path)
    metadata = {
        "requested_backend": backend,
        "backend": backend,
        "format": "fai",
        "index_path": str(stored_sidecar),
        "source": _source_state(file_path),
        "tool": backend,
        "tool_version": _tool_version(binary, backend),
    }
    if progress_callback:
        progress_callback(100.0, f"Index complete with {backend}: {index.sequence_count} sequences, {index.total_length:,} bp")
    index.metadata = metadata
    return index, metadata


def index_fasta_with_backend(
    file_path: Path,
    *,
    backend: str | None = None,
    samtools_bin: str | Path | None = None,
    seqkit_bin: str | Path | None = None,
    sidecar_path: Path | None = None,
    progress_callback: Callable[[float, str], None] | None = None,
) -> tuple[FastaIndex, dict[str, Any]]:
    """Build an index with samtools/SeqKit when selected, else Python fallback.

    Auto mode is fail-soft: an unavailable or incompatible external indexer
    falls back to the bounded Python implementation and records why. Explicit
    selections fail instead of silently using a different tool.
    """
    path = Path(file_path)
    requested = (backend or os.getenv("PRIMER_FASTA_INDEXER", "auto")).strip().lower()
    if requested == "htslib":
        requested = "samtools"
    if requested in {"seqtools", "seqtols"}:
        requested = "seqkit"
    if requested not in {"auto", "python", "samtools", "seqkit"}:
        raise FastaIndexBackendError(f"Unsupported FASTA indexer: {requested}")

    if requested == "auto" and is_bgzf(path):
        # A BGZF FASTA is random-accessed through its block index in
        # ``fasta_stream``, whose offsets are uncompressed-stream coordinates.
        # Auto mode deliberately keeps the deterministic in-process indexer for
        # it instead of an external tool: samtools/seqkit would need a sibling
        # ``.gzi`` for their own reads, and auto mode must stay fail-soft on a
        # host without htslib.  An explicit backend selection below is still
        # honored.
        if progress_callback:
            progress_callback(5.0, "Building FASTA index from BGZF blocks...")
        index = python_index_fasta(path, progress_callback=progress_callback)
        metadata = {
            "requested_backend": requested,
            "backend": "python",
            "format": "json",
            "source": _source_state(path),
            "tool": "python",
            "tool_version": platform.python_version(),
            "fallback_reason": "BGZF input uses the in-process block-index reader",
            "compression": "bgzf",
        }
        index.metadata = metadata
        return index, metadata

    candidates: list[tuple[str, Path | None]] = []
    if requested in {"auto", "samtools"}:
        configured = samtools_bin or os.getenv("PRIMER_SAMTOOLS_BIN")
        candidates.append(("samtools", _binary(configured, "samtools", "samtools")))
    if requested in {"auto", "seqkit"}:
        configured = seqkit_bin or os.getenv("PRIMER_SEQKIT_BIN")
        candidates.append(("seqkit", _binary(configured, "seqkit", "seqkit")))

    failures: list[str] = []
    for name, binary in candidates:
        if binary is None:
            failures.append(f"{name}: executable not found")
            continue
        try:
            return _run_external(name, binary, path, sidecar_path, progress_callback)
        except FastaIndexBackendError as exc:
            failures.append(str(exc))
            if requested != "auto":
                raise
            logger.warning("Falling back from %s FASTA indexing: %s", name, exc)

    if progress_callback:
        progress_callback(5.0, "Building FASTA index with bounded Python fallback...")
    index = python_index_fasta(path, progress_callback=progress_callback)
    metadata = {
        "requested_backend": requested,
        "backend": "python",
        "format": "json",
        "source": _source_state(path),
        "tool": "python",
        "tool_version": platform.python_version(),
        "fallback_reason": "; ".join(failures) if failures else None,
    }
    index.metadata = metadata
    return index, metadata
