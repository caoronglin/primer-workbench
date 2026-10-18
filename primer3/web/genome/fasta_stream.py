"""Streaming FASTA parser and indexer - memory efficient for large files."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO
from uuid import uuid4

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


# Byte budget for one index-build read.  Indexing must never materialise a
# whole physical line: a plain FASTA can put a whole chromosome on one line and
# a BGZF record is allowed to have no line breaks at all.  A physical line can
# therefore span many reads, which is why the counting helpers below carry the
# unclassified trailing CR/LF run across chunk boundaries.
_INDEX_CHUNK = 1024 * 1024

# `str.rstrip(b"\r\n")` strips the trailing run of CR/LF bytes of a *physical*
# line.  When the line arrives in several pieces, a trailing run at a chunk
# boundary is not yet known to be trailing: the next byte decides whether it is
# interior (counts as bases) or still trailing (stripped).  The anchored pattern
# classifies a cross-chunk run without copying the whole segment.
_LEADING_CRLF_RE = re.compile(rb"\A[\r\n]*")


def _count_line_segment(segment: bytes, pending_crlf: int) -> tuple[int, int]:
    """Count bases in one piece of a physical sequence line.

    Returns ``(bases, pending_crlf)``.  Spaces and tabs never count; every other
    byte, including an interior CR, does.  The trailing CR/LF run of the piece
    is not classified yet (a later byte may make it interior), so it is carried
    forward as ``pending_crlf``; the caller drops it at the physical line end,
    exactly like ``line.rstrip(b"\\r\\n")``.
    """
    bases = 0
    if pending_crlf:
        leading = _LEADING_CRLF_RE.match(segment).end()
        if leading == len(segment):
            # Still inside a CR/LF run; nothing is classified yet.
            return 0, pending_crlf + leading
        # A later byte proves the run is interior.
        bases += pending_crlf + leading
        segment = segment[leading:]
    stripped = segment.rstrip(b"\r\n")
    bases += len(stripped) - stripped.count(b" ") - stripped.count(b"\t")
    return bases, len(segment) - len(stripped)


def _count_clean_sequence_block(
    chunk: bytes, start: int, end: int, entry: FastaIndexEntry
) -> int | None:
    """Count bases in a newline-aligned block with ranged memchr-style ``bytes.count``.

    Real genomes are wrapped at a fixed column width, so the per-physical-line
    Python loop is one iteration per 60–80 bases (millions of iterations for a
    chromosome).  A block of complete lines between two headers needs no per-line
    pass: with LF lines every newline is one stripped byte and spaces/tabs never
    count, so ``len - newlines - spaces - tabs`` is exact even for ragged or
    space-padded lines; with CRLF lines the same formula also subtracts one CR
    per line, which is only provable when every CR belongs to a CRLF pair.
    Returns ``None`` for a block this rule cannot account for (mixed terminators,
    interior CR...), and the caller keeps the exact per-line path for it.  The
    index geometry (line_width/line_bytes) still comes from the first non-empty
    line exactly as before; this helper only sums record length.
    """
    terminator = entry.line_bytes - entry.line_width
    if terminator not in (1, 2):
        return None
    newlines = chunk.count(b"\n", start, end)
    if not newlines:
        return None
    spaces = chunk.count(b" ", start, end)
    tabs = chunk.count(b"\t", start, end)
    if terminator == 1:
        if chunk.count(b"\r", start, end):
            return None
        return (end - start) - newlines - spaces - tabs
    carriage_returns = chunk.count(b"\r", start, end)
    if carriage_returns != newlines or chunk.count(b"\r\n", start, end) != newlines:
        return None
    return (end - start) - newlines - spaces - tabs - carriage_returns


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
    """Build a FASTA index by streaming through the file in bounded chunks.

    Memory-efficient: the file is read in ``_INDEX_CHUNK``-sized pieces, so a
    physical line may span many reads.  A plain FASTA with a whole chromosome on
    one line and an unwrapped BGZF record are therefore indexed without ever
    loading the sequence line into memory, and without hitting ``readline``'s
    1 MiB line cap.  Only the current header line is accumulated, because its
    full description is stored in the index entry; byte offsets, ``line_width``
    and ``line_bytes`` keep the historical .fai geometry.
    """
    index = FastaIndex(entries={}, path=file_path)

    current_entry: FastaIndexEntry | None = None
    current_seq_len = 0
    first_line = True
    # Per-physical-line accumulators.  They are reset at every line end, so
    # memory does not grow with the line length.
    line_bases = 0
    line_bytes_total = 0
    pending_crlf = 0
    line_open = False

    def finish_entry() -> None:
        nonlocal current_entry
        if current_entry is None:
            return
        current_entry.length = current_seq_len
        if current_entry.seqid in index.entries:
            raise ValidationError(f"Duplicate FASTA sequence identifier: {current_entry.seqid}")
        index.entries[current_entry.seqid] = current_entry
        current_entry = None

    def apply_header(raw: bytes, seq_offset: int) -> None:
        nonlocal current_entry, current_seq_len, first_line
        finish_entry()

        m = FASTA_HEADER_RE.match(raw.rstrip(b"\r\n"))
        if m:
            seqid = m.group(1).decode("utf-8", errors="replace")
            desc = m.group(2).decode("utf-8", errors="replace") if m.group(2) else ""
        else:
            seqid = f"seq_{len(index.entries) + 1}"
            desc = ""

        current_entry = FastaIndexEntry(
            seqid=seqid,
            description=desc,
            length=0,
            offset=seq_offset,
        )
        current_seq_len = 0
        first_line = True

    def finish_sequence_line() -> None:
        nonlocal current_seq_len, first_line
        nonlocal line_bases, line_bytes_total, pending_crlf, line_open
        if current_entry is not None:
            # line_width counts bases, line_bytes counts bytes.  Both are taken
            # from the first non-empty sequence line and never reset: a short
            # final (or otherwise ragged) line must not push the whole contig
            # onto the slow byte-scanning fallback.
            if first_line and line_bases > 0:
                current_entry.line_width = line_bases
                current_entry.line_bytes = line_bytes_total
                first_line = False
            current_seq_len += line_bases
        line_bases = 0
        line_bytes_total = 0
        pending_crlf = 0
        line_open = False

    with _open_fasta_binary(file_path) as (f, file_size):
        chunk_size = _INDEX_CHUNK
        bytes_read = 0
        next_progress_at = chunk_size
        at_line_start = True
        header_line: bytearray | None = None

        if progress_callback and file_size > 0:
            progress_callback(0.0, "Indexing FASTA...")

        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            chunk_start = bytes_read
            bytes_read += len(chunk)
            position = 0
            # A chunk that contains a header boundary or a non-uniform line
            # falls back to the exact per-line loop for the rest of that chunk;
            # retrying the bulk probe after every physical line would rescan the
            # chunk and make multi-record files quadratic.
            bulk_disabled = False
            while position < len(chunk):
                # Bulk path for a run of complete clean wrapped lines: the
                # geometry is known and the block starts at a line boundary.
                # This is the hot path for real 60–80 column genomes; a header
                # inside the chunk bounds the block, and anything irregular
                # falls through to the exact per-line loop below.
                if (
                    not bulk_disabled
                    and header_line is None
                    and current_entry is not None
                    and at_line_start
                    and pending_crlf == 0
                    and not first_line
                    and chunk[position:position + 1] != b">"
                ):
                    next_header = chunk.find(b"\n>", position)
                    if next_header >= 0:
                        block_end = next_header + 1
                    else:
                        tail_newline = chunk.rfind(b"\n")
                        block_end = tail_newline + 1 if tail_newline >= position else -1
                    if block_end > position:
                        block_bases = _count_clean_sequence_block(
                            chunk, position, block_end, current_entry
                        )
                        if block_bases is not None:
                            current_seq_len += block_bases
                            position = block_end
                            continue
                    bulk_disabled = True

                newline = chunk.find(b"\n", position)
                if newline < 0:
                    segment = chunk[position:]
                    segment_end = len(chunk)
                    line_ends = False
                else:
                    segment = chunk[position:newline + 1]
                    segment_end = newline + 1
                    line_ends = True

                if header_line is not None:
                    # A header can span several reads; its full description is
                    # part of the entry, so this is the one line kept whole.
                    header_line.extend(segment)
                    if line_ends:
                        apply_header(bytes(header_line), chunk_start + segment_end)
                        header_line = None
                elif at_line_start and segment[0] == 0x3E:  # b">"
                    header_line = bytearray(segment)
                    if line_ends:
                        apply_header(bytes(header_line), chunk_start + segment_end)
                        header_line = None
                elif current_entry is not None:
                    # Sequence line piece: count it without keeping it.
                    line_open = True
                    line_bytes_total += len(segment)
                    bases, pending_crlf = _count_line_segment(segment, pending_crlf)
                    line_bases += bases
                    if line_ends:
                        finish_sequence_line()
                # else: sequence text before the first header stays ignored

                at_line_start = line_ends
                position = segment_end

            if progress_callback and file_size > 0 and (bytes_read >= next_progress_at or bytes_read >= file_size):
                pct = min(99.0, (bytes_read / file_size) * 100)
                progress_callback(pct, f"Indexed {len(index.entries)} sequences, {current_seq_len} bp")
                next_progress_at = bytes_read + chunk_size

        # A header line may end at EOF without a newline; its seq_offset is EOF.
        if header_line is not None:
            apply_header(bytes(header_line), bytes_read)
            header_line = None
        # The last sequence line may end at EOF without a newline.
        if line_open:
            finish_sequence_line()
        finish_entry()

    if progress_callback:
        progress_callback(100.0, f"Index complete: {index.sequence_count} sequences, {index.total_length:,} bp")

    return index


def save_index(index: FastaIndex, index_path: Path):
    """Save index to JSON file atomically.

    The document is serialized into a temporary file in the *same* directory
    (so the final :func:`os.replace` is atomic on one filesystem) and published
    with ``os.replace``.  Readers therefore always see either the previous
    valid index or the complete new one: a crash mid-write, or two concurrent
    builds of the same content-addressed genome, cannot leave a truncated
    ``fasta_index.json`` behind for ``load_index`` to choke on.
    """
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
    temporary_path = index_path.with_name(f"{index_path.name}.tmp-{os.getpid()}-{uuid4().hex}")
    try:
        with open(temporary_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary_path, index_path)
    except BaseException:
        # Never leave a half-written sidecar: the still-live index stays the
        # only artefact, and the caller sees the original exception.
        try:
            temporary_path.unlink()
        except FileNotFoundError:
            pass
        raise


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

    direct = _read_sequence_direct(file_path, entry, start, end)
    if direct is not None:
        decoded = direct.decode("ascii", errors="replace")
        return decoded if soft_masked else decoded.upper()

    return _read_sequence_wrapped(file_path, entry, start, end, soft_masked=soft_masked)


def _read_sequence_direct(file_path: Path, entry: FastaIndexEntry, start: int, end: int) -> bytes | None:
    """Read a byte-addressable window of an unwrapped, whitespace-free record.

    A record that occupies one physical line has ``line_width == length`` and a
    raw line length of ``length + newline`` (0/1/2 for no terminator/LF/CRLF);
    any embedded space or tab would make ``line_bytes`` larger, so that geometry
    proves base index == byte offset.  Reading ``end - start`` bytes at
    ``offset + start`` is then O(result) instead of the historical O(position)
    scan from the start of the line (which cost ~20-43 ms for a 19 bp read near
    the end of a 256 MiB single-line contig).

    The returned window is checked for any whitespace/terminator byte before it
    is trusted; a mismatch falls back to the conservative scanning path, so an
    index that was built by an older/buggy tool can never yield silently wrong
    bases.  Returns ``None`` when the fast path does not apply.
    """
    if entry.line_width != entry.length:
        return None
    terminator_bytes = entry.line_bytes - entry.length
    if not 0 <= terminator_bytes <= 2:
        # Embedded whitespace widens the physical line beyond the terminator.
        return None
    wanted = end - start
    with _open_fasta_binary(file_path) as (handle, _size):
        handle.seek(entry.offset + start)
        parts: list[bytes] = []
        remaining = wanted
        while remaining > 0:
            chunk = handle.read(min(65536, remaining))
            if not chunk:
                break
            parts.append(chunk)
            remaining -= len(chunk)
    raw = b"".join(parts)
    if len(raw) != wanted:
        return None
    if any(marker in raw for marker in (b" ", b"\t", b"\r", b"\n")):
        return None
    return raw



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

    # 从目标行开始，仅保留所需区间；单行染色体也不整行载入。
    with _open_fasta_binary(file_path) as (f, _size):
        f.seek(start_byte)
        raw = _read_sequence_span(f, start_pos_in_line, start_pos_in_line + wanted)
    decoded = raw.decode("ascii", errors="replace")
    return decoded if soft_masked else decoded.upper()


def _read_sequence_span(handle: BinaryIO, start: int, end: int) -> bytes:
    """从行首流式提取 0-based 半开区间，内存随结果长度而非行长增长。"""
    parts: list[bytes] = []
    pos = 0
    at_line_start = True
    while pos < end:
        line = handle.readline(min(64 * 1024, end - pos))
        if not line or (at_line_start and line.startswith(b">")):
            break
        at_line_start = line.endswith(b"\n")
        content = line.rstrip(b"\r\n").replace(b" ", b"").replace(b"\t", b"")
        next_pos = pos + len(content)
        if next_pos > start:
            parts.append(content[max(0, start - pos):end - pos])
        pos = next_pos
    return b"".join(parts)


def _read_sequence_unwrapped(file_path: Path, entry: FastaIndexEntry, start: int, end: int, *, soft_masked: bool = False) -> str:
    """Read region without line wrapping info - scans through with bounded reads."""
    with _open_fasta_binary(file_path) as (f, _size):
        f.seek(entry.offset)
        raw = _read_sequence_span(f, start, end)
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
