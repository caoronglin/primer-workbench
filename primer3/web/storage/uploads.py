"""File storage for uploads and generated indexes."""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
import os
import re
import shutil
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO

from ..errors import AppError, FileTooLargeError, ValidationError
from ..settings import get_settings

# Reject any filename containing path separators or traversal components
_INVALID_FILENAME_CHARS = re.compile(r'[/\\<>:"|?*\x00-\x1f]')

# SHA-256 hex digest (genome/file IDs)
_HEX_RE = re.compile(r'^[a-f0-9]{4,64}$')
# UUID v4 (upload IDs, job IDs)
_UUID_RE = re.compile(r'^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$')


def _validate_hex_id(id_val: str, name: str = "id") -> str:
    """Validate that an ID is a safe hex string (sha256 hex digest), preventing path traversal.
    Returns the id unchanged if valid; raises NotFoundError (404) for invalid format,
    because in a path parameter an invalid-format ID cannot resolve to an existing resource.
    """
    from ..errors import NotFoundError
    if not isinstance(id_val, str) or not _HEX_RE.match(id_val):
        raise NotFoundError(name, id_val)
    return id_val


def _validate_uuid(id_val: str, name: str = "id") -> str:
    """Validate that an ID is a UUID-format string, preventing path traversal.
    Returns the id lowercased if valid; raises NotFoundError (404) otherwise.
    """
    from ..errors import NotFoundError
    if not isinstance(id_val, str) or not _UUID_RE.match(id_val.lower()):
        raise NotFoundError(name, id_val)
    return id_val.lower()


def _sanitize_filename(filename: str) -> str:
    """Sanitize a filename to prevent path traversal.

    Strips path components, removes invalid characters, and enforces a safe name.
    """
    if not filename:
        return "upload.bin"
    # Take only the basename (strips any directory components)
    base = os.path.basename(filename)
    # Replace invalid characters
    base = _INVALID_FILENAME_CHARS.sub("_", base)
    # Reject traversal names
    if base in ("", ".", "..") or base.startswith("."):
        base = "upload" + (Path(base).suffix if base not in (".", "..") else ".bin")
    # Limit length
    if len(base) > 200:
        stem = Path(base).stem[:180]
        suffix = Path(base).suffix
        base = stem + suffix
    return base


_FORMAT_SUFFIXES = {
    ".fa": "fasta",
    ".fasta": "fasta",
    ".fna": "fasta",
    ".fas": "fasta",
    ".bed": "bed",
    ".gff": "gff",
    ".gff3": "gff3",
    ".gtf": "gtf",
}
_FORMAT_MIME_TYPES = {
    "application/gzip": "gzip",
    "application/x-gzip": "gzip",
    "application/gz": "gzip",
    "text/fasta": "fasta",
    "text/x-fasta": "fasta",
    "application/fasta": "fasta",
    "application/x-fasta": "fasta",
    "text/bed": "bed",
    "application/bed": "bed",
    "application/x-bed": "bed",
    "text/gff": "gff",
    "text/x-gff3": "gff3",
    "application/gff": "gff",
    "application/gff3": "gff3",
    "application/x-gff3": "gff3",
    "text/gtf": "gtf",
    "text/x-gtf": "gtf",
    "application/gtf": "gtf",
    "application/x-gtf": "gtf",
}
_FASTA_BASES = frozenset(b"ACGTUNRYSWKMBDHV-.")
_VALID_STRANDS = {"+", "-", ".", "?"}
_MAX_ANNOTATION_LINE_BYTES = 1024 * 1024
_GZIP_MIME_TYPES = {"application/gzip", "application/x-gzip", "application/gz"}


def _is_gzip_upload(filename: str | None, content_type: str | None = None) -> bool:
    name = (filename or "").lower()
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    return name.endswith(".gz") or mime in _GZIP_MIME_TYPES


def _without_gzip_suffix(filename: str | None) -> str:
    name = filename or "upload.bin"
    return name[:-3] if name.lower().endswith(".gz") else name


def _normalise_format_hint(format_hint: str | None) -> str | None:
    if not format_hint:
        return None
    value = format_hint.lower().strip().lstrip(".")
    if value == "auto":
        return None
    if value not in {"fasta", "bed", "gff", "gff3", "gtf"}:
        raise ValidationError(
            f"Unsupported biological upload format '{format_hint}'. "
            "Expected FASTA, BED, GFF, or GTF."
        )
    return value


def _claimed_format(
    filename: str | None,
    content_type: str | None = None,
    format_hint: str | None = None,
) -> str | None:
    """Resolve a format claim without treating client MIME as proof of content."""
    hinted = _normalise_format_hint(format_hint)
    lower_name = _without_gzip_suffix(filename).lower()
    suffix_format = None
    for suffix, value in _FORMAT_SUFFIXES.items():
        if lower_name.endswith(suffix):
            suffix_format = value
            break
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    mime_format = _FORMAT_MIME_TYPES.get(mime)
    if mime_format == "gzip":
        mime_format = None
    claimed = hinted or suffix_format or mime_format

    def conflicts(left: str, right: str) -> bool:
        if {left, right}.issubset({"gff", "gff3"}):
            return False
        return left != right

    if hinted and suffix_format and conflicts(hinted, suffix_format):
        raise ValidationError(
            f"Upload format claim '{hinted}' conflicts with filename '{filename}'."
        )
    # Filename/explicit format claims take precedence. Client MIME is only a
    # fallback claim for generic filenames and is never treated as proof.
    if hinted == "gff3" or suffix_format == "gff3":
        claimed = "gff3"
    elif hinted is None and suffix_format is None and mime_format == "gff3":
        claimed = "gff3"
    return claimed


def _iter_bounded_lines(
    stream: BinaryIO,
    *,
    max_line_bytes: int = _MAX_ANNOTATION_LINE_BYTES,
) -> Iterator[tuple[int, bytes]]:
    """Yield bounded annotation lines without reading an entire large file."""
    line_number = 0
    while True:
        raw = stream.readline(max_line_bytes + 1)
        if not raw:
            break
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        line_number += 1
        if len(raw) > max_line_bytes and not raw.endswith(b"\n"):
            raise ValidationError(
                f"Biological upload line exceeds {max_line_bytes} bytes "
                f"near line {line_number}."
            )
        raw = raw.rstrip(b"\r\n")
        yield line_number, raw


def _decode_upload_line(raw: bytes, line_number: int, format_name: str) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError(
            f"Invalid {format_name.upper()} upload at line {line_number}: "
            "line is not valid UTF-8."
        ) from exc


def _validate_fasta_stream(stream: BinaryIO) -> dict[str, Any]:
    """Validate FASTA structure in bounded chunks without retaining sequences."""
    header_seen = False
    sequence_seen = False
    current_record_has_sequence = False
    records = 0
    state = "start"
    line_has_content = False
    line_number = 1

    def finish_line() -> None:
        nonlocal state, line_has_content, header_seen, sequence_seen, current_record_has_sequence, records
        if state == "header":
            if not line_has_content:
                raise ValidationError(
                    f"Invalid FASTA upload at line {line_number}: empty header."
                )
            header_seen = True
            current_record_has_sequence = False
            records += 1
        elif state == "sequence" and line_has_content:
            sequence_seen = True
            current_record_has_sequence = True
        state = "start"
        line_has_content = False

    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        if isinstance(chunk, str):
            chunk = chunk.encode("utf-8")
        for value in chunk:
            if state == "start":
                if value == 10:  # LF
                    line_number += 1
                    continue
                if value in (9, 13, 32):  # tolerate blank-line whitespace
                    continue
                if value == 62:  # >
                    if header_seen and not current_record_has_sequence:
                        raise ValidationError(
                            f"Invalid FASTA upload at line {line_number}: "
                            "the preceding record has no sequence data."
                        )
                    state = "header"
                    line_has_content = False
                    continue
                if value == 59:  # legacy FASTA comment
                    state = "comment"
                    continue
                if not header_seen:
                    raise ValidationError(
                        f"Invalid FASTA upload at line {line_number}: "
                        "sequence data appears before the first header."
                    )
                state = "sequence"
                upper = value - 32 if 97 <= value <= 122 else value
                if upper not in _FASTA_BASES:
                    bad = chr(value) if 32 <= value < 127 else f"byte 0x{value:02x}"
                    raise ValidationError(
                        f"Invalid FASTA upload at line {line_number}: "
                        f"invalid nucleotide character {bad!r}."
                    )
                line_has_content = True
            elif state == "comment":
                if value == 10:
                    state = "start"
                    line_number += 1
            elif state == "header":
                if value == 10:
                    finish_line()
                    line_number += 1
                elif value not in (9, 13, 32):
                    line_has_content = True
            else:  # sequence
                if value == 10:
                    finish_line()
                    line_number += 1
                elif value in (9, 13, 32):
                    continue
                else:
                    upper = value - 32 if 97 <= value <= 122 else value
                    if upper not in _FASTA_BASES:
                        bad = chr(value) if 32 <= value < 127 else f"byte 0x{value:02x}"
                        raise ValidationError(
                            f"Invalid FASTA upload at line {line_number}: "
                            f"invalid nucleotide character {bad!r}."
                        )
                    line_has_content = True

    if state in {"header", "sequence"}:
        finish_line()
    if not header_seen:
        raise ValidationError("Invalid FASTA upload: no FASTA header was found.")
    if not sequence_seen:
        raise ValidationError("Invalid FASTA upload: headers contain no sequence data.")
    if not current_record_has_sequence:
        raise ValidationError("Invalid FASTA upload: the final record has no sequence data.")
    return {"format": "fasta", "records": records}


def _validate_bed_stream(stream: BinaryIO) -> dict[str, Any]:
    records = 0
    for line_number, raw in _iter_bounded_lines(stream):
        text = _decode_upload_line(raw, line_number, "BED")
        stripped = text.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.lower().startswith(("track ", "browser ")):
            continue
        fields = text.split("\t") if "\t" in text else stripped.split()
        if len(fields) < 3:
            raise ValidationError(
                f"Invalid BED upload at line {line_number}: expected at least 3 columns."
            )
        if not fields[0].strip():
            raise ValidationError(
                f"Invalid BED upload at line {line_number}: chromosome is required."
            )
        if len(fields) > 12:
            raise ValidationError(
                f"Invalid BED upload at line {line_number}: at most 12 columns are supported."
            )
        try:
            start = int(fields[1])
            end = int(fields[2])
        except ValueError as exc:
            raise ValidationError(
                f"Invalid BED upload at line {line_number}: start/end must be integers."
            ) from exc
        if start < 0 or end <= start:
            raise ValidationError(
                f"Invalid BED upload at line {line_number}: expected 0 <= start < end."
            )
        if len(fields) >= 5 and fields[4] not in {"."}:
            try:
                score = int(fields[4])
            except ValueError as exc:
                raise ValidationError(
                    f"Invalid BED upload at line {line_number}: score must be an integer."
                ) from exc
            if score < 0 or score > 1000:
                raise ValidationError(
                    f"Invalid BED upload at line {line_number}: score must be 0..1000."
                )
        if len(fields) >= 6 and fields[5] not in _VALID_STRANDS:
            raise ValidationError(
                f"Invalid BED upload at line {line_number}: strand must be +, -, ., or ?."
            )
        thick_start = start
        if len(fields) >= 7:
            try:
                thick_start = int(fields[6])
            except ValueError as exc:
                raise ValidationError(
                    f"Invalid BED upload at line {line_number}: thickStart must be an integer."
                ) from exc
            if thick_start < start or thick_start > end:
                raise ValidationError(
                    f"Invalid BED upload at line {line_number}: thickStart must be within the interval."
                )
        if len(fields) >= 8:
            try:
                thick_end = int(fields[7])
            except ValueError as exc:
                raise ValidationError(
                    f"Invalid BED upload at line {line_number}: thickEnd must be an integer."
                ) from exc
            if thick_end < thick_start or thick_end > end:
                raise ValidationError(
                    f"Invalid BED upload at line {line_number}: thickEnd must be within thickStart..end."
                )
        if len(fields) >= 9:
            rgb = fields[8]
            if rgb != "0":
                try:
                    channels = [int(value) for value in rgb.split(",")]
                except ValueError as exc:
                    raise ValidationError(
                        f"Invalid BED upload at line {line_number}: itemRgb must be 0 or R,G,B."
                    ) from exc
                if len(channels) != 3 or any(channel < 0 or channel > 255 for channel in channels):
                    raise ValidationError(
                        f"Invalid BED upload at line {line_number}: itemRgb channels must be 0..255."
                    )
        if len(fields) >= 10:
            try:
                block_count = int(fields[9])
            except ValueError as exc:
                raise ValidationError(
                    f"Invalid BED upload at line {line_number}: blockCount must be an integer."
                ) from exc
            if block_count <= 0:
                raise ValidationError(
                    f"Invalid BED upload at line {line_number}: blockCount must be positive."
                )
            block_sizes: list[int] = []
            block_starts: list[int] = []
            if len(fields) >= 11:
                try:
                    block_sizes = [int(v) for v in fields[10].rstrip(",").split(",") if v]
                except ValueError as exc:
                    raise ValidationError(
                        f"Invalid BED upload at line {line_number}: blockSizes must be integers."
                    ) from exc
                if len(block_sizes) != block_count or any(size <= 0 for size in block_sizes):
                    raise ValidationError(
                        f"Invalid BED upload at line {line_number}: blockSizes do not match blockCount."
                    )
            if len(fields) == 12:
                try:
                    block_starts = [int(v) for v in fields[11].rstrip(",").split(",") if v]
                except ValueError as exc:
                    raise ValidationError(
                        f"Invalid BED upload at line {line_number}: blockStarts must be integers."
                    ) from exc
                if len(block_starts) != block_count or any(start_offset < 0 for start_offset in block_starts):
                    raise ValidationError(
                        f"Invalid BED upload at line {line_number}: blockStarts do not match blockCount."
                    )
                if any(start_offset + size > end - start for size, start_offset in zip(block_sizes, block_starts)):
                    raise ValidationError(
                        f"Invalid BED upload at line {line_number}: BED12 blocks exceed interval."
                    )
        records += 1
    if records == 0:
        raise ValidationError("Invalid BED upload: no feature rows were found.")
    return {"format": "bed", "records": records}


_GFF_ATTRIBUTE_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]*$")
_GTF_ATTRIBUTE_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_.-]*\s+"(?:[^"\\]|\\.)*"$')


def _valid_gff3_attributes(attributes: str) -> bool:
    if attributes == ".":
        return True
    found = False
    for token in attributes.split(";"):
        token = token.strip()
        if not token:
            continue
        key, separator, value = token.partition("=")
        if not separator or not _GFF_ATTRIBUTE_KEY_RE.fullmatch(key) or not value:
            return False
        found = True
    return found


def _valid_gff2_attributes(attributes: str) -> bool:
    if attributes == ".":
        return True
    found = False
    for token in attributes.split(";"):
        token = token.strip()
        if not token:
            continue
        parts = token.split(None, 1)
        if len(parts) != 2 or not _GFF_ATTRIBUTE_KEY_RE.fullmatch(parts[0]) or not parts[1].strip():
            return False
        value = parts[1].strip()
        if value.startswith('"') and not value.endswith('"'):
            return False
        found = True
    return found


def _valid_gtf_attributes(attributes: str) -> bool:
    if attributes == ".":
        return True
    tokens = [token.strip() for token in attributes.split(";") if token.strip()]
    return bool(tokens) and all(_GTF_ATTRIBUTE_RE.fullmatch(token) for token in tokens)


def _validate_gff_like_stream(stream: BinaryIO, format_name: str) -> dict[str, Any]:
    is_gff = format_name in {"gff", "gff3"}
    strict_gff3 = format_name == "gff3"
    display_format = "GFF" if is_gff else "GTF"
    records = 0
    saw_embedded_fasta = False
    for line_number, raw in _iter_bounded_lines(stream):
        text = _decode_upload_line(raw, line_number, display_format)
        stripped = text.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            lowered = stripped.lower()
            if is_gff and lowered.startswith("##gff-version"):
                parts = lowered.split(None, 1)
                version = parts[1].strip() if len(parts) == 2 else ""
                if version.startswith("3"):
                    strict_gff3 = True
                elif version.startswith("2"):
                    if format_name == "gff3":
                        raise ValidationError(
                            f"Invalid GFF upload at line {line_number}: GFF3 claim has GFF2 version directive."
                        )
                    strict_gff3 = False
                else:
                    raise ValidationError(
                        f"Invalid GFF upload at line {line_number}: unsupported gff-version directive."
                    )
            if is_gff and lowered == "##fasta":
                saw_embedded_fasta = True
                break
            continue
        fields = text.split("\t")
        if len(fields) != 9:
            raise ValidationError(
                f"Invalid {display_format} upload at line {line_number}: "
                "expected exactly 9 tab-separated columns."
            )
        seqid, source, feature_type, start_text, end_text, score, strand, phase, attributes = fields
        if not seqid or not source or not feature_type:
            raise ValidationError(
                f"Invalid {display_format} upload at line {line_number}: "
                "sequence ID, source, and feature type are required."
            )
        try:
            start = int(start_text)
            end = int(end_text)
        except ValueError as exc:
            raise ValidationError(
                f"Invalid {display_format} upload at line {line_number}: "
                "start/end must be positive integers."
            ) from exc
        if start < 1 or end < start:
            raise ValidationError(
                f"Invalid {display_format} upload at line {line_number}: "
                "expected 1 <= start <= end."
            )
        if score != ".":
            try:
                if not math.isfinite(float(score)):
                    raise ValueError
            except ValueError as exc:
                raise ValidationError(
                    f"Invalid {display_format} upload at line {line_number}: "
                    "score must be a number or '.'."
                ) from exc
        if strand not in _VALID_STRANDS:
            raise ValidationError(
                f"Invalid {display_format} upload at line {line_number}: "
                "strand must be +, -, ., or ?."
            )
        if phase not in {"0", "1", "2", "."}:
            raise ValidationError(
                f"Invalid {display_format} upload at line {line_number}: "
                "phase must be 0, 1, 2, or '.'."
            )
        if not attributes:
            raise ValidationError(
                f"Invalid {display_format} upload at line {line_number}: attributes are required."
            )
        if format_name == "gtf":
            valid_attributes = _valid_gtf_attributes(attributes)
        elif strict_gff3:
            valid_attributes = _valid_gff3_attributes(attributes)
        else:
            # Generic .gff accepts both legacy GFF2 and GFF3 attribute syntax.
            valid_attributes = _valid_gff3_attributes(attributes) or _valid_gff2_attributes(attributes)
        if not valid_attributes:
            syntax = "key=value" if strict_gff3 else "GFF2 tag value or GFF3 key=value"
            if format_name == "gtf":
                syntax = 'key "value"'
            raise ValidationError(
                f"Invalid {display_format} upload at line {line_number}: "
                f"attributes must use {syntax} syntax."
            )
        records += 1

    if saw_embedded_fasta:
        try:
            _validate_fasta_stream(stream)
        except ValidationError as exc:
            raise ValidationError(f"Invalid embedded FASTA in GFF upload: {exc}") from exc
    if records == 0:
        raise ValidationError(f"Invalid {display_format} upload: no feature rows were found.")
    return {"format": "gff" if is_gff else "gtf", "records": records}


def _validate_plain_claimed_stream(
    stream: BinaryIO,
    filename: str | None,
    content_type: str | None = None,
    format_hint: str | None = None,
) -> dict[str, Any]:
    format_name = _claimed_format(filename, content_type, format_hint)
    if format_name is None:
        return {"format": None, "records": 0}
    if format_name == "fasta":
        return _validate_fasta_stream(stream)
    if format_name == "bed":
        return _validate_bed_stream(stream)
    return _validate_gff_like_stream(stream, format_name)


def _validate_claimed_stream(
    stream: BinaryIO,
    filename: str | None,
    content_type: str | None = None,
    format_hint: str | None = None,
) -> dict[str, Any]:
    if not _is_gzip_upload(filename, content_type):
        return _validate_plain_claimed_stream(stream, filename, content_type, format_hint)
    try:
        with gzip.GzipFile(fileobj=stream, mode="rb") as payload:
            return _validate_plain_claimed_stream(
                payload, _without_gzip_suffix(filename), content_type, format_hint
            )
    except (gzip.BadGzipFile, EOFError, OSError) as exc:
        raise ValidationError("Invalid gzip biological upload: the compressed stream is unreadable.") from exc


def _validate_path(
    path: Path,
    filename: str | None,
    content_type: str | None = None,
    format_hint: str | None = None,
) -> dict[str, Any]:
    with open(path, "rb") as stream:
        return _validate_claimed_stream(stream, filename, content_type, format_hint)


def _sha256_file(file: BinaryIO, chunk_size: int = 1024 * 1024) -> str:
    """Compute SHA-256 hash of a file stream."""
    h = hashlib.sha256()
    while True:
        chunk = file.read(chunk_size)
        if not chunk:
            break
        h.update(chunk)
    file.seek(0)
    return h.hexdigest()


def _materialize_payload(
    raw_path: Path,
    filename: str,
    content_type: str | None,
    max_size: int,
) -> tuple[Path, str, bool, int]:
    """Return a seekable plain payload, expanding gzip files in bounded chunks.

    FASTA indexing needs byte-addressable random access, which general gzip streams
    cannot provide. Store the decompressed payload and content-address that
    canonical FASTA instead of trying to seek inside a compressed stream.
    """
    if not _is_gzip_upload(filename, content_type):
        return raw_path, _sanitize_filename(filename), False, raw_path.stat().st_size
    stored_filename = _sanitize_filename(_without_gzip_suffix(filename))
    payload_path = raw_path.with_name(raw_path.name + ".decompressed")
    expanded_size = 0
    try:
        with gzip.open(raw_path, "rb") as source, payload_path.open("wb") as target:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                expanded_size += len(chunk)
                if expanded_size > max_size:
                    raise FileTooLargeError(expanded_size, max_size)
                target.write(chunk)
    except FileTooLargeError:
        payload_path.unlink(missing_ok=True)
        raise
    except (gzip.BadGzipFile, EOFError, OSError) as exc:
        payload_path.unlink(missing_ok=True)
        raise ValidationError("Invalid gzip biological upload: the compressed stream is unreadable.") from exc
    return payload_path, stored_filename, True, expanded_size


class UploadStorage:
    """Manages uploaded files with content-addressed storage."""

    def __init__(self, uploads_dir: Path | None = None):
        settings = get_settings()
        self.uploads_dir = uploads_dir or settings.uploads_dir
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.tmp_dir = settings.tmp_dir
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.max_size = settings.max_upload_size
        self._upload_locks: dict[str, tuple[threading.RLock, int]] = {}
        self._upload_locks_guard = threading.Lock()

    def validate_stream(
        self,
        stream: BinaryIO,
        filename: str,
        content_type: str | None = None,
        format_hint: str | None = None,
    ) -> dict[str, Any]:
        """Validate a claimed biological upload while preserving stream position."""
        try:
            original_position = stream.tell()
            stream.seek(0)
        except (AttributeError, OSError) as exc:
            raise ValidationError("Biological upload validation requires a seekable stream.") from exc
        try:
            return _validate_claimed_stream(stream, filename, content_type, format_hint)
        finally:
            stream.seek(original_position)

    @contextmanager
    def _upload_lock(self, upload_id: str):
        """Acquire a per-upload lock and reclaim it only after all waiters leave."""
        with self._upload_locks_guard:
            entry = self._upload_locks.get(upload_id)
            if entry is None:
                lock, refs = threading.RLock(), 0
            else:
                lock, refs = entry
            self._upload_locks[upload_id] = (lock, refs + 1)
        lock.acquire()
        try:
            yield
        finally:
            lock.release()
            with self._upload_locks_guard:
                current = self._upload_locks.get(upload_id)
                if current is not None and current[0] is lock:
                    refs = current[1] - 1
                    if refs <= 0:
                        self._upload_locks.pop(upload_id, None)
                    else:
                        self._upload_locks[upload_id] = (lock, refs)

    def init_upload(
        self,
        filename: str,
        file_size: int,
        content_type: str | None = None,
        format_hint: str | None = None,
    ) -> dict[str, Any]:
        """Initialize a chunked upload, enforcing size and explicit format claims."""
        if not isinstance(file_size, int) or file_size < 0:
            raise ValidationError("file_size must be a non-negative integer")
        if file_size > self.max_size:
            raise FileTooLargeError(file_size, self.max_size)
        claimed_hint = _normalise_format_hint(format_hint)
        _claimed_format(filename, content_type, claimed_hint)
        upload_id = str(uuid.uuid4())
        upload_dir = self.tmp_dir / upload_id
        upload_dir.mkdir(parents=True, exist_ok=True)
        meta = {
            "upload_id": upload_id,
            "filename": _sanitize_filename(filename),
            "file_size": file_size,
            "content_type": content_type,
            "format_hint": claimed_hint,
            "chunks": [],
            "received_bytes": 0,
            "created_at": datetime.now(UTC).isoformat(),
            "status": "initiated",
        }
        self._write_meta(upload_id, meta)
        # Keep the internal validation hint out of the public init response, but
        # negotiate the raw-body cap so a configured server chunk size is honored.
        response = {key: value for key, value in meta.items() if key != "format_hint"}
        response["chunk_size"] = get_settings().chunk_size
        return response

    def write_chunk(
        self,
        upload_id: str,
        chunk_index: int,
        data: bytes,
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Write a single bounded chunk, serializing metadata read/modify/write."""
        upload_id = _validate_uuid(upload_id, "upload_id")
        with self._upload_lock(upload_id):
            return self._write_chunk_locked(upload_id, chunk_index, data, expected_sha256)

    def write_chunk_file(
        self,
        upload_id: str,
        chunk_index: int,
        staged_path: Path,
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Atomically publish a request-staged chunk without materializing it."""
        upload_id = _validate_uuid(upload_id, "upload_id")
        staged_path = Path(staged_path)
        try:
            with self._upload_lock(upload_id):
                return self._write_chunk_file_locked(upload_id, chunk_index, staged_path, expected_sha256)
        finally:
            staged_path.unlink(missing_ok=True)

    def _write_chunk_file_locked(
        self,
        upload_id: str,
        chunk_index: int,
        staged_path: Path,
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(chunk_index, int) or chunk_index < 0 or chunk_index > 100_000:
            raise ValidationError("chunk_index must be a non-negative integer (<=100000)")
        try:
            chunk_size = staged_path.stat().st_size
        except OSError as exc:
            raise ValidationError("Staged chunk is unavailable") from exc
        max_chunk_size = get_settings().chunk_size
        if chunk_size > max_chunk_size:
            raise FileTooLargeError(chunk_size, max_chunk_size)
        if expected_sha256:
            digest = hashlib.sha256()
            with staged_path.open("rb") as staged:
                for block in iter(lambda: staged.read(1024 * 1024), b""):
                    digest.update(block)
            if digest.hexdigest().lower() != expected_sha256.lower():
                raise AppError("Chunk hash mismatch", error_code="chunk_hash_mismatch")

        upload_dir = self.tmp_dir / upload_id
        if not upload_dir.exists():
            raise AppError(f"Upload {upload_id} not found", status_code=404, error_code="upload_not_found")
        meta = self._read_meta(upload_id)
        chunk_path = upload_dir / f"chunk_{chunk_index:06d}"
        previous_size = chunk_path.stat().st_size if chunk_index in meta["chunks"] and chunk_path.exists() else 0
        received_bytes = self._received_bytes(meta, upload_dir) - previous_size + chunk_size
        if received_bytes > meta["file_size"]:
            raise AppError("Chunk data exceeds declared upload size", error_code="upload_size_exceeded")
        staged_path.replace(chunk_path)
        if chunk_index not in meta["chunks"]:
            meta["chunks"].append(chunk_index)
        meta["chunks"].sort()
        meta["received_bytes"] = received_bytes
        meta["status"] = "uploading"
        self._write_meta(upload_id, meta)
        return meta

    @staticmethod
    def _received_bytes(meta: dict[str, Any], upload_dir: Path) -> int:
        """Use persisted accounting, with one scan for older upload sessions."""
        received = meta.get("received_bytes")
        if isinstance(received, int) and not isinstance(received, bool) and received >= 0:
            return received
        return sum(
            chunk_path.stat().st_size
            for index in meta.get("chunks", [])
            if (chunk_path := upload_dir / f"chunk_{index:06d}").exists()
        )

    def _write_chunk_locked(
        self,
        upload_id: str,
        chunk_index: int,
        data: bytes,
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(chunk_index, int) or chunk_index < 0 or chunk_index > 100_000:
            raise ValidationError("chunk_index must be a non-negative integer (<=100000)")
        if not isinstance(data, (bytes, bytearray)):
            raise ValidationError("chunk body must be binary")
        if len(data) > get_settings().chunk_size:
            raise FileTooLargeError(len(data), get_settings().chunk_size)
        if expected_sha256:
            digest = hashlib.sha256(data).hexdigest()
            if digest.lower() != expected_sha256.lower():
                raise AppError("Chunk hash mismatch", error_code="chunk_hash_mismatch")
        upload_dir = self.tmp_dir / upload_id
        if not upload_dir.exists():
            raise AppError(f"Upload {upload_id} not found", status_code=404, error_code="upload_not_found")
        meta = self._read_meta(upload_id)
        chunk_path = upload_dir / f"chunk_{chunk_index:06d}"
        previous_size = chunk_path.stat().st_size if chunk_index in meta["chunks"] and chunk_path.exists() else 0
        received_bytes = self._received_bytes(meta, upload_dir) - previous_size + len(data)
        if received_bytes > meta["file_size"]:
            raise AppError("Chunk data exceeds declared upload size", error_code="upload_size_exceeded")
        with open(chunk_path, "wb") as f:
            f.write(data)
        if chunk_index not in meta["chunks"]:
            meta["chunks"].append(chunk_index)
        meta["chunks"].sort()
        meta["received_bytes"] = received_bytes
        meta["status"] = "uploading"
        self._write_meta(upload_id, meta)
        return meta

    def cancel_upload(self, upload_id: str) -> bool:
        """Discard an unfinished upload without touching published genomes."""
        upload_id = _validate_uuid(upload_id, "upload_id")
        with self._upload_lock(upload_id):
            upload_dir = self.tmp_dir / upload_id
            if not upload_dir.exists():
                return False
            shutil.rmtree(upload_dir)
            return True

    def complete_upload(self, upload_id: str, expected_sha256: str | None = None) -> dict[str, Any]:
        """Finalize upload while excluding concurrent chunk writes."""
        upload_id = _validate_uuid(upload_id, "upload_id")
        with self._upload_lock(upload_id):
            return self._complete_upload_locked(upload_id, expected_sha256)

    def _complete_upload_locked(self, upload_id: str, expected_sha256: str | None = None) -> dict[str, Any]:
        upload_dir = self.tmp_dir / upload_id
        if not upload_dir.exists():
            raise AppError(f"Upload {upload_id} not found", status_code=404, error_code="upload_not_found")
        meta = self._read_meta(upload_id)

        # Require a contiguous chunk set; otherwise silently concatenating corrupts files.
        indices = sorted(meta.get("chunks", []))
        if indices != list(range(len(indices))):
            raise AppError("Missing upload chunks", error_code="upload_chunks_missing")

        # Concatenate chunks
        final_path = upload_dir / "final"
        with open(final_path, "wb") as out:
            for idx in sorted(meta["chunks"]):
                chunk_path = upload_dir / f"chunk_{idx:06d}"
                if chunk_path.exists():
                    with open(chunk_path, "rb") as chunk:
                        shutil.copyfileobj(chunk, out)

        # Verify size
        actual_size = final_path.stat().st_size
        if actual_size != meta["file_size"]:
            # The declared byte total cannot be repaired by retrying finalization.
            shutil.rmtree(upload_dir, ignore_errors=True)
            raise AppError(
                f"Upload size mismatch: expected {meta['file_size']}, got {actual_size}",
                error_code="upload_size_mismatch",
            )

        # Verify the hash supplied by a chunked client against the compressed bytes.
        if expected_sha256:
            with final_path.open("rb") as raw_file:
                raw_file_hash = _sha256_file(raw_file)
            if expected_sha256 != raw_file_hash:
                # The client-declared final digest cannot match this staged payload.
                shutil.rmtree(upload_dir, ignore_errors=True)
                raise AppError("Upload hash mismatch", error_code="upload_hash_mismatch")

        try:
            payload_path, safe_filename, compressed, payload_size = _materialize_payload(
                final_path, meta["filename"], meta.get("content_type"), self.max_size
            )
            validation = _validate_path(
                payload_path,
                safe_filename,
                None if compressed else meta.get("content_type"),
                meta.get("format_hint"),
            )
            with open(payload_path, "rb") as f:
                file_hash = _sha256_file(f)
        except (ValidationError, FileTooLargeError):
            shutil.rmtree(upload_dir, ignore_errors=True)
            raise

        # Store the uncompressed, seekable payload so FASTA indexing can use
        # byte offsets and random access. The hash identifies canonical content.
        store_dir = self.uploads_dir / file_hash[:2] / file_hash
        store_dir.mkdir(parents=True, exist_ok=True)
        stored_path = store_dir / safe_filename
        if stored_path.exists():
            stored_path.unlink()
        shutil.move(str(payload_path), str(stored_path))
        final_path.unlink(missing_ok=True)
        shutil.rmtree(upload_dir, ignore_errors=True)

        result = {
            "upload_id": upload_id,
            "file_hash": file_hash,
            "stored_path": str(stored_path),
            "file_size": payload_size,
            "filename": safe_filename,
            "content_type": meta.get("content_type"),
            "detected_format": validation.get("format"),
        }
        if compressed:
            result.update({
                "compressed": True,
                "compressed_file_size": actual_size,
                "original_filename": meta["filename"],
            })

        # Write genome/index metadata
        meta_path = store_dir / "meta.json"
        with open(meta_path, "w") as f:
            json.dump(result, f, indent=2)

        return result

    def save_stream(
        self,
        filename: str,
        stream: BinaryIO,
        content_type: str | None = None,
        format_hint: str | None = None,
    ) -> dict[str, Any]:
        """Persist a multipart stream, expanding gzip into a seekable payload."""
        safe_filename = _sanitize_filename(filename)
        temp = self.tmp_dir / ("direct-" + uuid.uuid4().hex)
        total = 0
        raw_digest = hashlib.sha256()
        payload_path: Path | None = None
        try:
            with temp.open("wb") as out:
                while True:
                    chunk = stream.read(get_settings().chunk_size)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > self.max_size:
                        raise FileTooLargeError(total, self.max_size)
                    raw_digest.update(chunk)
                    out.write(chunk)
            payload_path, stored_filename, compressed, payload_size = _materialize_payload(
                temp, safe_filename, content_type, self.max_size
            )
            validation = _validate_path(
                payload_path,
                stored_filename,
                None if compressed else content_type,
                format_hint,
            )
            with payload_path.open("rb") as payload:
                file_hash = _sha256_file(payload)
            store_dir = self.uploads_dir / file_hash[:2] / file_hash
            store_dir.mkdir(parents=True, exist_ok=True)
            stored_path = store_dir / stored_filename
            if stored_path.exists():
                stored_path.unlink()
            os.replace(payload_path, stored_path)
            result = {
                "file_hash": file_hash, "stored_path": str(stored_path),
                "file_size": payload_size, "filename": stored_filename,
                "content_type": content_type, "detected_format": validation.get("format"),
            }
            if compressed:
                result.update({
                    "compressed": True,
                    "compressed_file_size": total,
                    "original_filename": safe_filename,
                    "raw_file_hash": raw_digest.hexdigest(),
                })

            # Keep the canonical payload resolvable after genome metadata and
            # optional GFF/GTF/BED/FAI sidecars share this directory. Chunked
            # uploads already create this manifest; direct streaming uploads
            # must establish the same source-of-truth boundary.
            meta_path = store_dir / "meta.json"
            with open(meta_path, "w") as f:
                json.dump(result, f, indent=2)
            return result
        finally:
            temp.unlink(missing_ok=True)
            if payload_path is not None:
                payload_path.unlink(missing_ok=True)

    def save_multipart(
        self,
        filename: str,
        data: bytes,
        content_type: str | None = None,
        format_hint: str | None = None,
    ) -> dict[str, Any]:
        """Save a small multipart file, expanding gzip when present."""
        if len(data) > self.max_size:
            raise FileTooLargeError(len(data), self.max_size)
        return self.save_stream(filename, io.BytesIO(data), content_type, format_hint)

    def get_path(self, file_hash: str) -> Path | None:
        """Get the biological payload, never an index or annotation sidecar."""
        file_hash = _validate_hex_id(file_hash, "file_hash")
        store_dir = self.uploads_dir / file_hash[:2] / file_hash
        if not store_dir.exists():
            return None

        # The upload manifest records the canonical payload filename. Prefer it
        # because genome directories also contain fasta_index.json, genome_meta,
        # annotations, and optional .fai files.
        manifest_path = store_dir / "meta.json"
        if manifest_path.exists():
            try:
                with open(manifest_path) as f:
                    stored_path = json.load(f).get("stored_path")
                if stored_path:
                    candidate = store_dir / Path(stored_path).name
                    if candidate.is_file():
                        return candidate
            except (OSError, ValueError, TypeError):
                pass

        sidecars = {
            "meta.json", "genome_meta.json", "fasta_index.json",
            "cds_features.json", "gff_features.json", "bed_features.json",
        }
        for f in store_dir.iterdir():
            if f.is_file() and f.name not in sidecars and not f.name.lower().endswith(".fai"):
                return f
        return None

    def get_genome_dir(self, genome_id: str) -> Path:
        """Get directory for genome data (indexes, annotations)."""
        genome_id = _validate_hex_id(genome_id, "genome_id")
        d = self.uploads_dir / genome_id[:2] / genome_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def delete_genome(self, genome_id: str) -> bool:
        """Delete one content-addressed genome directory and all sidecars."""
        genome_id = _validate_hex_id(genome_id, "genome_id")
        genome_dir = self.uploads_dir / genome_id[:2] / genome_id
        if not genome_dir.exists():
            return False
        if not genome_dir.is_dir():
            raise ValidationError("Genome storage path is not a directory")
        shutil.rmtree(genome_dir)
        parent = genome_dir.parent
        try:
            parent.rmdir()
        except OSError:
            pass
        return True

    def cleanup_old(self, ttl_hours: int = 72) -> int:
        """Remove uploads older than TTL. Returns number cleaned up."""
        import time
        cutoff = time.time() - ttl_hours * 3600
        cleaned = 0
        if self.tmp_dir.exists():
            for d in self.tmp_dir.iterdir():
                if d.is_dir() and d.stat().st_mtime < cutoff:
                    shutil.rmtree(d, ignore_errors=True)
                    cleaned += 1
        return cleaned

    def _write_meta(self, upload_id: str, meta: dict):
        upload_id = _validate_uuid(upload_id, "upload_id")
        meta_path = self.tmp_dir / upload_id / "meta.json"
        with open(meta_path, "w") as f:
            json.dump(meta, f)

    def _read_meta(self, upload_id: str) -> dict:
        upload_id = _validate_uuid(upload_id, "upload_id")
        meta_path = self.tmp_dir / upload_id / "meta.json"
        with open(meta_path) as f:
            return json.load(f)
