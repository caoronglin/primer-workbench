"""Streaming FASTA parser and indexer - memory efficient for large files."""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

from ..errors import ValidationError

logger = logging.getLogger(__name__)

FASTA_HEADER_RE = re.compile(rb"^>(\S+)(?:\s+(.*))?$")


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


def index_fasta(file_path: Path, *, progress_callback: Callable[[float, str], None] | None = None) -> FastaIndex:
    """Build a FASTA index by streaming through the file.

    Memory-efficient: reads file in chunks, tracks byte offsets and line widths.
    Does not load full sequences into memory.
    """
    index = FastaIndex(entries={}, path=file_path)
    file_size = file_path.stat().st_size

    with open(file_path, "rb") as f:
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

                if first_line:
                    current_entry.line_width = line_bases
                    current_entry.line_bytes = line_bytes_total
                    first_line = False
                elif line_bases != current_entry.line_width:
                    current_entry.line_width = 0
                    current_entry.line_bytes = 0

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

    Legacy JSON indexes without metadata remain readable for compatibility; new
    indexes are rejected by service callers when size or mtime changes.
    """
    source = index.metadata.get("source") if index.metadata else None
    if not isinstance(source, dict) or "size" not in source or "mtime_ns" not in source:
        return True
    try:
        stat = fasta_path.stat()
        return int(source["size"]) == stat.st_size and int(source["mtime_ns"]) == stat.st_mtime_ns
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
    """Read a region accounting for line wrapping."""
    # Compute byte positions
    start_line = start // entry.line_width
    start_pos_in_line = start % entry.line_width
    end_line = (end - 1) // entry.line_width if end > 0 else 0
    end_pos_in_line = (end - 1) % entry.line_width + 1

    start_byte = entry.offset + start_line * entry.line_bytes + start_pos_in_line
    end_byte = entry.offset + end_line * entry.line_bytes + end_pos_in_line

    with open(file_path, "rb") as f:
        f.seek(start_byte)
        raw = f.read(end_byte - start_byte)

    # Remove newline characters and spaces
    seq = raw.replace(b"\r", b"").replace(b"\n", b"").replace(b" ", b"").replace(b"\t", b"")
    decoded = seq.decode("ascii", errors="replace")
    return decoded if soft_masked else decoded.upper()


def _read_sequence_unwrapped(file_path: Path, entry: FastaIndexEntry, start: int, end: int, *, soft_masked: bool = False) -> str:
    """Read region without line wrapping info - scans through."""
    with open(file_path, "rb") as f:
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
    with open(file_path, "rb") as handle:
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
                while True:
                    line = handle.readline()
                    if not line:
                        break
                    if line.startswith(b">"):
                        pending_header = line
                        break
                    buffer.extend(b"".join(line.split()))
                    while len(buffer) >= chunk_size:
                        yield bytes(buffer[:chunk_size])
                        del buffer[:chunk_size]
                if buffer:
                    yield bytes(buffer)

            yield seqid, description, chunks()
