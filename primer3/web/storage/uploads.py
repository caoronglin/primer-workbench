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
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO, NamedTuple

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
# Compression suffixes accepted for biological uploads.  BGZF members are also
# valid gzip streams, so they share the gzip MIME type and validation path;
# only the block layout decides whether they are read in place.
_GZIP_SUFFIXES = (".gz", ".bgz", ".bgzf")


def _is_gzip_upload(filename: str | None, content_type: str | None = None) -> bool:
    name = (filename or "").lower()
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    return name.endswith(_GZIP_SUFFIXES) or mime in _GZIP_MIME_TYPES


def _without_gzip_suffix(filename: str | None) -> str:
    name = filename or "upload.bin"
    lowered = name.lower()
    for suffix in _GZIP_SUFFIXES:
        if lowered.endswith(suffix):
            return name[: -len(suffix)]
    return name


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


# Per-byte classification of the FASTA sequence grammar.  A whole read block can
# then be validated with a single C-level ``bytes.translate`` instead of a Python
# loop per byte: the old validator ran at ~10 MiB/s, which turned ``POST
# /uploads/{id}/complete`` for a 4 GiB genome into a 440 s request.
_FASTA_CODE_WS = 0
_FASTA_CODE_BASE = 1
_FASTA_CODE_LF = 2
_FASTA_CODE_BAD = 0xFF
# Deliberately smaller than the annotation line cap: sequence lines are short
# (the 4 GiB tobacco genome averages 61 bytes/line) and the block only has to be
# large enough to amortize the per-block bookkeeping.
_FASTA_READ_SIZE = 8 * 1024 * 1024
_FASTA_LINE_WS = b"\t\r "


def _build_fasta_codes() -> bytes:
    table = bytearray([_FASTA_CODE_BAD]) * 256
    for base in _FASTA_BASES:
        table[base] = _FASTA_CODE_BASE
        if 65 <= base <= 90:  # lowercase is case-folded by the legacy validator
            table[base + 32] = _FASTA_CODE_BASE
    for blank in (9, 13, 32):
        table[blank] = _FASTA_CODE_WS
    table[10] = _FASTA_CODE_LF
    return bytes(table)


_FASTA_SEQ_CODES = _build_fasta_codes()


def _validate_fasta_stream(stream: BinaryIO) -> dict[str, Any]:
    """Validate FASTA structure in bounded chunks without retaining sequences.

    Byte-for-byte equivalent to the original per-byte state machine (guarded by
    ``tests/test_p1_fasta_validator_equivalence.py``), but the hot path -- which
    is every sequence line of a real genome -- classifies a whole read block with
    ``bytes.translate`` and only falls back to Python-level line handling for
    headers, comments, and the error path.
    """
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

    def invalid_nucleotide(value: int) -> ValidationError:
        bad = chr(value) if 32 <= value < 127 else f"byte 0x{value:02x}"
        return ValidationError(
            f"Invalid FASTA upload at line {line_number}: "
            f"invalid nucleotide character {bad!r}."
        )

    while True:
        chunk = stream.read(_FASTA_READ_SIZE)
        if not chunk:
            break
        if isinstance(chunk, str):
            chunk = chunk.encode("utf-8")
        codes = chunk.translate(_FASTA_SEQ_CODES)
        size = len(chunk)
        pos = 0
        while pos < size:
            if state == "header":
                newline = chunk.find(b"\n", pos)
                end = size if newline < 0 else newline
                if chunk[pos:end].translate(None, _FASTA_LINE_WS):
                    line_has_content = True
                if newline < 0:
                    pos = size
                    break
                # Inlined ``finish_line()`` for the header state: a multi-record
                # file pays this once per record.
                if not line_has_content:
                    raise ValidationError(
                        f"Invalid FASTA upload at line {line_number}: empty header."
                    )
                header_seen = True
                current_record_has_sequence = False
                records += 1
                state = "start"
                line_has_content = False
                line_number += 1
                pos = newline + 1
                continue
            if state == "comment":
                # A legacy comment runs to the line end and is never validated.
                newline = chunk.find(b"\n", pos)
                if newline < 0:
                    pos = size
                    break
                state = "start"
                line_number += 1
                pos = newline + 1
                continue
            if not header_seen:
                # Before the first header only whitespace, comments, and the
                # header itself are legal; a base byte here must still be
                # rejected, so this (tiny) prefix is handled explicitly.
                newline = chunk.find(b"\n", pos)
                end = size if newline < 0 else newline
                raw_line = chunk[pos:end]
                stripped = raw_line.lstrip(_FASTA_LINE_WS)
                if stripped:
                    value = stripped[0]
                    pos += len(raw_line) - len(stripped)
                    if value == 62:  # >
                        state = "header"
                        line_has_content = False
                        pos += 1
                        continue
                    if value == 59:  # legacy FASTA comment
                        state = "comment"
                        pos += 1
                        continue
                    raise ValidationError(
                        f"Invalid FASTA upload at line {line_number}: "
                        "sequence data appears before the first header."
                    )
                if newline < 0:
                    pos = size
                    break
                line_number += 1
                pos = newline + 1
                continue

            # state is "start" or "sequence" with a header already seen: every
            # byte up to the next byte outside the sequence alphabet belongs to
            # sequence lines, so the whole run is classified in one C call.
            bad_at = codes.find(_FASTA_CODE_BAD, pos)
            if bad_at == pos:
                limit = pos
                newlines = 0
                has_base = False
            else:
                limit = size if bad_at < 0 else bad_at
                newlines = codes.count(_FASTA_CODE_LF, pos, limit)
                has_base = codes.find(_FASTA_CODE_BASE, pos, limit) >= 0
            line_number += newlines
            if has_base:
                sequence_seen = True
                current_record_has_sequence = True
            if newlines:
                last_lf = codes.rfind(_FASTA_CODE_LF, pos, limit)
                if codes.find(_FASTA_CODE_BASE, last_lf + 1, limit) >= 0:
                    state = "sequence"
                    line_has_content = True
                else:
                    state = "start"
                    line_has_content = False
            elif has_base:
                state = "sequence"
                line_has_content = True
            pos = limit
            if bad_at < 0:
                break
            value = chunk[pos]
            if state == "sequence":
                raise invalid_nucleotide(value)
            if value == 62:  # >
                if header_seen and not current_record_has_sequence:
                    raise ValidationError(
                        f"Invalid FASTA upload at line {line_number}: "
                        "the preceding record has no sequence data."
                    )
                state = "header"
                line_has_content = False
            elif value == 59:  # legacy FASTA comment
                state = "comment"
            elif not header_seen:
                raise ValidationError(
                    f"Invalid FASTA upload at line {line_number}: "
                    "sequence data appears before the first header."
                )
            else:
                raise invalid_nucleotide(value)
            pos += 1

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
        if is_bed_skippable_line(stripped):
            continue
        # Same splitter as parse_bed: Tab-separated BED is split on Tab (keeping
        # a spacey ``name`` intact) and whitespace-only BED on any whitespace
        # run.  Accepting a form here that the parser rejects is the exact R2-1
        # divergence this function must never reintroduce.
        fields = split_bed_columns(text)
        if len(fields) < 3:
            raise ValidationError(
                f"Invalid BED upload at line {line_number}: expected at least 3 "
                "whitespace- or tab-separated columns "
                "(chrom, chromStart, chromEnd)."
            )
        if not fields[0]:
            raise ValidationError(
                f"Invalid BED upload at line {line_number}: column 1 (chrom) is required."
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
                f"Invalid BED upload at line {line_number}: column 2 (chromStart) "
                "and column 3 (chromEnd) must be integers."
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


# ---------------------------------------------------------------------------
# Shared annotation grammar.
#
# This section is the single source of truth for how a BED/GFF3/GTF line is
# split into columns and attributes.  ``primer3.web.genome.gff_parser`` imports
# these helpers instead of re-implementing them, because the Wave 2 review found
# two user-visible defects caused by validation and parsing disagreeing
# (docs/optimization/wave2-full-repo-review-2026-09-26.md §3 #1 and #5):
#   * a whitespace-delimited BED passed ``_validate_bed_stream`` but parsed to
#     0 features, and the endpoint returned 200 while overwriting a good store;
#   * GFF/GTF attributes were split on every ``;`` even inside a quoted value,
#     so a real RefSeq GTF was rejected 422 and an accepted file lost attributes.
# Keeping the grammar here (rather than in ``gff_parser``) avoids a
# ``storage -> genome`` import edge; ``genome`` already depends on web-level
# modules (``..errors``) and importing this small, dependency-light module keeps
# storage free of domain-layer imports.
# ---------------------------------------------------------------------------
_GFF_ATTRIBUTE_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]*$")
_GTF_ATTRIBUTE_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")


def split_bed_columns(text: str) -> list[str]:
    """Split one BED data line using that line's own separator.

    The separator is decided per line, never per field.  A line that contains a
    Tab is split on Tab only, so a ``name`` field such as ``my feature`` stays a
    single column; only a line with no Tab at all falls back to any run of
    whitespace.  Both separators are legal input: GA4GH BED v1.0 allows spaces
    inside ``name`` "only if the field separator is tab throughout the file"
    (https://samtools.github.io/hts-specs/BEDv1.pdf) and UCSC accepts Tab or
    whitespace (https://genome.ucsc.edu/FAQ/FAQformat.html#format1).

    Splitting unconditionally on any whitespace breaks the GA4GH/UCSC case
    above (``chr1\\t0\\t100\\tmy feature\\t500\\t+`` became a 7-field row and a
    422), so the upload validator and ``parse_bed`` share this function and
    therefore cannot disagree about a line.
    """
    if "\t" in text:
        return text.split("\t")
    return text.strip().split()


def split_gff_columns(text: str) -> list[str]:
    """Split one GFF3/GTF line on Tab, exactly as the specs define it.

    GFF3 v1.26 and GTF2.2 make Tab the only column separator, and a literal Tab
    inside the attributes column must be written ``%09``.  A line that contains
    a tenth Tab (for example a GTF ``key<TAB>"value"`` pair) therefore has the
    wrong number of columns and is rejected by the validator and by the
    parsers; merging the extra Tab into column 9 would silently corrupt the
    attribute value.
    """
    return text.split("\t")


def is_bed_skippable_line(stripped: str) -> bool:
    """True for blank, comment, ``track``, and ``browser`` BED lines."""
    if not stripped or stripped.startswith("#"):
        return True
    lowered = stripped.lower()
    return lowered in {"track", "browser"} or lowered.startswith(("track ", "browser "))


def _iter_unquoted_segments(text: str, separator: str) -> Iterator[str]:
    """Yield ``text`` split on ``separator`` occurrences outside double quotes.

    Backslash escapes are preserved verbatim and do not end a quoted value, so
    ``note "a \\"b\\"; c"`` stays one attribute.
    """
    segment: list[str] = []
    in_quotes = False
    escaped = False
    for char in text:
        if escaped:
            segment.append(char)
            escaped = False
            continue
        if char == "\\" and in_quotes:
            segment.append(char)
            escaped = True
            continue
        if char == '"':
            in_quotes = not in_quotes
            segment.append(char)
            continue
        if char == separator and not in_quotes:
            yield "".join(segment)
            segment = []
            continue
        segment.append(char)
    yield "".join(segment)


def _unescape_gtf_value(value: str) -> str:
    """Decode the GTF ``\\"`` and ``\\\\`` escapes, leaving other bytes intact."""
    result: list[str] = []
    index = 0
    while index < len(value):
        char = value[index]
        if char == "\\" and index + 1 < len(value) and value[index + 1] in ('"', "\\"):
            result.append(value[index + 1])
            index += 2
            continue
        result.append(char)
        index += 1
    return "".join(result)


def _parse_gff3_attribute_token(token: str) -> tuple[str, str] | None:
    # No whitespace is allowed around ``=`` (GFF3 v1.26: attributes are
    # ``tag=value``); stripping the key here would silently accept ``ID = g1``.
    key, separator, value = token.partition("=")
    value = value.strip()
    if not separator or not value or not _GFF_ATTRIBUTE_KEY_RE.fullmatch(key):
        return None
    return key, value


def _parse_gff2_attribute_token(token: str) -> tuple[str, str] | None:
    parts = token.split(None, 1)
    if len(parts) != 2 or not _GFF_ATTRIBUTE_KEY_RE.fullmatch(parts[0]):
        return None
    value = parts[1].strip()
    if not value:
        return None
    if value.startswith('"'):
        if len(value) < 2 or not value.endswith('"'):
            return None
        value = value[1:-1]
    return parts[0], value


def _parse_gtf_attribute_token(token: str) -> tuple[str, str] | None:
    parts = re.split(r"\s+", token, maxsplit=1)
    if len(parts) != 2 or not _GTF_ATTRIBUTE_KEY_RE.fullmatch(parts[0]):
        return None
    raw_value = parts[1].strip()
    if not raw_value:
        return None
    if raw_value.startswith('"'):
        if len(raw_value) < 2 or not raw_value.endswith('"'):
            return None
        return parts[0], _unescape_gtf_value(raw_value[1:-1])
    return parts[0], raw_value


def parse_gff3_attributes(attributes: str) -> dict[str, str] | None:
    """Parse GFF3 ``key=value;key=value`` attributes, or return None if invalid.

    GFF3 values must not be quoted and ``;`` inside a value must be
    percent-encoded (``%3B``), so a bare ``;`` split is spec-correct here.  An
    empty result (``"."`` / no tokens) is invalid, matching the old validator.
    """
    if attributes == ".":
        return {}
    attrs: dict[str, str] = {}
    for token in attributes.split(";"):
        token = token.strip()
        if not token:
            continue
        parsed = _parse_gff3_attribute_token(token)
        if parsed is None:
            return None
        attrs[parsed[0]] = parsed[1]
    return attrs or None


def parse_gff2_attributes(attributes: str) -> dict[str, str] | None:
    """Parse legacy GFF2 ``tag value`` attributes, or return None if invalid."""
    if attributes == ".":
        return {}
    attrs: dict[str, str] = {}
    for token in attributes.split(";"):
        token = token.strip()
        if not token:
            continue
        parsed = _parse_gff2_attribute_token(token)
        if parsed is None:
            return None
        attrs[parsed[0]] = parsed[1]
    return attrs or None


def parse_gtf_attributes(attributes: str) -> dict[str, str] | None:
    """Parse GTF attributes, honouring quotes and backslash escapes.

    GTF is ``key "value"; key "value";`` and a value may legally contain ``;``
    inside its quotes (real NCBI RefSeq ``note "..; .."`` fields do).  Unquoted
    ``key value`` pairs are also accepted because UCSC's own GTF examples use
    them.  ``parse_gtf`` calls this same function, so validator and parser can
    no longer disagree.
    """
    if attributes == ".":
        return {}
    attrs: dict[str, str] = {}
    for token in _iter_unquoted_segments(attributes, ";"):
        token = token.strip()
        if not token:
            continue
        parsed = _parse_gtf_attribute_token(token)
        if parsed is None:
            return None
        attrs[parsed[0]] = parsed[1]
    return attrs or None


def first_invalid_attribute_token(attributes: str, *, mode: str) -> str | None:
    """Return the first token ``mode`` cannot parse, for a precise 4xx message.

    ``mode`` is ``"gtf"``, ``"gff3"``, or ``"gff2"``
    (or ``"gff"`` to mean "invalid under both GFF3 and GFF2").  Parsing itself
    always goes through the shared ``parse_*_attributes`` functions.
    """
    if attributes == ".":
        return None
    if mode == "gtf":
        tokens = _iter_unquoted_segments(attributes, ";")
        parser = _parse_gtf_attribute_token
    elif mode == "gff2":
        tokens = iter(attributes.split(";"))
        parser = _parse_gff2_attribute_token
    elif mode == "gff":
        for token in attributes.split(";"):
            token = token.strip()
            if token and _parse_gff3_attribute_token(token) is None and _parse_gff2_attribute_token(token) is None:
                return token
        return None
    else:
        tokens = iter(attributes.split(";"))
        parser = _parse_gff3_attribute_token
    for token in tokens:
        token = token.strip()
        if token and parser(token) is None:
            return token
    return None


def _valid_gff3_attributes(attributes: str) -> bool:
    return parse_gff3_attributes(attributes) is not None


def _valid_gff2_attributes(attributes: str) -> bool:
    return parse_gff2_attributes(attributes) is not None


def _valid_gtf_attributes(attributes: str) -> bool:
    return parse_gtf_attributes(attributes) is not None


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
        fields = split_gff_columns(text)
        if len(fields) != 9:
            raise ValidationError(
                f"Invalid {display_format} upload at line {line_number}, column 1-9: "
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
            if format_name == "gtf":
                syntax = 'key "value"'
                mode = "gtf"
            elif strict_gff3:
                syntax = "key=value"
                mode = "gff3"
            else:
                # Generic .gff accepts both legacy GFF2 and GFF3 attribute syntax.
                syntax = "GFF2 tag value or GFF3 key=value"
                mode = "gff"
            offending = first_invalid_attribute_token(attributes, mode=mode)
            offending_detail = f" Offending token: {offending!r}." if offending else ""
            raise ValidationError(
                f"Invalid {display_format} upload at line {line_number}, "
                f"column 9 (attributes): attributes must use {syntax} syntax."
                f"{offending_detail}"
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


class _BoundedExpandedStream:
    """Count decompressed bytes and abort past the configured expansion budget.

    Validators consume the gzip stream line by line, so accounting happens in
    ``read``/``readline``/``readinto`` rather than in a separate pass.  Both
    bomb limits (expanded total and expanded/compressed ratio) are enforced
    from :func:`get_settings`, read at call time so configuration changes and
    tests take effect without rebuilding the stream.
    """

    def __init__(
        self,
        stream: BinaryIO,
        *,
        max_expanded_size: int,
        compressed_size: int | None,
        max_compression_ratio: int,
    ):
        self._stream = stream
        self._max_expanded_size = max_expanded_size
        self._compressed_size = compressed_size
        self._max_compression_ratio = max_compression_ratio
        self._expanded = 0

    def _account(self, count: int) -> None:
        from ..genome.bgzf import enforce_expansion_budget

        self._expanded += count
        enforce_expansion_budget(
            self._expanded,
            self._compressed_size,
            max_expanded_size=self._max_expanded_size,
            max_compression_ratio=self._max_compression_ratio,
        )

    def read(self, size: int = -1) -> bytes:
        data = self._stream.read(size)
        self._account(len(data))
        return data

    def readline(self, size: int = -1) -> bytes:
        data = self._stream.readline(size)
        self._account(len(data))
        return data

    def readinto(self, buffer) -> int:
        count = self._stream.readinto(buffer)
        self._account(int(count or 0))
        return count

    def __getattr__(self, name):
        return getattr(self._stream, name)


#: One decompressed block.  It is simultaneously the accounting granularity of
#: the expansion budget (unchanged from the standalone expansion loop), the copy
#: size for the stored payload, the digest update size, and the fill size for
#: line-oriented validators, which always read many lines per block.
_EXPANSION_BLOCK = 1024 * 1024


class _ExpandedPayloadStream:
    """Forward-only view of an expanding gzip upload that also stores it.

    The wrapper is what makes validation fusion possible: every decompressed
    byte is budget-accounted, written to the payload file, and fed to the
    SHA-256 exactly once, while the validator consumes the *same* byte stream
    it would have read from the finished file.  The expanded payload therefore
    never has to be re-opened and re-read for validation.

    Accounting stays byte-for-byte identical to the standalone expansion loop:
    the budget is checked once per :data:`_EXPANSION_BLOCK` of *decompressed*
    bytes, before those bytes are written, so a rejection raises the same
    :class:`FileTooLargeError` / :class:`ValidationError` with the same
    numbers no matter how a validator chose to size its reads.

    Only forward reading is supported.  Every upload validator
    (``_validate_fasta_stream``, ``_validate_bed_stream``,
    ``_validate_gff_like_stream``, and therefore
    ``_validate_plain_claimed_stream``) consumes the stream exclusively with
    ``read``/``readline``; ``seek`` raises instead of silently re-expanding.
    A validator that stops early is handled by :meth:`finish`, which drains,
    writes, and hashes whatever is left so the stored payload is always whole.
    """

    def __init__(
        self,
        source: BinaryIO,
        target: BinaryIO,
        *,
        digest: Any,
        max_expanded_size: int | None,
        compressed_size: int | None,
        max_compression_ratio: int | None,
    ):
        from ..genome.bgzf import enforce_expansion_budget

        self._source = source
        self._target = target
        self._digest = digest
        self._enforce = enforce_expansion_budget
        self._max_expanded_size = max_expanded_size
        self._compressed_size = compressed_size
        self._max_compression_ratio = max_compression_ratio
        self._expanded = 0
        self._buffer = b""
        self._offset = 0
        self._exhausted = False
        self._closed = False

    # -- producer ---------------------------------------------------------
    def _decompress(self, size: int) -> bytes:
        """Decompress up to ``size`` bytes, accounting, storing, and hashing."""
        chunk = self._source.read(size)
        if not chunk:
            self._exhausted = True
            return b""
        total = len(chunk)
        # Account/write/hash in whole blocks so a large validator read (the
        # FASTA scanner asks for 8 MiB) cannot move the budget checkpoints.
        view = memoryview(chunk)
        try:
            for start in range(0, total, _EXPANSION_BLOCK):
                stop = min(start + _EXPANSION_BLOCK, total)
                self._expanded += stop - start
                self._enforce(
                    self._expanded,
                    self._compressed_size,
                    max_expanded_size=self._max_expanded_size,
                    max_compression_ratio=self._max_compression_ratio,
                )
                block = view[start:stop]
                self._target.write(block)
                self._digest.update(block)
        finally:
            view.release()
        return chunk

    def _refill(self, size: int) -> bool:
        """Decompress one more block into the read buffer; False at EOF."""
        chunk = self._decompress(size)
        if not chunk:
            return False
        if self._offset:
            self._buffer = self._buffer[self._offset:]
            self._offset = 0
        self._buffer += chunk
        return True

    # -- consumer ---------------------------------------------------------
    def read(self, size: int = -1) -> bytes:
        """Return up to ``size`` decompressed bytes (all of them when negative)."""
        if size is None or size < 0:
            while self._refill(_EXPANSION_BLOCK):
                pass
            data = self._buffer[self._offset:]
            self._buffer = b""
            self._offset = 0
            return data
        if size == 0:
            return b""
        available = len(self._buffer) - self._offset
        while available < size:
            missing = size - available
            # Over-read on purpose: those bytes are stored and hashed now, and
            # the next read is served from memory instead of the gzip source.
            if not self._refill(missing if missing > _EXPANSION_BLOCK else _EXPANSION_BLOCK):
                break
            available = len(self._buffer) - self._offset
        end = self._offset + size
        if end > len(self._buffer):
            end = len(self._buffer)
        if self._offset == 0 and end == len(self._buffer):
            # Whole buffer handed over: the bytes are immutable and already
            # stored, so an exact-fit read needs no copy at all.
            data = self._buffer
            self._buffer = b""
            self._offset = 0
            return data
        data = self._buffer[self._offset:end]
        self._offset = end
        return data

    def readline(self, size: int = -1) -> bytes:
        """Return one logical line, truncated to ``size`` exactly like a file."""
        limit = None if size is None or size < 0 else size
        while True:
            index = self._buffer.find(b"\n", self._offset)
            if index >= 0:
                end = index + 1 if limit is None else min(index + 1, self._offset + limit)
                break
            if limit is not None and len(self._buffer) - self._offset >= limit:
                end = self._offset + limit
                break
            if not self._refill(_EXPANSION_BLOCK):
                end = len(self._buffer)
                break
        data = self._buffer[self._offset:end]
        self._offset = end
        return data

    def readinto(self, buffer) -> int:
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)

    def tell(self) -> int:
        """Offset of the next unconsumed decompressed byte."""
        return self._expanded - len(self._buffer) + self._offset

    def seek(self, offset: int, whence: int = os.SEEK_SET) -> int:
        raise io.UnsupportedOperation("the expanded payload stream is forward-only")

    def readable(self) -> bool:
        return True

    def writable(self) -> bool:
        return False

    def seekable(self) -> bool:
        return False

    def finish(self) -> tuple[int, str]:
        """Drain what the validator never read, then close the stored payload.

        A validator may stop before EOF; everything still inside the gzip
        stream must reach the payload file (and the digest), otherwise the
        stored payload would be a prefix of what was uploaded.
        """
        while self._refill(_EXPANSION_BLOCK):
            pass
        if not self._closed:
            self._closed = True
            self._target.close()
        return self._expanded, self._digest.hexdigest()


class _ConcatenatedChunkStream:
    """Forward-only file-like view over an ordered list of staged chunk files.

    Chunked uploads currently concatenate every chunk into a ``final`` file just
    so a gzip expansion can read it back.  For a non-BGZF gzip upload that staging
    copy is pure overhead: the decompressor can consume the chunk files in order
    directly, which removes one full write and one full read of the compressed
    bytes.  Only forward reads are needed, so ``seek`` is deliberately absent.
    """

    def __init__(self, chunk_paths: list[Path]):
        self._paths = list(chunk_paths)
        self._index = 0
        self._handle: BinaryIO | None = None
        self._buffer = b""

    def _open_next(self) -> bool:
        if self._handle is not None:
            self._handle.close()
            self._handle = None
        while self._index < len(self._paths):
            path = self._paths[self._index]
            self._index += 1
            try:
                self._handle = open(path, "rb")
                return True
            except FileNotFoundError:
                continue
        return False

    def _fill(self) -> bool:
        while True:
            if self._handle is None and not self._open_next():
                return False
            assert self._handle is not None
            block = self._handle.read(1024 * 1024)
            if block:
                self._buffer += block
                return True
            self._handle.close()
            self._handle = None

    def read(self, size: int = -1) -> bytes:
        if size == 0:
            return b""
        if size < 0:
            parts = [self._buffer]
            self._buffer = b""
            while self._fill():
                parts.append(self._buffer)
                self._buffer = b""
            return b"".join(parts)
        while len(self._buffer) < size:
            if not self._fill():
                break
        data, self._buffer = self._buffer[:size], self._buffer[size:]
        return data

    def readable(self) -> bool:
        return True

    def writable(self) -> bool:
        return False

    def seekable(self) -> bool:
        return False

    def finish(self) -> tuple[int, str]:
        """Drain what the validator never read, then close the stored payload.

        A validator may stop before EOF; everything still inside the gzip
        stream must reach the payload file (and the digest), otherwise the
        stored payload would be a prefix of what was uploaded.
        """
        while self._refill(_EXPANSION_BLOCK):
            pass
        if not self._closed:
            self._closed = True
            self._target.close()
        return self._expanded, self._digest.hexdigest()


class _ConcatenatedChunkStream:
    """Forward-only file-like view over an ordered list of staged chunk files.

    Chunked uploads currently concatenate every chunk into a ``final`` file just
    so a gzip expansion can read it back.  For a non-BGZF gzip upload that staging
    copy is pure overhead: the decompressor can consume the chunk files in order
    directly, which removes one full write and one full read of the compressed
    bytes.  Only forward reads are needed, so ``seek`` is deliberately absent.
    """

    def __init__(self, chunk_paths: list[Path]):
        self._paths = list(chunk_paths)
        self._index = 0
        self._handle: BinaryIO | None = None

    def _open_next(self) -> bool:
        if self._handle is not None:
            self._handle.close()
            self._handle = None
        while self._index < len(self._paths):
            path = self._paths[self._index]
            self._index += 1
            try:
                self._handle = open(path, "rb")
                return True
            except FileNotFoundError:
                continue
        return False

    def read(self, size: int = -1) -> bytes:
        if size == 0:
            return b""
        parts: list[bytes] = []
        remaining = size
        while remaining != 0:
            if self._handle is None and not self._open_next():
                break
            assert self._handle is not None
            block = self._handle.read(1024 * 1024 if remaining < 0 else min(remaining, 1024 * 1024))
            if block:
                parts.append(block)
                if remaining > 0:
                    remaining -= len(block)
                continue
            self._handle.close()
            self._handle = None
        return b"".join(parts)

    def readable(self) -> bool:
        return True

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


def _stream_size(stream: BinaryIO) -> int | None:
    """Best-effort compressed size of a seekable stream, preserving position."""
    try:
        current = stream.tell()
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        stream.seek(current)
        return int(size)
    except (AttributeError, OSError, ValueError):
        return None


def _validate_claimed_stream(
    stream: BinaryIO,
    filename: str | None,
    content_type: str | None = None,
    format_hint: str | None = None,
) -> dict[str, Any]:
    if not _is_gzip_upload(filename, content_type):
        return _validate_plain_claimed_stream(stream, filename, content_type, format_hint)
    settings = get_settings()
    compressed_size = _stream_size(stream)
    try:
        with gzip.GzipFile(fileobj=stream, mode="rb") as raw:
            payload = _BoundedExpandedStream(
                raw,
                max_expanded_size=settings.max_expanded_size,
                compressed_size=compressed_size,
                max_compression_ratio=settings.max_compression_ratio,
            )
            return _validate_plain_claimed_stream(
                payload, _without_gzip_suffix(filename), content_type, format_hint
            )
    except (gzip.BadGzipFile, EOFError, OSError, zlib.error) as exc:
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
    """Compute SHA-256 hash of a file stream.

    Retained as the reference implementation used by tests: the expanded-payload
    path now fuses the same digest into the decompression copy, so production
    code no longer re-reads a whole payload through this helper.
    """
    h = hashlib.sha256()
    while True:
        chunk = file.read(chunk_size)
        if not chunk:
            break
        h.update(chunk)
    file.seek(0)
    return h.hexdigest()


def _is_bgzf_path(path: Path) -> bool:
    """Return whether a stored payload is still a BGZF-compressed stream."""
    from ..genome.bgzf import is_bgzf

    return is_bgzf(path)


#: Suffixes a biological payload may carry when no upload manifest names it.
#: Everything else in a genome directory is an index, annotation, or metadata
#: sidecar and must never be handed to a FASTA reader as the genome payload.
_BIOLOGICAL_PAYLOAD_SUFFIXES = frozenset({
    ".fa", ".fasta", ".fna", ".fas", ".ffn", ".frn", ".mpfa", ".seq",
    ".txt", ".gz", ".bgz", ".bgzf", ".2bit",
})

#: Sidecars that are never a payload, even when a stale metadata file names one.
_NON_PAYLOAD_SUFFIXES = frozenset({
    ".json", ".fai", ".gff", ".gff3", ".gtf", ".bed", ".tsv", ".csv",
})

_COMPRESSION_SUFFIXES = (".bgzf", ".bgz", ".gz")


def _content_suffix(name: str) -> str:
    """Return the suffix that identifies content, ignoring one compression layer.

    ``genes.gff3.gz`` is still an annotation: its transport compression must not
    hide the ``.gff3`` sidecar suffix from the payload check.
    """
    lowered = name.lower()
    for compression in _COMPRESSION_SUFFIXES:
        if lowered.endswith(compression):
            lowered = lowered[: -len(compression)]
            break
    return Path(lowered).suffix


def _is_sidecar_name(name: str) -> bool:
    return _content_suffix(name) in _NON_PAYLOAD_SUFFIXES


def _is_biological_payload_name(name: str) -> bool:
    return (
        not _is_sidecar_name(name)
        and Path(name).suffix.lower() in _BIOLOGICAL_PAYLOAD_SUFFIXES
    )


def _replace_file_atomically(source: Path, destination: Path) -> None:
    """Move ``source`` over ``destination`` without a missing-file window.

    Re-publishing identical content-addressed bytes resolves to the same
    destination file, so the old payload must stay readable until the instant it
    is replaced.  ``os.replace`` is atomic when both paths share a filesystem;
    when they do not (a custom ``tmp_dir`` on another mount) the bytes are
    staged into a temporary file *inside the destination directory* and that
    file is replaced, so no reader can ever observe the destination unlinked.
    The source is removed afterwards, matching :func:`shutil.move` semantics.
    """
    try:
        same_device = source.stat().st_dev == destination.parent.stat().st_dev
    except OSError:
        same_device = False
    if same_device:
        os.replace(source, destination)
        return

    temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
    try:
        with source.open("rb") as src, temporary.open("wb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
            dst.flush()
            os.fsync(dst.fileno())
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    source.unlink(missing_ok=True)


class _Materialization(NamedTuple):
    """Everything an upload path needs to publish a stored payload."""

    payload_path: Path
    stored_filename: str
    compressed: bool
    payload_size: int
    expanded_digest: str | None
    #: ``None`` only when the caller asked for materialization without
    #: validation (:func:`_materialize_payload`).
    validation: dict[str, Any] | None


def _materialize_payload(
    raw_path: Path,
    filename: str,
    content_type: str | None,
) -> tuple[Path, str, bool, int, str | None]:
    """Return a seekable biological payload for ``raw_path`` and its logical size.

    A genuine BGZF member is kept compressed and read in place through its
    block index -- that is the point of BGZF, and it avoids storing a second
    (expanded) copy on disk.  Any other compressed upload (including a
    single-member gzip that merely carries a ``.bgz`` name) is expanded in
    bounded chunks into ``raw_path + ".decompressed"``, because FASTA indexing
    needs byte-addressable random access that a general gzip stream cannot give.

    Returns ``(payload_path, stored_filename, compressed, payload_size,
    expanded_digest)`` where ``payload_size`` is always the logical uncompressed
    size.  ``expanded_digest`` is the lowercase hex SHA-256 of the exact bytes
    written to the expanded payload, computed while decompressing so callers
    never re-read the whole file to identify it; it is ``None`` on the branches
    that do not expand (plain pass-through and in-place BGZF), where callers
    already hold the digest of the stored transport bytes.  Both
    decompression-bomb limits (expanded total and expanded/compressed ratio)
    come from :func:`get_settings` and are enforced on every branch, including
    the in-place BGZF path where nothing is actually expanded.

    This is the no-validation form, kept as the stable 5-tuple contract for
    callers that do not need validation fused; the upload paths call
    :func:`_materialize_validated_payload` instead.
    """
    materialized = _materialize(
        raw_path, filename, content_type, format_hint=None, validate=False
    )
    return (
        materialized.payload_path,
        materialized.stored_filename,
        materialized.compressed,
        materialized.payload_size,
        materialized.expanded_digest,
    )


def _materialize_validated_payload(
    raw_path: Path,
    filename: str,
    content_type: str | None,
    format_hint: str | None = None,
) -> _Materialization:
    """Materialize the payload and validate the expanded bytes in one pass.

    For a non-BGZF gzip upload the format validators read the decompressing
    stream itself (:class:`_ExpandedPayloadStream`), so the expanded payload is
    written, hashed, and validated exactly once instead of being written once
    and then re-opened for a second full read.  The returned ``validation`` is
    the dict ``_validate_path`` would have produced for the finished payload
    from the same ``stored_filename``/``content_type``/``format_hint``.

    The plain pass-through and genuine BGZF branches are unchanged: their
    payloads are already the bytes a validator would read, so they still go
    through ``_validate_path``.
    """
    return _materialize(raw_path, filename, content_type, format_hint=format_hint, validate=True)


def _expand_gzip_stream(
    source: BinaryIO,
    payload_path: Path,
    *,
    stored_filename: str,
    compressed_size: int,
    settings,
    format_hint: str | None,
    validate: bool,
) -> _Materialization:
    """Expand one gzip source into ``payload_path``, hashing/validating as it goes.

    Shared by the staged-file path (``_materialize``) and the chunk-stream path
    (``_materialize_from_chunks``) so both keep identical budget accounting,
    error precedence and cleanup semantics.
    """
    expanded_digest = hashlib.sha256()
    validation = None
    try:
        with payload_path.open("wb") as target:
            stream = _ExpandedPayloadStream(
                source,
                target,
                digest=expanded_digest,
                max_expanded_size=settings.max_expanded_size,
                compressed_size=compressed_size,
                max_compression_ratio=settings.max_compression_ratio,
            )
            if validate:
                # ``_without_gzip_suffix`` guarantees ``stored_filename`` cannot
                # claim gzip again and the stored payload is plain, so this is
                # exactly the validation ``_validate_path`` ran over the
                # finished file -- with the file never re-read for it.
                try:
                    validation = _validate_plain_claimed_stream(
                        stream, stored_filename, None, format_hint
                    )
                except (FileTooLargeError, ValidationError):
                    # The old order was "expand the whole stream first, then
                    # validate", so a fault in the compressed tail (truncation,
                    # corruption, an over-budget tail) won over a format error
                    # raised from the prefix that did decompress.  Draining the
                    # remainder before letting the format error out keeps that
                    # precedence exactly, and stays inside the same expansion
                    # budget the old pass was bound by.
                    stream.finish()
                    raise
            else:
                while stream.read(_EXPANSION_BLOCK):
                    pass
            expanded_size, expanded_digest_hex = stream.finish()
    except (FileTooLargeError, ValidationError):
        payload_path.unlink(missing_ok=True)
        raise
    except (gzip.BadGzipFile, EOFError, OSError, zlib.error) as exc:
        payload_path.unlink(missing_ok=True)
        raise ValidationError("Invalid gzip biological upload: the compressed stream is unreadable.") from exc
    return _Materialization(
        payload_path, stored_filename, True, expanded_size, expanded_digest_hex, validation
    )


def _materialize(
    raw_path: Path,
    filename: str,
    content_type: str | None,
    *,
    format_hint: str | None,
    validate: bool,
) -> _Materialization:
    """Return a seekable biological payload, validating it while it is built."""
    if not _is_gzip_upload(filename, content_type):
        stored_filename = _sanitize_filename(filename)
        validation = (
            _validate_path(raw_path, stored_filename, content_type, format_hint)
            if validate
            else None
        )
        return _Materialization(
            raw_path, stored_filename, False, raw_path.stat().st_size, None, validation
        )
    from ..genome.bgzf import (
        BgzfFormatError,
        build_block_index,
        is_bgzf,
    )

    settings = get_settings()
    compressed_size = raw_path.stat().st_size
    if is_bgzf(raw_path):
        try:
            block_index = build_block_index(
                raw_path,
                max_expanded_size=settings.max_expanded_size,
                max_compression_ratio=settings.max_compression_ratio,
            )
        except BgzfFormatError:
            # Header claims BGZF but the layout does not parse (corrupt member
            # or a non-BGZF stream with an FEXTRA block): fall back to the
            # existing whole-stream expansion path.
            block_index = None
        if block_index is not None:
            # Nothing is expanded, but the block index still reports the total
            # decompressed size, so the same expansion ceiling applies.
            stored_filename = _sanitize_filename(filename)
            validation = (
                _validate_path(raw_path, stored_filename, None, format_hint)
                if validate
                else None
            )
            return _Materialization(
                raw_path, stored_filename, True, block_index.uncompressed_size, None, validation
            )

    stored_filename = _sanitize_filename(_without_gzip_suffix(filename))
    payload_path = raw_path.with_name(raw_path.name + ".decompressed")
    with gzip.open(raw_path, "rb") as source:
        return _expand_gzip_stream(
            source,
            payload_path,
            stored_filename=stored_filename,
            compressed_size=compressed_size,
            settings=settings,
            format_hint=format_hint,
            validate=validate,
        )


def _hash_chunk_stream(chunk_paths: list[Path]) -> str:
    """SHA-256 of the concatenated staged chunk bytes, read once, no staging copy."""
    digest = hashlib.sha256()
    with _ConcatenatedChunkStream(chunk_paths) as raw:
        while block := raw.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def _materialize_from_chunks(
    chunk_paths: list[Path],
    payload_path: Path,
    filename: str,
    content_type: str | None,
    format_hint: str | None,
    compressed_size: int,
) -> _Materialization:
    """Expand a staged chunk set in a single read, without a ``final`` copy.

    Preconditions (checked by the caller): the upload is a gzip stream that is
    not BGZF, so the stored payload must be the expanded form and no in-place
    compressed copy is needed.
    """
    settings = get_settings()
    stored_filename = _sanitize_filename(_without_gzip_suffix(filename))
    with _ConcatenatedChunkStream(chunk_paths) as raw:
        source = gzip.GzipFile(fileobj=raw, mode="rb")
        try:
            return _expand_gzip_stream(
                source,
                payload_path,
                stored_filename=stored_filename,
                compressed_size=compressed_size,
                settings=settings,
                format_hint=format_hint,
                validate=True,
            )
        finally:
            source.close()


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

        chunk_paths = [
            upload_dir / f"chunk_{idx:06d}" for idx in sorted(meta["chunks"])
            if (upload_dir / f"chunk_{idx:06d}").exists()
        ]

        # Verify size from the staged chunk sizes before reading anything.  This
        # is the same byte total concatenation would produce, so the historical
        # error ordering ("size mismatch before decompression") is preserved.
        actual_size = sum(path.stat().st_size for path in chunk_paths)
        if actual_size != meta["file_size"]:
            # The declared byte total cannot be repaired by retrying finalization.
            shutil.rmtree(upload_dir, ignore_errors=True)
            raise AppError(
                f"Upload size mismatch: expected {meta['file_size']}, got {actual_size}",
                error_code="upload_size_mismatch",
            )

        from ..genome.bgzf import is_bgzf_bytes

        head = b""
        if chunk_paths:
            with open(chunk_paths[0], "rb") as first_chunk:
                head = first_chunk.read(18)
        gzip_upload = _is_gzip_upload(meta.get("filename"), meta.get("content_type"))

        # A non-BGZF gzip upload is stored expanded, so the compressed bytes are
        # never needed on disk: feed the staged chunks straight into the
        # decompressor instead of first writing (and then re-reading) a
        # concatenated ``final`` copy.  The client-declared compressed hash still
        # wins over decompression errors, so it is checked in its own read first.
        if gzip_upload and not is_bgzf_bytes(head):
            final_path = upload_dir / "final"
            raw_file_hash = None
            if expected_sha256:
                raw_file_hash = _hash_chunk_stream(chunk_paths)
                if expected_sha256.lower() != raw_file_hash.lower():
                    shutil.rmtree(upload_dir, ignore_errors=True)
                    raise AppError("Upload hash mismatch", error_code="upload_hash_mismatch")
            try:
                materialization = _materialize_from_chunks(
                    chunk_paths,
                    upload_dir / "final.decompressed",
                    meta["filename"],
                    meta.get("content_type"),
                    meta.get("format_hint"),
                    actual_size,
                )
                payload_path = materialization.payload_path
                safe_filename = materialization.stored_filename
                compressed = materialization.compressed
                payload_size = materialization.payload_size
                expanded_digest = materialization.expanded_digest
                validation = materialization.validation
                if validation is None:  # pragma: no cover - contract guard
                    raise RuntimeError("upload payload was not validated")
                if expanded_digest is None:  # pragma: no cover - contract guard
                    raise RuntimeError("expanded upload payload was not hashed")
                file_hash = expanded_digest
                # Same 18-byte probe as the staged path, so the ``bgzf``/storage
                # contract is identical whichever staging form was used.
                bgzf_payload = _is_bgzf_path(payload_path)
            except (ValidationError, FileTooLargeError):
                shutil.rmtree(upload_dir, ignore_errors=True)
                raise
        else:
            # Concatenate chunks
            final_path = upload_dir / "final"
            raw_digest = hashlib.sha256()
            with open(final_path, "wb") as out:
                for chunk_path in chunk_paths:
                    with open(chunk_path, "rb") as chunk:
                        while block := chunk.read(1024 * 1024):
                            raw_digest.update(block)
                            out.write(block)

            # Verify the hash supplied by a chunked client against the compressed bytes.
            if expected_sha256:
                raw_file_hash = raw_digest.hexdigest()
                # Hex digests are case-insensitive everywhere else (chunk-level
                # checks compare ``.lower()`` on both sides); compare the same way
                # here so an upper-case client digest cannot fail every chunk only
                # to reject the assembled upload with ``upload_hash_mismatch``.
                if expected_sha256.lower() != raw_file_hash.lower():
                    # The client-declared final digest cannot match this staged payload.
                    shutil.rmtree(upload_dir, ignore_errors=True)
                    raise AppError("Upload hash mismatch", error_code="upload_hash_mismatch")

            try:
                (
                    payload_path,
                    safe_filename,
                    compressed,
                    payload_size,
                    expanded_digest,
                    validation,
                ) = _materialize_validated_payload(
                    final_path, meta["filename"], meta.get("content_type"), meta.get("format_hint")
                )
                if validation is None:  # pragma: no cover - contract guard
                    raise RuntimeError("upload payload was not validated")
                if payload_path == final_path:
                    file_hash = raw_digest.hexdigest()
                else:
                    # The expanded payload's digest was fused into the expansion
                    # copy; reading it back a second time would only re-hash bytes
                    # that were just written from the same chunks.
                    if expanded_digest is None:  # pragma: no cover - contract guard
                        raise RuntimeError("expanded upload payload was not hashed")
                    file_hash = expanded_digest
                bgzf_payload = compressed and _is_bgzf_path(payload_path)
            except (ValidationError, FileTooLargeError):
                shutil.rmtree(upload_dir, ignore_errors=True)
                raise

        # Store the uncompressed, seekable payload so FASTA indexing can use
        # byte offsets and random access. The hash identifies canonical content.
        store_dir = self.uploads_dir / file_hash[:2] / file_hash
        store_dir.mkdir(parents=True, exist_ok=True)
        stored_path = store_dir / safe_filename
        # Atomic replace, never unlink-then-move: an identical re-upload owns
        # the same content-addressed path and a reader may be opening it now.
        _replace_file_atomically(payload_path, stored_path)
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
                "bgzf": bgzf_payload,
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
            (
                payload_path,
                stored_filename,
                compressed,
                payload_size,
                expanded_digest,
                validation,
            ) = _materialize_validated_payload(
                temp, safe_filename, content_type, format_hint
            )
            if validation is None:  # pragma: no cover - contract guard
                raise RuntimeError("upload payload was not validated")
            if payload_path == temp:
                file_hash = raw_digest.hexdigest()
            else:
                # Same fused digest as the chunked-completion path: the
                # expansion copy is never read back just to identify it.
                if expanded_digest is None:  # pragma: no cover - contract guard
                    raise RuntimeError("expanded upload payload was not hashed")
                file_hash = expanded_digest
            bgzf_payload = compressed and _is_bgzf_path(payload_path)
            store_dir = self.uploads_dir / file_hash[:2] / file_hash
            # Content addressing means an identical re-save resolves to a
            # directory that already exists and holds someone else's data.
            # Callers that may have to roll back need to know which case this
            # was, so record it here where the truth is known rather than
            # letting them re-derive a hash and hope it matches.
            created_directory = not store_dir.exists()
            store_dir.mkdir(parents=True, exist_ok=True)
            stored_path = store_dir / stored_filename
            # Same content address, same destination: replace atomically so a
            # concurrent reader never sees the live payload disappear.
            _replace_file_atomically(payload_path, stored_path)
            result = {
                "file_hash": file_hash, "stored_path": str(stored_path),
                "file_size": payload_size, "filename": stored_filename,
                "content_type": content_type, "detected_format": validation.get("format"),
                "created_directory": created_directory,
            }
            if compressed:
                result.update({
                    "compressed": True,
                    "compressed_file_size": total,
                    "original_filename": safe_filename,
                    "raw_file_hash": raw_digest.hexdigest(),
                    "bgzf": bgzf_payload,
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
        """Resolve the canonical biological payload, never an index/annotation.

        Resolution order is deliberate:

        1. the upload manifest (``meta.json``) ``stored_path`` -- the
           authoritative record written by both upload paths;
        2. a payload explicitly named by ``genome_meta.json``;
        3. a directory scan restricted to known biological payload suffixes
           (:data:`_BIOLOGICAL_PAYLOAD_SUFFIXES`).

        Genome directories also hold ``fasta_index.json``, ``genome_meta.json``,
        ``.fai`` indexes, and GFF/GTF/BED annotation sidecars.  None of those may
        ever masquerade as the payload, because callers hand the result straight
        to a FASTA/index reader; an annotation-only directory therefore has no
        payload at all.  Sidecars with a forbidden suffix are rejected when
        ``genome_meta.json`` names them.  The upload manifest stays authoritative
        because a generic BED/GFF upload is itself a legitimate uploaded payload.
        """
        file_hash = _validate_hex_id(file_hash, "file_hash")
        store_dir = self.uploads_dir / file_hash[:2] / file_hash
        if not store_dir.exists():
            return None

        def named_payload(value: Any) -> Path | None:
            """Resolve one requested name to an existing non-sidecar file."""
            if not isinstance(value, str) or not value.strip():
                return None
            candidate = store_dir / Path(value).name
            if not candidate.is_file():
                return None
            if _is_sidecar_name(candidate.name):
                return None
            return candidate

        # The upload manifest records the canonical stored file. It is written
        # only by the upload paths and is authoritative even when the upload
        # itself is a BED/GFF annotation (generic uploads are legitimate too).
        manifest_path = store_dir / "meta.json"
        if manifest_path.exists():
            try:
                with open(manifest_path) as f:
                    stored_path = json.load(f).get("stored_path")
            except (OSError, ValueError, TypeError):
                stored_path = None
            if isinstance(stored_path, str) and stored_path:
                candidate = store_dir / Path(stored_path).name
                if candidate.is_file():
                    return candidate

        # Older or hand-built genome directories may name the payload in
        # genome_meta.json instead of the upload manifest.
        genome_meta_path = store_dir / "genome_meta.json"
        if genome_meta_path.exists():
            try:
                with open(genome_meta_path) as f:
                    genome_meta = json.load(f)
            except (OSError, ValueError, TypeError):
                genome_meta = None
            if isinstance(genome_meta, dict):
                for key in ("stored_path", "payload_filename", "payload_path", "fasta_filename"):
                    candidate = named_payload(genome_meta.get(key))
                    if candidate is not None:
                        return candidate

        # Last resort: only files that can actually be a biological payload.
        for f in store_dir.iterdir():
            if f.is_file() and _is_biological_payload_name(f.name):
                return f
        return None

    def genome_dir(self, genome_id: str) -> Path:
        """Resolve the directory for genome data without touching the filesystem.

        This is the accessor every *read* path must use: asking where a genome
        would live must not make it look like it exists.  Use
        :meth:`get_genome_dir` when the caller is about to write.
        """
        genome_id = _validate_hex_id(genome_id, "genome_id")
        return self.uploads_dir / genome_id[:2] / genome_id

    def get_genome_dir(self, genome_id: str, *, create: bool = True) -> Path:
        """Resolve the directory for genome data (indexes, annotations).

        ``create`` defaults to True so existing write paths keep materializing
        the directory.  Read paths must use :meth:`genome_dir` (or pass
        ``create=False``) instead: a query for an unknown genome must never
        leave an empty directory behind that then reads as "exists".
        """
        d = self.genome_dir(genome_id)
        if create:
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
