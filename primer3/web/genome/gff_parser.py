"""GFF3/GTF and BED annotation parsers."""
from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

logger = logging.getLogger(__name__)


def parse_gff3(file_path: Path) -> Iterator[dict]:
    """Parse a GFF3 file, yielding feature dicts."""
    with open(file_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n\r")
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 9:
                continue
            seqid, source, feature_type, start, end, score, strand, phase, attributes_str = parts[:9]

            try:
                start_pos = int(start)
                end_pos = int(end)
            except ValueError:
                continue

            # Parse attributes
            attrs = {}
            for attr in attributes_str.split(";"):
                attr = attr.strip()
                if "=" in attr:
                    key, val = attr.split("=", 1)
                    attrs[key.strip()] = val.strip()

            stable_feature_id = f"{attrs.get('gene_id', attrs.get('gene', ''))}:{attrs.get('transcript_id', attrs.get('transcript', ''))}:{feature_type}:{start_pos}-{end_pos}".strip(':')
            feature_id = attrs.get("ID", attrs.get("Name", stable_feature_id))
            if not feature_id:
                feature_id = f"{seqid}:{feature_type}:{start_pos}-{end_pos}"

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


def parse_gtf(file_path: Path) -> Iterator[dict]:
    """Parse a GTF file, yielding feature dicts."""
    with open(file_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n\r")
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 9:
                continue
            seqid, source, feature_type, start, end, score, strand, phase, attributes_str = parts[:9]

            try:
                start_pos = int(start)
                end_pos = int(end)
            except ValueError:
                continue

            attrs = {}
            for attr in attributes_str.split(";"):
                attr = attr.strip()
                if not attr:
                    continue
                if " " in attr:
                    key, val = attr.split(" ", 1)
                    val = val.strip().strip('"')
                    attrs[key.strip()] = val

            feature_id = f"{attrs.get('gene_id', '')}:{attrs.get('transcript_id', '')}:{feature_type}:{start_pos}-{end_pos}".strip(':')
            if not feature_id:
                feature_id = f"{seqid}:{feature_type}:{start_pos}-{end_pos}"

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


def parse_bed(file_path: Path) -> Iterator[dict]:
    """Parse a BED file (up to BED12), yielding feature dicts."""
    with open(file_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n\r")
            if not line or line.startswith("#") or line.startswith("track") or line.startswith("browser"):
                continue
            parts = line.split("\t")
            if len(parts) < 3:
                continue

            try:
                start_pos = int(parts[1]) + 1  # BED is 0-based
                end_pos = int(parts[2])
            except ValueError:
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


def iter_annotation_file(file_path: Path, format_hint: str | None = None) -> Iterator[dict]:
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
        yield from parse_gff3(file_path)
    elif fmt == "gtf":
        yield from parse_gtf(file_path)
    else:
        yield from parse_bed(file_path)


def parse_annotation_file(file_path: Path, format_hint: str | None = None) -> list[dict]:
    """Compatibility wrapper returning all parsed annotation features."""
    return list(iter_annotation_file(file_path, format_hint))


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
