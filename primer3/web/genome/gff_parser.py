"""GFF3/GTF and BED annotation parsers."""
from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from ..errors import ValidationError
from ..storage.uploads import (
    is_bed_skippable_line,
    parse_gff2_attributes,
    parse_gff3_attributes,
    parse_gtf_attributes,
    split_bed_columns,
    split_gff_columns,
)

logger = logging.getLogger(__name__)


class AnnotationParseError(ValidationError):
    """Raised when a non-empty annotation file yields zero parseable features.

    Rationale (Wave 2 R2-1): the parsers used to ``continue`` past every
    malformed line, so input the upload validator accepted could still produce
    zero features.  The service then answered ``200`` with ``feature_count=0``
    and quietly replaced a good partition with an empty one.  A non-empty input
    with no parseable rows is now an explicit typed failure; ``genome_service``
    wraps it as ``ValidationError("Failed to parse annotation: ...")`` so the
    client gets a 4xx instead of a successful empty annotation.
    """


@dataclass
class AnnotationParseStats:
    """Counters for one annotation parse pass.

    ``write_feature_store`` (``feature_store.py``) owns the partition manifest
    schema and is outside this fix's allowed edit set, so these counters cannot
    be persisted into that manifest yet.  They are therefore (a) returned to
    callers that pass a ``stats`` object and (b) summarized in a WARNING log at
    the end of every parse, which keeps silent row drops observable.  The
    zero-feature case is escalated to ``AnnotationParseError``.
    """

    format: str = ""
    lines: int = 0          # non-blank lines seen, including comments/track/browser
    data_lines: int = 0     # lines that were meant to carry one feature
    parsed: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


def _record_parse_error(stats: AnnotationParseStats, line_number: int, reason: str) -> None:
    """Count and log one unparseable row instead of dropping it silently."""
    stats.skipped += 1
    detail = f"line {line_number}: {reason}"
    if len(stats.errors) < 20:
        stats.errors.append(detail)
    logger.warning(
        "Unparseable %s annotation row %s", stats.format.upper() or "ANNOTATION", detail
    )


def _finish_parse(stats: AnnotationParseStats, file_path: Path) -> None:
    """Log the skip summary and fail loudly when nothing could be parsed."""
    label = stats.format.upper() or "ANNOTATION"
    if stats.skipped:
        logger.warning(
            "%s annotation %s: %d of %d data row(s) were invalid; first: %s",
            label,
            file_path,
            stats.skipped,
            stats.data_lines,
            "; ".join(stats.errors[:3]) or "n/a",
        )
    if stats.parsed == 0 and stats.data_lines > 0:
        first_error = f" (first error {stats.errors[0]})" if stats.errors else ""
        raise AnnotationParseError(
            f"{file_path.name}: {stats.data_lines} data row(s) present but none could be "
            f"parsed as {label}{first_error}"
        )
    if stats.parsed == 0 and stats.lines > 0:
        # Only comments/track/browser lines: the upload validator rejects this
        # for known suffixes, but the unknown-suffix path skips validation, so
        # warn there rather than publishing an empty store with no signal.
        logger.warning(
            "%s annotation %s contains no feature rows (comments/headers only)", label, file_path
        )


def _prefix_stats(stats: AnnotationParseStats | None, format_name: str) -> AnnotationParseStats:
    if stats is None:
        return AnnotationParseStats(format=format_name)
    if not stats.format:
        stats.format = format_name
    return stats


def parse_gff3(file_path: Path, stats: AnnotationParseStats | None = None) -> Iterator[dict]:
    """Parse a GFF3 file, yielding feature dicts.

    Unparseable rows are counted and logged (never dropped silently); see
    ``AnnotationParseStats``.
    """
    stats = _prefix_stats(stats, "gff3")
    with open(file_path, encoding="utf-8", errors="replace") as f:
        for line_number, raw_line in enumerate(f, start=1):
            line = raw_line.rstrip("\n\r")
            if not line.strip():
                continue
            stats.lines += 1
            if line.strip().startswith("#"):
                continue
            stats.data_lines += 1
            parts = split_gff_columns(line)
            if len(parts) != 9:
                _record_parse_error(stats, line_number, "expected exactly 9 tab-separated columns")
                continue
            seqid, source, feature_type, start, end, score, strand, phase, attributes_str = parts[:9]

            try:
                start_pos = int(start)
                end_pos = int(end)
            except ValueError:
                _record_parse_error(stats, line_number, "column 4/5 (start/end) are not integers")
                continue

            # Shared grammar: same function the upload validator uses.
            attrs = parse_gff3_attributes(attributes_str)
            if attrs is None:
                # Generic .gff files may legally use legacy GFF2 ``tag value``.
                attrs = parse_gff2_attributes(attributes_str)
            if attrs is None:
                _record_parse_error(
                    stats, line_number, "column 9 (attributes) is not valid GFF3 or GFF2"
                )
                continue

            stable_feature_id = f"{attrs.get('gene_id', attrs.get('gene', ''))}:{attrs.get('transcript_id', attrs.get('transcript', ''))}:{feature_type}:{start_pos}-{end_pos}".strip(':')
            feature_id = attrs.get("ID", attrs.get("Name", stable_feature_id))
            if not feature_id:
                feature_id = f"{seqid}:{feature_type}:{start_pos}-{end_pos}"

            stats.parsed += 1
            yield {
                "feature_id": feature_id,
                "stable_feature_id": stable_feature_id or feature_id,
                "seqid": seqid,
                "source": source or "gff",
                "type": feature_type,
                "start": start_pos,
                "end": end_pos,
                "score": score if score != "." else None,
                "strand": strand if strand in ("+", "-") else ".",
                "phase": phase if phase != "." else None,
                "attributes": attrs,
            }
    _finish_parse(stats, file_path)


def parse_gtf(file_path: Path, stats: AnnotationParseStats | None = None) -> Iterator[dict]:
    """Parse a GTF file, yielding feature dicts.

    Quoted attribute values may contain ``;``; the shared
    ``parse_gtf_attributes`` tokenizer and the upload validator both honour the
    quoting, so a real RefSeq GTF is accepted and parsed identically.
    """
    stats = _prefix_stats(stats, "gtf")
    with open(file_path, encoding="utf-8", errors="replace") as f:
        for line_number, raw_line in enumerate(f, start=1):
            line = raw_line.rstrip("\n\r")
            if not line.strip():
                continue
            stats.lines += 1
            if line.strip().startswith("#"):
                continue
            stats.data_lines += 1
            parts = split_gff_columns(line)
            if len(parts) != 9:
                _record_parse_error(stats, line_number, "expected exactly 9 tab-separated columns")
                continue
            seqid, source, feature_type, start, end, score, strand, phase, attributes_str = parts[:9]

            try:
                start_pos = int(start)
                end_pos = int(end)
            except ValueError:
                _record_parse_error(stats, line_number, "column 4/5 (start/end) are not integers")
                continue

            attrs = parse_gtf_attributes(attributes_str)
            if attrs is None:
                _record_parse_error(stats, line_number, 'column 9 (attributes) is not valid key "value"')
                continue

            feature_id = f"{attrs.get('gene_id', '')}:{attrs.get('transcript_id', '')}:{feature_type}:{start_pos}-{end_pos}".strip(':')
            if not feature_id:
                feature_id = f"{seqid}:{feature_type}:{start_pos}-{end_pos}"

            stats.parsed += 1
            yield {
                "feature_id": feature_id,
                "seqid": seqid,
                "source": source or "gtf",
                "type": feature_type,
                "start": start_pos,
                "end": end_pos,
                "score": score if score != "." else None,
                "strand": strand if strand in ("+", "-") else ".",
                "phase": phase if phase != "." else None,
                "attributes": attrs,
            }
    _finish_parse(stats, file_path)


def parse_bed(file_path: Path, stats: AnnotationParseStats | None = None) -> Iterator[dict]:
    """Parse a BED file (up to BED12), yielding feature dicts.

    The separator is chosen per line by ``split_bed_columns``: a line with a Tab
    is tab-separated (so a ``name`` containing spaces stays intact), otherwise
    any run of whitespace separates the fields.  That is the same helper the
    upload validator uses, so "accepted" implies "parsed the same way".
    Unparseable rows are counted and logged, never silently skipped.
    """
    stats = _prefix_stats(stats, "bed")
    with open(file_path, encoding="utf-8", errors="replace") as f:
        for line_number, raw_line in enumerate(f, start=1):
            line = raw_line.rstrip("\n\r")
            stripped = line.strip()
            if not stripped:
                continue
            stats.lines += 1
            if is_bed_skippable_line(stripped):
                continue
            stats.data_lines += 1
            parts = split_bed_columns(line)
            if len(parts) < 3:
                _record_parse_error(stats, line_number, "expected at least 3 columns")
                continue

            try:
                start_pos = int(parts[1]) + 1  # BED is 0-based half-open; internal stays 1-based
                end_pos = int(parts[2])
            except ValueError:
                _record_parse_error(stats, line_number, "column 2/3 (start/end) are not integers")
                continue
            if start_pos < 1 or end_pos < start_pos:
                # Mirror the validator's ``0 <= start < end`` floor so an
                # accepted file can never become a negative-length feature.
                _record_parse_error(stats, line_number, "expected 0 <= start < end")
                continue

            seqid = parts[0]
            name = parts[3] if len(parts) > 3 else f"{seqid}:{start_pos}-{end_pos}"
            score = parts[4] if len(parts) > 4 else "0"
            strand = parts[5] if len(parts) > 5 and parts[5] in "+-" else "."

            attrs = {}
            if len(parts) > 6:
                attrs["thick_start"] = parts[6]
            if len(parts) > 7:
                attrs["thick_end"] = parts[7]
            if len(parts) > 9:
                attrs["block_count"] = parts[9]
                attrs["block_sizes"] = parts[10] if len(parts) > 10 else ""
                attrs["block_starts"] = parts[11] if len(parts) > 11 else ""

            stats.parsed += 1
            yield {
                "feature_id": name,
                "seqid": seqid,
                "source": "bed",
                "type": "bed_feature",
                "start": start_pos,
                "end": end_pos,
                "score": score,
                "strand": strand,
                "phase": None,
                "attributes": attrs,
            }
    _finish_parse(stats, file_path)


def iter_annotation_file(
    file_path: Path,
    format_hint: str | None = None,
    stats: AnnotationParseStats | None = None,
) -> Iterator[dict]:
    """Stream an annotation file after auto-detecting GFF3, GTF, or BED."""
    suffix = file_path.suffix.lower()
    if format_hint:
        fmt = format_hint.lower()
    elif suffix in (".gff3", ".gff"):
        fmt = "gff3"
    elif suffix == ".gtf":
        fmt = "gtf"
    elif suffix == ".bed":
        fmt = "bed"
    else:
        # Auto-detect by peeking
        with open(file_path, encoding="utf-8", errors="replace") as f:
            first = ""
            for line in f:
                if not line.startswith("#"):
                    first = line
                    break
            f.seek(0)
            head = f.read(1000)
        if "gff-version" in head:
            fmt = "gff3"
        elif '\tgene_id "' in first or "transcript_id" in first:
            fmt = "gtf"
        else:
            fmt = "bed"

    if fmt == "gff3":
        yield from parse_gff3(file_path, stats)
    elif fmt == "gtf":
        yield from parse_gtf(file_path, stats)
    else:
        yield from parse_bed(file_path, stats)


def parse_annotation_file(
    file_path: Path,
    format_hint: str | None = None,
    stats: AnnotationParseStats | None = None,
) -> list[dict]:
    """Compatibility wrapper returning all parsed annotation features."""
    return list(iter_annotation_file(file_path, format_hint, stats))


def build_interval_index(features: list[dict]) -> dict[str, list[tuple[int, int, dict]]]:
    """Build a simple interval index (sorted by start per seqid).

    For efficient overlap queries, use intervaltree if available.
    This is a simple sorted list for binary search.
    """
    index: dict[str, list[tuple[int, int, dict]]] = defaultdict(list)
    for feat in features:
        index[feat["seqid"]].append((feat["start"], feat["end"], feat))
    for seqid in index:
        index[seqid].sort(key=lambda x: x[0])
    return dict(index)


def query_overlaps(index: dict[str, list[tuple[int, int, dict]]], seqid: str,
                   start: int, end: int) -> list[dict]:
    """Query features overlapping a region."""
    intervals = index.get(seqid, [])
    results = []
    for istart, iend, feat in intervals:
        if istart > end:
            break
        if iend >= start:
            results.append(feat)
    return results
