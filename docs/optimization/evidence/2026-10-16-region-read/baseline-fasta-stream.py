"""Streaming FASTA parser and indexer - memory efficient for large files."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

from ..errors import ValidationError
from ..settings import get_settings
from . import bgzf
from .bgzf import BgzfReader

logger = logging.getLogger(__name__)

FASTA_HEADER_RE = re.compile(rb"^>\s*(\S+)(?:\s+(.*))?$")

# Content-fingerprint cache.  A SHA-256 of the stored payload is computed once
# per file identity and reused while the identity holds.  The key includes
# ctime_ns and the inode as well as size/mtime_ns: any in-place write advances
# ctime (userspace cannot forge it) and any replacement changes the inode, so a
# tamper that restores mtime -- exactly what `cp -p`/`rsync -t`/bit rot produce
# -- still forces a fresh digest instead of reusing the pre-tamper one.
_DIGEST_CACHE_MAX = 8
_DIGEST_CACHE: OrderedDict[tuple[str, int, int, int, int], str] = OrderedDict()
_DIGEST_CACHE_LOCK = threading.Lock()
_HASH_CHUNK = 1024 * 1024


def _stat_identity(path: Path) -> tuple[str, int, int, int, int]:
    stat = path.stat()
    return (str(path.resolve()), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(_HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def payload_sha256(path: Path) -> str:
    """Return the SHA-256 fingerprint of the bytes an index was built from.

    This is the SHA-256 of the *stored payload*; for a BGZF genome that is the
    compressed file (the same digest the content-addressed upload store records
    as ``file_hash``/genome id), for a plain or expanded FASTA the file itself.
    A BGZF payload is verified first (:func:`bgzf.verified_payload_sha256`), so
    a block table with a lying ``ISIZE`` trailer raises instead of returning a
    digest for bytes that cannot be random-accessed safely.

    The result is cached per ``(path, size, mtime_ns, ctime_ns, inode)``; the
    first call after a process start (or after any change to the file) reads the
    payload once, and later calls are O(1).
    """
    resolved = Path(path)
    key = _stat_identity(resolved)
    with _DIGEST_CACHE_LOCK:
        cached = _DIGEST_CACHE.get(key)
        if cached is not None:
            _DIGEST_CACHE.move_to_end(key)
            return cached
    digest = bgzf.verified_payload_sha256(resolved) if bgzf.is_bgzf(resolved) else _hash_file(resolved)
    with _DIGEST_CACHE_LOCK:
        _DIGEST_CACHE[key] = digest
        _DIGEST_CACHE.move_to_end(key)
        while len(_DIGEST_CACHE) > _DIGEST_CACHE_MAX:
            _DIGEST_CACHE.popitem(last=False)
    return digest


@dataclass
class FastaIndexEntry:
    """Entry in FASTA index (.fai format)."""
    seqid: str
    description: str
    length: int
    offset: int  # byte offset of sequence start (after header line)
    line_width: int = 0  # bases per line (excluding newline)
    line_bytes: int = 0  # bytes per line (including newline)


@dataclass
class FastaIndex:
    """FASTA index with random access."""
    entries: dict[str, FastaIndexEntry] = field(default_factory=dict)
    path: Path | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def sequence_count(self) -> int:
        return len(self.entries)

    @property
    def total_length(self) -> int:
        return sum(e.length for e in self.entries.values())

    def seqids(self) -> list[str]:
        return list(self.entries.keys())

    def get_entry(self, seqid: str) -> FastaIndexEntry | None:
        return self.entries.get(seqid)


def _detect_newline(f: BinaryIO) -> bytes:
    """Detect line ending style."""
    pos = f.tell()
    line = f.readline()
    f.seek(pos)
    if b"\r\n" in line:
        return b"\r\n"
    return b"\n"


@contextmanager
def _open_fasta_binary(file_path: Path) -> Iterator[tuple[BinaryIO, int]]:
    """Yield ``(handle, uncompressed_size)`` for a plain or BGZF FASTA.

    A BGZF payload is read in place through its block index, so indexing and
    random access never materialise an expanded copy on disk; a plain FASTA
    keeps the original file handle.  ``uncompressed_size`` is the logical
    sequence-text length in both cases (the file size for a plain FASTA) and is
    only used for progress reporting.
    """
    path = Path(file_path)
    handle = open(path, "rb")
    try:
        head = handle.read(18)
        handle.seek(0)
        is_bgzf = bgzf.is_bgzf_bytes(head)
    except BaseException:
        handle.close()
        raise
    if not is_bgzf:
        try:
            yield handle, path.stat().st_size
        finally:
            handle.close()
        return
    handle.close()
    settings = get_settings()
    reader = BgzfReader(
        path,
        max_expanded_size=settings.max_expanded_size,
        max_compression_ratio=settings.max_compression_ratio,
    )
    try:
        yield reader, reader.uncompressed_size
    finally:
        reader.close()


def index_fasta(file_path: Path, *, progress_callback: Callable[[float, str], None] | None = None) -> FastaIndex:
    """Build a FASTA index by streaming through the file.

    Memory-efficient: reads file in chunks, tracks byte offsets and line widths.
    Does not load full sequences into memory.
    """
    index = FastaIndex(entries={}, path=file_path)

    with _open_fasta_binary(file_path) as (f, file_size):
        _detect_newline(f)

        current_entry: FastaIndexEntry | None = None
        current_seq_len = 0
        first_line = True
        bytes_read = 0
        chunk_size = 1024 * 1024  # 1 MB
        next_progress_at = chunk_size
        if progress_callback and file_size > 0:
            progress_callback(0.0, "Indexing FASTA...")

        while True:
            line = f.readline()
            if not line:
                break
            bytes_read = f.tell()
            is_header = line.startswith(b">")

            if is_header:
                # Save previous entry
                if current_entry is not None:
                    current_entry.length = current_seq_len
                    if current_entry.seqid in index.entries:
                        raise ValidationError(f"Duplicate FASTA sequence identifier: {current_entry.seqid}")
                    index.entries[current_entry.seqid] = current_entry

                # Parse header
                m = FASTA_HEADER_RE.match(line.rstrip(b"\r\n"))
                if m:
                    seqid = m.group(1).decode("utf-8", errors="replace")
                    desc = m.group(2).decode("utf-8", errors="replace") if m.group(2) else ""
                else:
                    seqid = f"seq_{len(index.entries) + 1}"
                    desc = ""

                seq_offset = f.tell()
                current_entry = FastaIndexEntry(
                    seqid=seqid,
                    description=desc,
                    length=0,
                    offset=seq_offset,
                )
                current_seq_len = 0
                first_line = True
            elif current_entry is not None:
                line_content = line.rstrip(b"\r\n")
                line_bases = len(line_content.replace(b" ", b"").replace(b"\t", b""))
                line_bytes_total = len(line)

                # line_width counts bases, line_bytes counts bytes.  Both are
                # taken from the first non-empty sequence line and never reset:
                # a short final (or otherwise ragged) line must not push the
                # whole contig onto the slow byte-scanning fallback.
                if first_line and line_bases > 0:
                    current_entry.line_width = line_bases
                    current_entry.line_bytes = line_bytes_total
                    first_line = False

                current_seq_len += line_bases

            if progress_callback and file_size > 0 and (bytes_read >= next_progress_at or bytes_read >= file_size):
                pct = min(99.0, (bytes_read / file_size) * 100)
                progress_callback(pct, f"Indexed {len(index.entries)} sequences, {current_seq_len} bp")
                next_progress_at = bytes_read + chunk_size

        # Save last entry
        if current_entry is not None:
            current_entry.length = current_seq_len
            if current_entry.seqid in index.entries:
                raise ValidationError(f"Duplicate FASTA sequence identifier: {current_entry.seqid}")
            index.entries[current_entry.seqid] = current_entry

    if progress_callback:
        progress_callback(100.0, f"Index complete: {index.sequence_count} sequences, {index.total_length:,} bp")

    return index


def save_index(index: FastaIndex, index_path: Path):
    """Save index to JSON file."""
    data = {
        "format_version": 2,
        "metadata": index.metadata,
        "entries": [
            {
                "seqid": e.seqid,
                "description": e.description,
                "length": e.length,
                "offset": e.offset,
                "line_width": e.line_width,
                "line_bytes": e.line_bytes,
            }
            for e in index.entries.values()
        ]
    }
    with open(index_path, "w") as f:
        json.dump(data, f, indent=2)


def load_index(index_path: Path, fasta_path: Path) -> FastaIndex:
    """Load index from JSON file."""
    with open(index_path) as f:
        data = json.load(f)
    index = FastaIndex(entries={}, path=fasta_path, metadata=data.get("metadata") or {})
    for entry_data in data.get("entries", []):
        entry = FastaIndexEntry(**entry_data)
        index.entries[entry.seqid] = entry
    return index


def index_source_matches(index: FastaIndex, fasta_path: Path) -> bool:
    """Return whether recorded source metadata still describes the FASTA file.

    Reuse requires the cheap stat identity (``size`` + ``mtime_ns``) *and*, when
    the index records one, a matching SHA-256 content fingerprint.  The stat
    identity alone cannot see an in-place edit that restores mtime (``cp -p``,
    ``rsync -t``, bit rot), and for BGZF such an edit can silently shift every
    later block's random access; the fingerprint can.

    A payload that cannot be fingerprinted at all -- most importantly a BGZF
    file whose block table no longer verifies -- is reported as "does not
    match", so callers refuse the stale index instead of trusting it.

    Legacy JSON indexes without metadata, or metadata predating the
    fingerprint, keep the historical size+mtime behaviour; every index written
    by this version carries ``source.sha256``.
    """
    source = index.metadata.get("source") if index.metadata else None
    if not isinstance(source, dict) or "size" not in source or "mtime_ns" not in source:
        return True
    try:
        stat = fasta_path.stat()
        if int(source["size"]) != stat.st_size or int(source["mtime_ns"]) != stat.st_mtime_ns:
            return False
        recorded = source.get("sha256")
        if not recorded:
            return True
        return payload_sha256(fasta_path) == str(recorded)
    except bgzf.BgzfFormatError:
        # The stored payload itself no longer verifies (e.g. a lying ISIZE
        # trailer): never present it as a trustworthy index source.
        return False
    except (OSError, KeyError, TypeError, ValueError):
        return False


def read_sequence(file_path: Path, entry: FastaIndexEntry,
                  start: int | None = None, end: int | None = None, *, soft_masked: bool = False) -> str:
    """Read a sequence (or region) from a FASTA file using the index.

    Args:
        file_path: Path to FASTA file
        entry: FastaIndexEntry for the sequence
        start: 0-based start position (inclusive), default 0
        end: 0-based end position (exclusive), default end of sequence

    Returns:
        Sequence string (uppercase, no whitespace)
    """
    if start is None:
        start = 0
    if end is None:
        end = entry.length
    # Clamp public random-access reads to the indexed sequence.  This avoids
    # negative seeks and makes callers safe when a requested window reaches a
    # contig boundary.
    start = max(0, min(int(start), entry.length))
    end = max(start, min(int(end), entry.length))
    if start >= end:
        return ""

    if entry.line_width == 0 or entry.line_bytes == 0:
        # Line-wrapping info not available; read and clean
        return _read_sequence_unwrapped(file_path, entry, start, end, soft_masked=soft_masked)

    return _read_sequence_wrapped(file_path, entry, start, end, soft_masked=soft_masked)


def _read_sequence_wrapped(file_path: Path, entry: FastaIndexEntry, start: int, end: int, *, soft_masked: bool = False) -> str:
    """Read a region accounting for line wrapping and intra-line whitespace.

    ``entry.line_width`` is the number of bases per line while ``entry.line_bytes``
    is the number of bytes per line (including any embedded spaces/tabs and the
    newline).  Base arithmetic therefore uses ``line_width`` to find the target
    line, but the seek uses ``line_bytes``; the returned byte range is then
    whitespace-stripped and sliced by base count so embedded whitespace cannot
    shift or truncate the result.
    """
    line_bases = entry.line_width
    line_bytes = entry.line_bytes

    start_line = start // line_bases
    start_pos_in_line = start % line_bases
    wanted = end - start

    # Byte offset of the first wanted line.  Every full line spans line_bytes,
    # and start_line <= end_line so this prefix is complete.
    start_byte = entry.offset + start_line * line_bytes

    # Accumulate whole lines until we hold ``start_pos_in_line + wanted`` bases.
    # Reading by line (rather than by a computed end byte) tolerates a short
    # final line and blank sequence lines.
    needed = start_pos_in_line + wanted
    parts: list[bytes] = []
    collected = 0
    with _open_fasta_binary(file_path) as (f, _size):
        f.seek(start_byte)
        while collected < needed:
            line = f.readline()
            if not line or line.startswith(b">"):
                break
            content = line.rstrip(b"\r\n").replace(b" ", b"").replace(b"\t", b"")
            parts.append(content)
            collected += len(content)

    seq = b"".join(parts)
    decoded = seq[start_pos_in_line:needed].decode("ascii", errors="replace")
    return decoded if soft_masked else decoded.upper()


def _read_sequence_unwrapped(file_path: Path, entry: FastaIndexEntry, start: int, end: int, *, soft_masked: bool = False) -> str:
    """Read region without line wrapping info - scans through."""
    with _open_fasta_binary(file_path) as (f, _size):
        f.seek(entry.offset)
        seq_parts = []
        pos = 0
        while True:
            line = f.readline()
            if not line or line.startswith(b">"):
                break
            line_content = line.rstrip(b"\r\n").replace(b" ", b"").replace(b"\t", b"")
            line_len = len(line_content)
            if pos + line_len > start:
                slice_start = max(0, start - pos)
                slice_end = min(line_len, end - pos)
                if slice_start < slice_end:
                    seq_parts.append(line_content[slice_start:slice_end])
            pos += line_len
            if pos >= end:
                break

    raw = b"".join(seq_parts)
    decoded = raw.decode("ascii", errors="replace")
    return decoded if soft_masked else decoded.upper()


def stream_sequences(file_path: Path, chunk_size: int = 64 * 1024) -> Iterator[tuple[str, str, Iterator[bytes]]]:
    """Stream FASTA records as ``(seqid, description, chunk_iterator)``.

    The returned chunk iterator must be consumed before requesting the next
    record because all iterators share one bounded file handle. Sequence bytes
    are whitespace-free and upper-cased by consumers when needed.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    pending_header: bytes | None = None
    with _open_fasta_binary(file_path) as (handle, _size):
        while True:
            header = pending_header or handle.readline()
            pending_header = None
            if not header:
                return
            if not header.startswith(b">"):
                if not header.strip():
                    continue
                raise ValueError("Invalid FASTA: expected a header line")
            fields = header[1:].rstrip(b"\r\n").split(None, 1)
            if not fields or not fields[0]:
                raise ValueError("Invalid FASTA: empty sequence identifier")
            seqid = fields[0].decode("utf-8", errors="replace")
            description = fields[1].decode("utf-8", errors="replace") if len(fields) > 1 else ""

            def chunks() -> Iterator[bytes]:
                nonlocal pending_header
                buffer = bytearray()
                at_line_start = True
                while True:
                    # 限制真实读取，避免未换行染色体先整行进入内存。
                    line = handle.readline(chunk_size)
                    if not line:
                        break
                    if at_line_start and line.startswith(b">"):
                        # 头部可能跨读取块；保留完整 ID/描述和旧有语义。
                        if not line.endswith(b"\n"):
                            line += handle.readline()
                        pending_header = line
                        break
                    at_line_start = line.endswith(b"\n")
                    buffer.extend(b"".join(line.split()))
                    while len(buffer) >= chunk_size:
                        yield bytes(buffer[:chunk_size])
                        del buffer[:chunk_size]
                if buffer:
                    yield bytes(buffer)

            yield seqid, description, chunks()
