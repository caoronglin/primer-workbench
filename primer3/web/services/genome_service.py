"""Genome / CDS / promoter workflow service."""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import logging
import os
import sys
import tempfile
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from ..errors import AppError, FileTooLargeError, NotFoundError, ValidationError
from ..genome import (
    FastaIndex,
    compute_promoter_region,
    index_fasta_with_backend,
    index_source_matches,
    iter_annotation_file,
    load_index,
    read_sequence,
    save_index,
)
from ..genome.feature_store import (
    build_feature_partitions_from_json,
    build_type_histogram,
    build_window_index_from_partition,
    iter_feature_store,
    load_feature_partition,
    load_partition_manifest,
    load_type_histogram,
    load_window_index,
    partition_feature_count,
    partition_manifest_exists,
    partition_store_generation,
    read_window_features,
    window_index_path,
    write_feature_store,
)
from ..genome.promoter import build_primer_design_args as build_promoter_args
from ..genome.references import get_genome_reference_registry
from ..primer3_adapter import get_runner
from ..reference_resources import get_builtin_resource
from ..repositories.upload_repository import UploadRepository, get_upload_repository
from ..settings import get_settings
from .sequence_service import clean_sequence

logger = logging.getLogger(__name__)

_IUPAC_DNA = frozenset("ACGTNRYSWKMBVDH")


@contextmanager
def _interprocess_annotation_lock(lock_path: Path, *, shared: bool = False):
    """Coordinate annotation readers and publishers across Host processes on POSIX."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as handle:
        try:
            import fcntl
        except ImportError:  # pragma: no cover - Windows keeps the in-process lock.
            yield
            return
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _metadata_file_version(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


# A page of the library may reuse the fresh record index for this long.  Any
# service mutation drops `_list_cache`, which invalidates the snapshot
# immediately; only edits made directly on disk can lag by up to this window.
_PAGE_RECORDS_TTL_SECONDS = 2.0

# A failed lazy type-histogram build (read-only store, transient IO) must not make
# every subsequent feature-types call rescan the whole annotation. Remember the
# failure briefly; a re-published store changes the manifest generation, so the
# next generation gets a fresh attempt immediately.
_TYPE_HISTOGRAM_RETRY_SECONDS = 60.0

# Validated FASTA indexes are cached per process.  A freshly indexed genome may
# record a SHA-256 fingerprint, and re-verifying it on every coordinate read
# means hashing the whole payload (4.4 GiB for the tobacco reference = ~3.7 s per
# read).  The cache key includes the index file and payload stat identity, so a
# re-index or external replacement invalidates immediately; only an in-place edit
# that also restores the old mtime can be missed, for at most this TTL.
_INDEX_CACHE_TTL_SECONDS = 30.0
_INDEX_CACHE_MAX_ENTRIES = 8

#: Marker on a lazily loaded index record whose derived manifest state has not
#: been refreshed yet.  It never reaches an API response; selected rows are
#: refreshed through ``get_genome_info`` before they are copied out.
_PENDING_SNAPSHOT = "__pending_snapshot__"


def _directory_mtime_ns(path: Path) -> int | None:
    """Cheap change signal for a genome directory.

    Annotation partitions and specificity index directories are published by
    adding/removing/replacing entries in the genome directory, which updates its
    mtime.  Pairing this with the metadata file version lets the list path skip
    the expensive manifest refresh for unchanged genomes while still noticing
    the derived state changes that matter to the response.
    """
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _progress(job, percent: float | None = None, message: str = "", stage: str = "",
              items_processed: int | None = None, items_total: int | None = None):
    """Report progress if job is provided."""
    if job is not None and hasattr(job, "progress"):
        job.progress.update(
            percent=percent, message=message, stage=stage,
            items_processed=items_processed, items_total=items_total,
        )
    if job is not None and hasattr(job, "cancellation_token"):
        job.cancellation_token.check()


def _gc_percent(seq: str) -> float:
    if not seq:
        return 0.0
    seq_u = seq.upper()
    gc = seq_u.count("G") + seq_u.count("C")
    return round(gc / len(seq_u) * 100, 2)


_ANNOTATION_FILENAME_FORMATS = {
    ".bed": "bed",
    ".gtf": "gtf",
    ".gff3": "gff3",
    ".gff": "gff3",
}

# Compression suffixes an annotation filename may carry before its format
# suffix.  ``.bgz``/``.bgzf`` name a BGZF stream (which is also a valid gzip
# stream); ``.gz`` names a plain gzip stream.
_ANNOTATION_COMPRESSION_SUFFIXES = (".bgzf", ".bgz", ".gz")


def _strip_compression_suffix(filename: str) -> str:
    """Remove one trailing compression suffix, case-insensitively."""
    name = str(filename or "")
    lowered = name.lower()
    for suffix in _ANNOTATION_COMPRESSION_SUFFIXES:
        if lowered.endswith(suffix):
            return name[: -len(suffix)]
    return name


def _annotation_format_from_filename(filename: str) -> str | None:
    """Return the parser declared by a recognised annotation suffix.

    ``genes.gff3.bgz`` must resolve to gff3 exactly like ``genes.gff3``; the
    BGZF/gzip suffix is transport, not format.
    """
    name = _strip_compression_suffix(filename)
    return _ANNOTATION_FILENAME_FORMATS.get(Path(name).suffix.lower())


@dataclass(frozen=True)
class _AnnotationSniff:
    """Outcome of peeking an annotation file whose suffix is unknown.

    ``format`` is the parser the first data row calls for, or ``None`` when the
    row fits no supported grammar.  ``line_number``/``column_number`` locate
    that row so the caller can raise a positioned 422.  ``data_lines`` is 0 only
    when the file has no feature rows at all, which the caller treats as an
    empty store instead of a hard failure.
    """

    format: str | None
    line_number: int | None = None
    column_number: int | None = None
    reason: str = ""
    data_lines: int = 0


def _sniff_annotation_format(path: Path) -> _AnnotationSniff:
    """Decide the parser for an unknown-suffix annotation from its content.

    ``annotation_type=auto`` with an unknown suffix (for example
    ``refseq.txt``) must not silently fall back to GFF3: ``parse_gff3`` reads a
    GTF whose attributes are only ``key "value"`` pairs inconsistently and
    ``parse_bed`` never runs at all, so a wrong guess can publish an empty or
    truncated feature store.  This peek decides the parser from the first data
    row so the caller can either parse correctly or fail loudly.

    Criteria (in order):

    * A ``##gff-version`` directive in any header line wins immediately; this
      also covers a header-only GFF3, which has no data row to inspect.
    * A row with at least 9 tab-separated columns is GFF3/GTF.  Columns 4 and 5
      must be integers (both formats agree).  Column 9 is then run through the
      **same shared grammar the parsers and the upload validator use** (F4's
      ``storage/uploads.py`` functions), never a stricter local copy:

      - GFF3 ``key=value;...`` first;
      - then GTF, which deliberately also accepts UCSC-style bare
        ``key value`` and ``key "value"`` tokens and honours ``;`` inside
        quotes.  This ordering is why V10's ``gene_id g1`` row is now GTF
        instead of a 422: rejecting it contradicted ``parse_gtf_attributes``
        and the pre-F6 ``gff3`` fallback, which both parse it;
      - then legacy GFF2 ``tag value``, which ``parse_gff3`` itself falls back
        to for generic ``.gff`` files, so it is reported as ``gff3``.
    * Otherwise 3+ columns with integer columns 2 and 3 are BED.
    * Anything else is undecidable and carries the offending line/column so the
      caller can raise a positioned 422.  ``data_lines`` stays 0 when the file
      has no feature rows at all (empty, comment-only, track/browser-only), which
      the caller treats as an empty store rather than a hard failure.

    The read is line-oriented (no fixed byte cap), so a first data row longer
    than 8 KiB is classified in full instead of being truncated mid-column.
    """
    # Lazy import: the shared attribute grammar lives in ``storage/uploads.py``
    # next to the upload validator.  Importing it here keeps sniffing and
    # parsing on one grammar and avoids a module-level storage<->service edge.
    from ..storage.uploads import (
        parse_gff2_attributes,
        parse_gff3_attributes,
        parse_gtf_attributes,
    )

    try:
        with open(path, encoding="utf-8-sig", errors="replace") as handle:
            for line_number, raw_line in enumerate(handle, start=1):
                line = raw_line.rstrip("\r\n")
                stripped = line.strip()
                if not stripped:
                    continue
                if stripped.startswith("#"):
                    # ``utf-8-sig`` already removed any BOM, so a normal
                    # ``##gff-version 3`` header is matched here.
                    if "gff-version" in stripped.lower():
                        return _AnnotationSniff(format="gff3", line_number=line_number)
                    continue
                if stripped.startswith(("track", "browser")):
                    continue
                return _sniff_first_data_row(
                    line,
                    line_number,
                    parse_gff3_attributes,
                    parse_gtf_attributes,
                    parse_gff2_attributes,
                )
    except OSError:
        return _AnnotationSniff(format=None, reason="file could not be read")
    # No data row at all: empty or comment/header-only.  There is nothing to
    # mis-parse, so the caller stores an empty feature store (F17 policy).
    return _AnnotationSniff(format=None, reason="no feature rows")


def _sniff_first_data_row(
    line: str,
    line_number: int,
    parse_gff3_attributes,
    parse_gtf_attributes,
    parse_gff2_attributes,
) -> _AnnotationSniff:
    """Classify one data row as GFF3, GTF, BED, or undecidable (with position)."""
    fields = line.split("\t")
    if len(fields) >= 9:
        # GFF3/GTF: seqid, source, type, start, end, score, strand, phase, attrs
        try:
            int(fields[3])
            int(fields[4])
        except ValueError:
            return _AnnotationSniff(
                format=None,
                line_number=line_number,
                column_number=4,
                reason="columns 4/5 (start/end) are not integers",
                data_lines=1,
            )
        attributes = fields[8]
        if parse_gff3_attributes(attributes) is not None:
            return _AnnotationSniff(format="gff3", line_number=line_number, data_lines=1)
        # Shared GTF grammar; accepts bare ``key value`` (V10 case) and quoted
        # values, so the sniffer can no longer reject a parseable GTF.
        if parse_gtf_attributes(attributes) is not None:
            return _AnnotationSniff(format="gtf", line_number=line_number, data_lines=1)
        # Legacy GFF2 ``tag value``: ``parse_gff3`` falls back to it, so keep
        # routing these through the gff3 parser.
        if parse_gff2_attributes(attributes) is not None:
            return _AnnotationSniff(format="gff3", line_number=line_number, data_lines=1)
        return _AnnotationSniff(
            format=None,
            line_number=line_number,
            column_number=9,
            reason="column 9 (attributes) is not valid GFF3, GTF, or GFF2",
            data_lines=1,
        )
    if len(fields) >= 3:
        # BED: chrom, chromStart, chromEnd, ...
        try:
            int(fields[1])
            int(fields[2])
        except ValueError:
            return _AnnotationSniff(
                format=None,
                line_number=line_number,
                column_number=2,
                reason="columns 2/3 (chromStart/chromEnd) are not integers",
                data_lines=1,
            )
        return _AnnotationSniff(format="bed", line_number=line_number, data_lines=1)
    return _AnnotationSniff(
        format=None,
        line_number=line_number,
        column_number=1,
        reason=(
            "expected 9 tab-separated GFF/GTF columns or at least 3 BED columns, "
            f"got {len(fields)}"
        ),
        data_lines=1,
    )



def _annotation_values(feature: dict[str, Any], *keys: str) -> set[str]:
    """Return normalized annotation values without assuming GFF or GTF syntax."""
    attrs = feature.get("attributes") or {}
    values = {str(feature.get("feature_id") or ""), str(feature.get("stable_feature_id") or "")}
    for key in keys:
        raw = attrs.get(key)
        if raw:
            values.update(part.strip() for part in str(raw).split(",") if part.strip())
    return {value for value in values if value}


def _annotation_feature_kind(feature: dict[str, Any]) -> str:
    """Classify a record for parent traversal without treating IDs as types."""
    value = str(feature.get("type") or "").strip().lower().replace("-", "_")
    if value == "gene" or value.endswith("_gene"):
        return "gene"
    if value in {"mrna", "transcript"} or "transcript" in value or value.endswith("rna"):
        return "transcript"
    return "part"


def _annotation_identifier_parts(value: Any) -> set[str]:
    """Split only GFF/GTF identifier-list values, preserving non-empty tokens."""
    values = value if isinstance(value, (list, tuple, set)) else [value]
    return {
        token.strip()
        for raw in values
        for token in str(raw or "").split(",")
        if token.strip()
    }


def _annotation_canonical_identifiers(feature: dict[str, Any]) -> set[str]:
    """Return explicit typed IDs that may legitimately be targets of a parent edge."""
    attrs = feature.get("attributes") or {}
    values = _annotation_identifier_parts(attrs.get("ID")) | _annotation_identifier_parts(attrs.get("id"))
    kind = _annotation_feature_kind(feature)
    if kind == "gene":
        values |= _annotation_identifier_parts(attrs.get("gene_id")) | _annotation_identifier_parts(attrs.get("gene"))
    elif kind == "transcript":
        values |= _annotation_identifier_parts(attrs.get("transcript_id")) | _annotation_identifier_parts(attrs.get("transcript"))
    return values or _annotation_identifier_parts(feature.get("feature_id")) | _annotation_identifier_parts(feature.get("stable_feature_id"))


def _annotation_parent_identifiers(feature: dict[str, Any]) -> set[str]:
    """Return declared/fallback parent identifiers, never using protein IDs as edges."""
    attrs = feature.get("attributes") or {}
    parents = _annotation_identifier_parts(attrs.get("Parent")) | _annotation_identifier_parts(attrs.get("parent"))
    if not parents:
        kind = _annotation_feature_kind(feature)
        if kind == "transcript":
            parents |= _annotation_identifier_parts(attrs.get("gene_id")) | _annotation_identifier_parts(attrs.get("gene"))
        elif kind == "part":
            parents |= (
                _annotation_identifier_parts(attrs.get("transcript_id"))
                | _annotation_identifier_parts(attrs.get("transcript"))
                | _annotation_identifier_parts(attrs.get("gene_id"))
                | _annotation_identifier_parts(attrs.get("gene"))
            )
    return parents - _annotation_canonical_identifiers(feature)


def _annotation_expected_parent_kinds(feature: dict[str, Any]) -> set[str]:
    kind = _annotation_feature_kind(feature)
    if kind == "transcript":
        return {"gene"}
    if kind == "part":
        return {"transcript", "gene"}
    return set()


def _annotation_parent_candidate(
    child: dict[str, Any],
    candidates: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Select one type/sequence/boundary-compatible parent or leave ambiguity unresolved."""
    expected_kinds = _annotation_expected_parent_kinds(child)
    if not expected_kinds:
        return None
    child_seqid = str(child.get("seqid") or "")
    compatible = [
        candidate for candidate in candidates
        if _annotation_feature_kind(candidate) in expected_kinds
        and (not child_seqid or str(candidate.get("seqid") or "") == child_seqid)
    ]
    if len(compatible) == 1:
        return compatible[0]
    if len(compatible) <= 1:
        return None
    try:
        child_start, child_end = int(child.get("start", 0)), int(child.get("end", 0))
        containing = [
            candidate for candidate in compatible
            if int(candidate.get("start", 0)) <= child_start
            and int(candidate.get("end", 0)) >= child_end
        ]
    except (TypeError, ValueError):
        containing = []
    return containing[0] if len(containing) == 1 else None


def _annotation_context_feature_key(feature: dict[str, Any]) -> tuple[str, str, int, int, str, tuple[str, ...]]:
    """Provide a coordinate-qualified identity; CDS segments may share an ID."""
    attrs = feature.get("attributes") or {}
    try:
        start, end = int(feature.get("start", 0)), int(feature.get("end", 0))
    except (TypeError, ValueError):
        start, end = 0, 0
    return (
        str(feature.get("seqid") or ""),
        str(feature.get("type") or "").lower(),
        start,
        end,
        str(attrs.get("ID") or feature.get("feature_id") or ""),
        tuple(sorted(_annotation_parent_identifiers(feature))),
    )


def _annotation_ancestor_closure(
    items: list[dict[str, Any]],
    hierarchy_features: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Append unambiguous parent chains for paginated annotation records."""
    by_identifier: dict[str, list[dict[str, Any]]] = {}
    for feature in hierarchy_features:
        for identifier in _annotation_canonical_identifiers(feature):
            by_identifier.setdefault(identifier, []).append(feature)

    output = list(items)
    seen = {_annotation_context_feature_key(feature) for feature in output}
    queue = list(items)
    unresolved: set[str] = set()
    ancestor_count = 0
    while queue:
        child = queue.pop(0)
        for parent_id in _annotation_parent_identifiers(child):
            parent = _annotation_parent_candidate(child, by_identifier.get(parent_id, []))
            if parent is None:
                unresolved.add(parent_id)
                continue
            key = _annotation_context_feature_key(parent)
            if key in seen:
                continue
            seen.add(key)
            output.append(parent)
            queue.append(parent)
            ancestor_count += 1
    return output, ancestor_count, sorted(unresolved)


def _transcript_id(feature: dict[str, Any]) -> str | None:
    attrs = feature.get("attributes") or {}
    return next((str(attrs[key]) for key in ("transcript_id", "transcript", "ID", "Parent") if attrs.get(key)), None)


def _is_mane(feature: dict[str, Any]) -> bool:
    attrs = feature.get("attributes") or {}
    return any("mane" in str(value).lower() for key, value in attrs.items() if key.lower() in {"tag", "mane", "mane_select", "mane_plus_clinical"})


def _select_promoter_feature(features: list[dict[str, Any]], feature_id: str) -> tuple[dict[str, Any] | None, str | None]:
    """Resolve a gene/feature request to MANE, then longest-CDS transcript.

    A unique direct feature remains compatible with legacy annotation IDs. For a
    gene with multiple transcripts, MANE-tagged mRNA wins; otherwise total CDS
    span wins, with source order as the final deterministic tie-breaker.
    """
    direct = [
        feature for feature in features
        if feature_id in _annotation_values(feature, "ID", "Name", "gene_id", "gene", "Parent", "transcript_id", "transcript")
    ]
    if not direct:
        return None, None
    anchors = set().union(*(_annotation_values(feature, "ID", "Name", "gene_id", "gene") for feature in direct))
    transcript_features = [
        feature for feature in features
        if str(feature.get("type", "")).lower() in {"mrna", "transcript"}
        and anchors.intersection(_annotation_values(feature, "Parent", "gene_id", "gene", "ID", "transcript_id"))
    ]
    if not transcript_features:
        selected = direct[0]
        return selected, _transcript_id(selected)

    ranked: list[tuple[bool, int, int, dict[str, Any], str]] = []
    for order, transcript in enumerate(transcript_features):
        transcript_id = _transcript_id(transcript)
        if not transcript_id:
            continue
        cds_parts = [
            feature for feature in features
            if str(feature.get("type", "")).lower() == "cds"
            and transcript_id in _annotation_values(feature, "Parent", "transcript_id", "transcript")
        ]
        cds_length = sum(max(0, int(part.get("end", 0)) - int(part.get("start", 0)) + 1) for part in cds_parts)
        ranked.append((_is_mane(transcript), cds_length, -order, transcript, transcript_id))
    if not ranked:
        selected = direct[0]
        return selected, _transcript_id(selected)
    _mane, _length, _order, transcript, transcript_id = max(ranked, key=lambda item: item[:3])
    cds_parts = [
        feature for feature in features
        if str(feature.get("type", "")).lower() == "cds"
        and transcript_id in _annotation_values(feature, "Parent", "transcript_id", "transcript")
    ]
    if not cds_parts:
        return transcript, transcript_id
    selected = dict(transcript)
    selected["start"] = min(int(part["start"]) for part in cds_parts)
    selected["end"] = max(int(part["end"]) for part in cds_parts)
    return selected, transcript_id


# `type` values that select a source *format* rather than an annotation type.
# They keep their historical meaning; every other value is matched against the
# feature's own `type` string (P2-i).
LEGACY_TYPE_SELECTORS = frozenset({"orf", "bed", "gff", "cds"})


class GenomeService:
    """Handles genome upload, indexing, CDS scanning, and promoter primer design."""

    def __init__(self, upload_repo: UploadRepository | None = None):
        self._uploads = upload_repo or get_upload_repository()
        self._genome_meta: dict[str, dict[str, Any]] = {}  # genome_id -> metadata
        self._genome_meta_versions: dict[str, tuple[int, int] | None] = {}
        self._genome_meta_signatures: dict[str, tuple[Any, ...]] = {}
        self._list_cache: list[dict[str, Any]] | None = None
        self._page_records_cache: tuple[list[dict[str, Any]], dict[str, int]] | None = None
        self._page_records_cache_at: float = 0.0
        self._page_records_cache_ids: tuple[str, ...] | None = None
        self._page_records_versions: dict[str, tuple[int, int] | None] = {}
        self._index_cache: OrderedDict[tuple[str, int, int, int, int], tuple[float, FastaIndex, Path]] = OrderedDict()
        # Test doubles (and older programmatic Settings-like objects) may not
        # expose every field; the documented default applies when absent.
        self._index_cache_ttl_seconds = float(
            getattr(get_settings(), "index_cache_ttl_seconds", 30.0)
        )
        self._index_cache_lock = threading.Lock()
        # Byte-offset window indexes let a coordinate query read only the
        # overlapping features instead of deserializing a whole sequence
        # partition. Parsed indexes are cached in-process (bounded by bytes).
        self._window_index_cache: OrderedDict[
            tuple[str, str, str], tuple[str | None, list[list[int]]]
        ] = OrderedDict()
        self._window_index_cache_bytes = 0
        self._window_index_cache_max_bytes = 64 * 1024 * 1024
        self._window_index_cache_lock = threading.Lock()
        # Serialize cache misses so concurrent first reads of one genome verify
        # the payload once instead of each hashing it independently.
        self._index_cache_load_lock = threading.Lock()
        self._meta_lock = threading.RLock()
        self._feature_partition_lock = threading.Lock()
        self._type_histogram_failures: dict[tuple[str, str, str | None, str | None], float] = {}
        self._type_histogram_failures_lock = threading.Lock()
        self._feature_cache: OrderedDict[tuple[str, str, str], list[dict[str, Any]]] = OrderedDict()
        self._feature_cache_versions: dict[tuple[str, str, str], str | None] = {}
        # Budget: ~200MB for feature caches. A 50k-feature partition is ~43MB;
        # allow several chromosomes/kinds to stay hot without unbounded growth.
        feature_cache_mb = int(getattr(get_settings(), "feature_cache_max_mb", 512))
        self._feature_cache_max_bytes = max(0, feature_cache_mb) * 1024 * 1024
        self._feature_cache_bytes: dict[tuple[str, str, str], int] = {}

    def _canonical_genome_id(self, genome_id: str) -> str:
        """Resolve a legacy identifier once before paths or cache keys are used."""
        resolver = getattr(self._uploads, "resolve_genome_id", None)
        return str(resolver(genome_id) if callable(resolver) else genome_id)

    def _publish_genome_metadata(
        self,
        genome_id: str,
        info: dict[str, Any],
        *,
        preserve_name: bool = False,
    ) -> dict[str, Any]:
        """Atomically persist and publish one canonical metadata snapshot.

        ``preserve_name`` keeps the display name that is on disk right now
        instead of the one carried by ``info``. A long-running index pass reads
        the metadata before it starts building; publishing that snapshot later
        would silently undo a rename that landed in between, so the index pass
        asks for the current name to be preserved.
        """
        genome_id = self._canonical_genome_id(genome_id)
        payload = deepcopy(info)
        payload["genome_id"] = genome_id
        meta_path = self._uploads.get_genome_dir(genome_id) / "genome_meta.json"
        temporary_path = meta_path.with_name(meta_path.name + ".tmp")
        with self._meta_lock:
            if preserve_name and meta_path.exists():
                try:
                    with meta_path.open(encoding="utf-8") as handle:
                        current = json.load(handle)
                except (OSError, ValueError):
                    current = {}
                if current.get("name"):
                    payload["name"] = current["name"]
            with temporary_path.open("w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2)
            temporary_path.replace(meta_path)
            self._genome_meta[genome_id] = deepcopy(payload)
            version = _metadata_file_version(meta_path)
            self._genome_meta_versions[genome_id] = version
            self._genome_meta_signatures[genome_id] = (
                version,
                _directory_mtime_ns(meta_path.parent),
            )
            # Any metadata publication changes the page-visible record and its
            # derived name-conflict counts. Drop both list indexes atomically;
            # clearing only _list_cache leaves a still-fresh page snapshot that
            # can be served after another operation repopulates the id index.
            self._list_cache = None
            self._page_records_cache = None
            self._page_records_cache_at = 0.0
            self._page_records_cache_ids = None
            self._page_records_versions = {}
        return deepcopy(payload)

    # ------------------------------------------------------------------
    # Direct upload (multipart small files)
    # ------------------------------------------------------------------
    def save_direct_upload(self, data: bytes, filename: str, content_type: str | None = None) -> dict[str, Any]:
        """Save a file uploaded via multipart form and return metadata."""
        return self._uploads.save_file(filename, data, content_type)

    def save_direct_stream(
        self,
        stream: BinaryIO,
        filename: str,
        content_type: str | None = None,
        format_hint: str | None = "fasta",
    ) -> dict[str, Any]:
        """Save a multipart FASTA stream without buffering it in memory."""
        return self._uploads.save_stream(filename, stream, content_type, format_hint)

    def save_sequence_as_genome(
        self,
        name: str,
        sequence: str,
        content_type: str = "text/plain",
    ) -> dict[str, Any]:
        """Persist a pasted template as a single-contig FASTA genome.

        The cleaned sequence is wrapped in a one-record FASTA so the existing
        upload/index pipeline treats it exactly like an uploaded file. A
        staged genome_meta.json records the display name so the initial index
        pass persists it instead of falling back to the stored file name.
        Returns the same metadata dict as UploadRepository.save_file
        (file_hash, stored_path, file_size, filename, ...).
        """
        safe_name = str(name or "").strip()
        if not safe_name or any(ch in safe_name for ch in "\r\n\t><"):
            raise ValidationError("Template name must be non-empty, single-line, and free of '>' or '<'")
        cleaned = clean_sequence(sequence)
        if not cleaned:
            raise ValidationError("Sequence is empty or contains no characters")
        invalid = sorted({ch for ch in cleaned if ch not in _IUPAC_DNA})
        if invalid:
            raise ValidationError("Sequence contains non-IUPAC characters: " + ", ".join(invalid))
        # Derive the record id from the sequence (not the display name) so saving
        # the same template twice dedupes to one genome_id; the name lives in metadata.
        sequence_id = hashlib.sha256(cleaned.encode()).hexdigest()[:16]
        fasta_bytes = f">{sequence_id}\n{cleaned}\n".encode()
        result = self._uploads.save_file(f"{safe_name}.fa", fasta_bytes, content_type)

        genome_id = result["file_hash"]
        # Reuse the canonical atomic publisher (holds _meta_lock and refreshes
        # the in-memory cache) so the display name survives the indexing pass.
        self._publish_genome_metadata(genome_id, {"genome_id": genome_id, "name": safe_name})
        return result

    def store_fasta(self, name: str, fasta: str) -> dict[str, Any]:
        """Persist an already-formed FASTA as one genome entry.

        `save_pasted_template` cannot serve a caller that built a multi-record
        FASTA itself: it runs `clean_sequence`, which discards record headers
        and would collapse the file to a single sequence. The entry id is the
        file's content hash, so writing the same bytes twice reuses the entry.
        """
        safe_name = str(name or "").strip()
        if not safe_name or any(ch in safe_name for ch in "\r\n\t><"):
            raise ValidationError("Template name must be non-empty, single-line, and free of '>' or '<'")
        body = str(fasta or "").strip()
        if not body.startswith(">"):
            raise ValidationError("A FASTA must start with '>'")
        records = [block for block in body.split(">") if block.strip()]
        if not records:
            raise ValidationError("A FASTA must contain at least one record")
        for record in records:
            if not record.splitlines()[0].strip():
                raise ValidationError("Every FASTA record needs a header line")
        result = self._uploads.save_file(f"{safe_name}.fa", body.encode() + b"\n", "text/x-fasta")
        genome_id = result["file_hash"]
        # The bytes and the metadata have to appear together. `list_genomes`
        # only reports directories carrying `genome_meta.json`, so a directory
        # left behind by a failed publish is invisible in the library while
        # still occupying disk, and every retry after a transient error adds
        # another one. Content addressing means an identical re-save resolves to
        # a directory that already holds an entry, so only a directory this call
        # actually created is rolled back — deleting a pre-existing one would
        # destroy data another genome still points at.
        if result.get("created_directory"):
            try:
                self._publish_genome_metadata(genome_id, {"genome_id": genome_id, "name": safe_name})
            except Exception:
                try:
                    self._uploads.storage.delete_genome(genome_id)
                except OSError:
                    logger.exception("Could not roll back the unpublished genome directory %s", genome_id)
                raise
        else:
            # The payload was already stored; re-publishing only refreshes the
            # name on an existing entry.
            self._publish_genome_metadata(genome_id, {"genome_id": genome_id, "name": safe_name})
        return {"genome_id": genome_id, "name": safe_name, "record_count": len(records)}

    def write_upload_chunk(self, upload_id: str, chunk_index: int, data: bytes, expected_sha256: str | None = None) -> dict[str, Any]:
        return self._uploads.write_chunk(upload_id, chunk_index, data, expected_sha256)

    def write_upload_chunk_file(
        self, upload_id: str, chunk_index: int, staged_path: Path, expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        """Publish a request-staged chunk without an in-memory body copy."""
        return self._uploads.write_chunk_file(upload_id, chunk_index, staged_path, expected_sha256)

    def init_upload(self, filename: str, file_size: int) -> dict[str, Any]:
        """Initialize a chunked upload session."""
        return self._uploads.init_upload(filename, file_size)

    def complete_upload(self, upload_id: str) -> dict[str, Any]:
        """Finalize a chunked upload and return file metadata."""
        return self._uploads.complete_upload(upload_id)

    def install_builtin_resource(self, resource_id: str, job=None) -> dict[str, Any]:
        """Copy, index, and attach the annotation for a bundled reference.

        FASTA bytes are streamed through content-addressed upload storage.
        Bundled annotations are deliberately small demo files; user-supplied
        large annotations continue to use the chunked upload endpoint.
        """
        resource = get_builtin_resource(resource_id)
        _progress(job, percent=0, message="Installing bundled reference...", stage="resource")
        with resource["fasta_path"].open("rb") as fasta_handle:
            upload = self.save_direct_stream(fasta_handle, resource["fasta"], "text/plain")
        # The install job's metadata only names the packaged resource, so the
        # executor cannot auto-register a genome reference.  Hold it explicitly
        # for the whole publish window: a DELETE during install must be refused
        # rather than removing the half-written genome.
        with get_genome_reference_registry().reference(
            upload["file_hash"], "genome_resource_install", job_id=getattr(job, "job_id", None)
        ):
            info = self.index_uploaded_genome(
                upload["file_hash"],
                filename=upload["filename"],
                stored_path=upload["stored_path"],
                job=job,
            )
            info.update({
                "resource_id": resource_id,
                "resource_version": resource.get("version"),
                "resource_source": resource.get("source"),
                "is_demo_resource": bool(resource.get("is_demo")),
            })
            info = self._publish_genome_metadata(upload["file_hash"], info)
            annotation = None
            annotation_path = resource.get("annotation_path")
            if annotation_path is not None:
                annotation = self.add_annotation(
                    upload["file_hash"],
                    annotation_path.read_bytes(),
                    resource["annotation"],
                    resource.get("annotation_format", "auto"),
                )
                info = self.get_genome_info(upload["file_hash"])
        _progress(job, percent=100, message="Bundled reference ready", stage="resource")
        return {"genome_id": upload["file_hash"], "genome": info, "annotation": annotation}

    # ------------------------------------------------------------------
    # Genome indexing
    # ------------------------------------------------------------------
    def _prepare_specificity_indexes(self, file_hash: str, job=None) -> dict[str, dict[str, Any]]:
        """Prepare the BLAST scoring index; Bowtie evidence builds on demand."""
        from .blast_service import BlastService

        service_specs = {
            "blast": (BlastService, "NCBI BLAST+", "prepare_genome_database"),
        }
        prepared: dict[str, dict[str, Any]] = {
            "bowtie": {"status": "not_prepared", "engine": "Bowtie 1"},
        }
        progress_steps = {"blast": (78, 95)}
        for key, (service_class, label, prepare_method) in service_specs.items():
            start, end = progress_steps[key]
            _progress(job, percent=start, message=f"Preparing {label} index...", stage="specificity_index")
            try:
                service = service_class(upload_repo=self._uploads)
                availability = service.availability()
                if not availability.get("available"):
                    prepared[key] = {
                        "status": "unavailable",
                        "engine": label,
                        "error": availability.get("error") or f"{label} is unavailable.",
                    }
                    continue
                prepared[key] = getattr(service, prepare_method)(file_hash)
                _progress(job, percent=end, message=f"{label} index ready", stage="specificity_index")
            except Exception as exc:
                logger.warning("Could not prepare %s index for %s: %s", key, file_hash, exc)
                prepared[key] = {
                    "status": "error",
                    "engine": label,
                    "error": str(exc),
                }
        _progress(job, percent=96, message="BLAST index preparation finished", stage="specificity_index")
        return prepared

    def index_genome(self, file_hash: str, job=None) -> dict[str, Any]:
        """Index an uploaded FASTA file."""
        file_hash = self._canonical_genome_id(file_hash)
        fasta_path = self._uploads.get_path(file_hash)
        if fasta_path is None:
            raise NotFoundError("Uploaded file", file_hash)

        genome_dir = self._uploads.get_genome_dir(file_hash)
        index_path = genome_dir / "fasta_index.json"
        meta_path = genome_dir / "genome_meta.json"

        def on_progress(pct: float, msg: str):
            _progress(job, percent=pct, message=msg, stage="indexing")

        _progress(job, percent=0, message="Starting FASTA indexing...", stage="indexing")
        settings = get_settings()
        index, index_meta = index_fasta_with_backend(
            fasta_path,
            backend=settings.fasta_indexer,
            samtools_bin=settings.samtools_bin,
            seqkit_bin=settings.seqkit_bin,
            sidecar_path=genome_dir / "fasta_index.fai",
            progress_callback=on_progress,
        )

        save_index(index, index_path)
        self._remember_validated_index(file_hash, index, index_path, fasta_path)
        specificity_indexes = self._prepare_specificity_indexes(file_hash, job=job)

        # Compute GC% for the whole genome - sample first 1MB of each sequence
        total_gc = 0
        total_acgt = 0
        for sid in index.seqids()[:20]:
            entry = index.get_entry(sid)
            if entry is None:
                continue
            sample_len = min(entry.length, 100_000)
            if sample_len > 0:
                s = read_sequence(fasta_path, entry, start=0, end=sample_len)
                su = s.upper()
                total_gc += su.count("G") + su.count("C")
                total_acgt += sum(1 for b in su if b in "ACGT")

        gc_percent = round(total_gc / total_acgt * 100, 2) if total_acgt > 0 else 0.0

        existing_info: dict[str, Any] = {}
        if meta_path.exists():
            try:
                with open(meta_path) as f:
                    existing_info = json.load(f)
            except (OSError, ValueError):
                existing_info = {}
        info = {
            **existing_info,
            "genome_id": file_hash,
            "name": existing_info.get("name") or fasta_path.name,
            "file_size": fasta_path.stat().st_size,
            "sequence_count": index.sequence_count,
            "total_length": index.total_length,
            "gc_percent": gc_percent,
            "indexed": True,
            "has_gff": bool(existing_info.get("has_gff", False)),
            "has_bed": bool(existing_info.get("has_bed", False)),
            "has_fai": bool((genome_dir / "fasta_index.fai").exists()),
            "index_backend": index_meta.get("backend", "python"),
            "index_format": index_meta.get("format", "json"),
            "index_tool": index_meta.get("tool", index_meta.get("backend", "python")),
            "index_tool_version": index_meta.get("tool_version"),
            "index_fallback_reason": index_meta.get("fallback_reason"),
            "seqids": index.seqids(),
            "features_count": 0,
            "specificity_indexes": specificity_indexes,
        }

        # Feature counts are persisted in metadata; never deserialize a large sidecar here.
        info["features_count"] = int(existing_info.get("features_count", 0) or 0)

        # The name read at the start of this pass may be stale: a rename that
        # landed while the index was building must survive the publish.
        info = self._publish_genome_metadata(file_hash, info, preserve_name=True)
        _progress(job, percent=100, message=f"Indexed {index.sequence_count} sequences", stage="indexing")
        return info

    # Alias for the route
    def index_uploaded_genome(self, file_hash: str, filename: str = "", stored_path: str = "", job=None) -> dict[str, Any]:
        """Backwards-compatible alias for index_genome."""
        return self.index_genome(file_hash, job=job)

    def _refresh_specificity_indexes(
        self, genome_id: str, info: dict[str, Any], *, detach: bool = True
    ) -> dict[str, Any]:
        """Reconcile index manifests without mutating cached metadata.

        ``index_status`` only reads the small manifest/sidecar set.  Tool
        discovery is intentionally excluded: ``availability`` may spawn a
        version command and belongs to index preparation, not an ordinary GET.
        ``detach=False`` lets an internal caller that already owns a private
        top-level dict skip the nested deep copy; the helper only replaces
        top-level keys, never mutates shared nested values.
        """
        result = deepcopy(info) if detach else dict(info)
        if not result.get("indexed"):
            return result

        genome_id = self._canonical_genome_id(genome_id)
        from .blast_service import BlastService
        from .bowtie_service import BowtieService

        persisted = result.get("specificity_indexes") or {}
        service_specs = {
            "bowtie": (BowtieService, "Bowtie 1"),
            "blast": (BlastService, "NCBI BLAST+"),
        }
        refreshed: dict[str, dict[str, Any]] = {}
        for key, (service_class, engine) in service_specs.items():
            previous = dict(persisted.get(key) or {})
            try:
                current = service_class(upload_repo=self._uploads).index_status(genome_id)
                refreshed[key] = {**previous, **current, "engine": engine}
            except Exception as exc:
                logger.warning("Could not refresh %s index state for %s: %s", engine, genome_id, exc)
                refreshed[key] = {
                    **previous,
                    "status": "error",
                    "engine": engine,
                    "error": str(exc),
                }

        result["specificity_indexes"] = refreshed
        return result

    def _refresh_annotation_feature_count(
        self, genome_id: str, info: dict[str, Any], *, detach: bool = True
    ) -> dict[str, Any]:
        """Refresh aggregate and per-format counts from lightweight manifests.

        The returned mapping is detached from the cache when ``detach`` is true,
        so concurrent readers can never observe a partially refreshed nested
        annotation structure; an internal caller that owns a private top-level
        dict may pass ``detach=False`` (the helper never mutates nested values).
        """
        result = deepcopy(info) if detach else dict(info)
        genome_id = self._canonical_genome_id(genome_id)
        # Read-only: a metadata refresh must not materialize the directory.
        genome_dir = self._uploads.genome_dir(genome_id)
        # A missing/corrupt manifest cannot prove that an attached annotation
        # vanished. Preserve its last persisted count and refresh only kinds whose
        # lightweight manifest can actually be read.
        persisted_counts = result.get("annotation_feature_counts") or {}
        counts: dict[str, int] = {
            kind: int(value)
            for kind, value in persisted_counts.items()
            if kind in {"gff", "bed", "repeat"} and isinstance(value, int) and not isinstance(value, bool) and value >= 0
        }
        # One directory listing per genome beats three separate manifest stats:
        # on a cold 10,000-row library that is 30,000 -> 10,000 filesystem calls
        # for the common case of genomes without attached annotations.
        try:
            directory_names = set(os.listdir(genome_dir))
        except OSError:
            directory_names = set()
        found_manifest = False
        for kind in ("gff", "bed", "repeat"):
            if f"{kind}_features_by_seqid" not in directory_names:
                continue
            count = partition_feature_count(genome_dir / f"{kind}_features_by_seqid")
            if count is None:
                continue
            found_manifest = True
            counts[kind] = count
            result[f"has_{kind}"] = True
        if found_manifest:
            result["annotation_feature_counts"] = counts
            result["features_count"] = sum(counts.values())
        return result

    def _refresh_metadata_snapshot(
        self, genome_id: str, info: dict[str, Any], *, detach: bool = True
    ) -> dict[str, Any]:
        """Return a fully refreshed metadata response (detached by default)."""
        refreshed = self._refresh_annotation_feature_count(genome_id, info, detach=detach)
        return self._refresh_specificity_indexes(genome_id, refreshed, detach=detach)

    def get_genome_info(self, genome_id: str, *, copy: bool = True) -> dict[str, Any]:
        """Return fresh genome metadata, refreshing derived fields when needed.

        ``copy=False`` is an internal fast path for list building: the returned
        top-level dict is still a new object, but nested values may be shared
        with the cache, so callers must treat them as read-only.  The API layer
        materialises Pydantic models from the result and never exposes it.
        """
        genome_id = self._canonical_genome_id(genome_id)
        # Read-only: an unknown id must 404 without leaving an empty directory.
        genome_dir = self._uploads.genome_dir(genome_id)
        meta_path = genome_dir / "genome_meta.json"
        disk_version = _metadata_file_version(meta_path)
        signature = (disk_version, _directory_mtime_ns(genome_dir))
        with self._meta_lock:
            cached = self._genome_meta.get(genome_id)
            cache_is_current = (
                cached is not None
                and self._genome_meta_versions.get(genome_id) == disk_version
                and self._genome_meta_signatures.get(genome_id) == signature
            )
            base_info = deepcopy(cached) if cache_is_current and copy else (dict(cached) if cache_is_current else None)

        if cache_is_current and base_info is not None:
            # The cached snapshot was refreshed for this exact on-disk
            # signature, so a second full manifest refresh would repeat the
            # expensive work for nothing.
            return base_info

        if base_info is None:
            if meta_path.exists():
                with meta_path.open(encoding="utf-8") as handle:
                    base_info = json.load(handle)
                # Disk directory is authoritative for canonical identity, even
                # for metadata written by older client versions.
                base_info["genome_id"] = genome_id
                base_info.setdefault("features_count", 0)
                base_info.setdefault("gc_percent", 0.0)
                base_info.setdefault("specificity_indexes", {})
                base_info.setdefault("annotation_filenames", {})
                base_info.setdefault("annotation_feature_counts", {})
                with self._meta_lock:
                    # A delete may remove the metadata between the version read
                    # and this write. Caching a ``None`` version would make every
                    # later call compare ``None == None`` and serve metadata for a
                    # genome that no longer exists, so only a readable, still
                    # present metadata file may enter the cache.
                    if disk_version is not None and meta_path.exists():
                        self._genome_meta[genome_id] = deepcopy(base_info)
                        self._genome_meta_versions[genome_id] = disk_version
                        self._genome_meta_signatures[genome_id] = signature
            else:
                fasta_path = self._uploads.get_path(genome_id)
                if fasta_path is None:
                    raise NotFoundError("Genome", genome_id)
                return {
                    "genome_id": genome_id,
                    "name": fasta_path.name,
                    "file_size": fasta_path.stat().st_size,
                    "sequence_count": 0,
                    "total_length": 0,
                    "gc_percent": 0.0,
                    "indexed": False,
                    "has_gff": False,
                    "has_bed": False,
                    "features_count": 0,
                    "annotation_filenames": {},
                    "annotation_feature_counts": {},
                    "specificity_indexes": {},
                }

        # Manifest refreshes are deliberately lightweight and do not resolve
        # executables. Holding the metadata lock across them publishes one whole
        # snapshot and prevents a concurrent rename/annotation write from being
        # overwritten by an older copy.
        with self._meta_lock:
            cached_current = self._genome_meta.get(genome_id)
            # Each refresh helper only replaces top-level keys, so a shallow copy
            # is enough to keep the cached nested values read-only. The single
            # nested deep copy happens once when the snapshot is published.
            current = dict(cached_current) if cached_current is not None else dict(base_info)
            published = self._refresh_metadata_snapshot(genome_id, current, detach=False)
            published["genome_id"] = genome_id
            # Same delete-window guard as above: publishing a refreshed snapshot
            # into the cache is only safe when the on-disk version was readable.
            # ``published`` was built by this call from a private metadata dict,
            # so the cache can own it directly; returned rows only ever share
            # nested values with the cache through the documented read-only
            # internal path, exactly like the hot-cache branch above.
            if disk_version is not None:
                self._genome_meta[genome_id] = published
                self._genome_meta_versions[genome_id] = disk_version
                self._genome_meta_signatures[genome_id] = signature
        return deepcopy(published) if copy else dict(published)

    def _genome_records(self) -> list[dict[str, Any]]:
        """Return sorted metadata snapshots (no copies) plus refresh their cache.

        ``_genome_meta`` stores snapshots already refreshed for their exact
        on-disk signature (metadata version + genome directory mtime).  A cached
        row therefore needs only two ``os.stat`` calls to be proven current;
        stale rows go through ``get_genome_info`` which refreshes the cache.  The
        returned dicts are shared with the cache and must be treated as
        read-only; :meth:`list_genomes_page` copies only the rows it returns.
        """
        with self._meta_lock:
            cached_items = list(self._list_cache or [])

        genome_ids: list[str] = []
        for item in cached_items:
            if isinstance(item, dict):
                genome_id = str(item.get("genome_id") or "")
            else:
                genome_id = str(item or "")
            if genome_id:
                genome_ids.append(genome_id)

        storage = getattr(self._uploads, "storage", None)
        uploads_root_path = getattr(storage, "uploads_dir", None)
        if not genome_ids and uploads_root_path is not None and uploads_root_path.exists():
            for hash_prefix_dir in uploads_root_path.iterdir():
                if not hash_prefix_dir.is_dir():
                    continue
                for hash_dir in hash_prefix_dir.iterdir():
                    if (hash_dir / "genome_meta.json").exists():
                        genome_ids.append(hash_dir.name)

        uploads_root = str(uploads_root_path) if uploads_root_path is not None else None
        with self._meta_lock:
            cached_meta = dict(self._genome_meta)
            cached_versions = dict(self._genome_meta_versions)
            cached_signatures = dict(self._genome_meta_signatures)

        records: list[dict[str, Any]] = []
        for genome_id in dict.fromkeys(genome_ids):
            record: dict[str, Any] | None = None
            if uploads_root is not None:
                try:
                    directory = os.path.join(uploads_root, genome_id[:2], genome_id)
                    meta_stat = os.stat(os.path.join(directory, "genome_meta.json"))
                    dir_stat = os.stat(directory)
                    version = (meta_stat.st_mtime_ns, meta_stat.st_size)
                    signature = (version, dir_stat.st_mtime_ns)
                    cached = cached_meta.get(genome_id)
                    if (
                        cached is not None
                        and cached_versions.get(genome_id) == version
                        and cached_signatures.get(genome_id) == signature
                    ):
                        record = cached
                except OSError:
                    pass
            if record is None:
                try:
                    record = self.get_genome_info(genome_id, copy=False)
                except (OSError, ValueError, NotFoundError):
                    logger.warning("Skipping unreadable genome metadata for %s", genome_id)
                    continue
            records.append(record)

        records.sort(key=lambda genome: str(genome.get("name") or ""))
        with self._meta_lock:
            self._list_cache = [str(genome.get("genome_id") or "") for genome in records]
        return records

    def _scan_genome_ids(self) -> list[str]:
        """Return the ordered ids the list cache should expose."""
        with self._meta_lock:
            cached_items = list(self._list_cache or [])
        genome_ids: list[str] = []
        for item in cached_items:
            if isinstance(item, dict):
                genome_id = str(item.get("genome_id") or "")
            else:
                genome_id = str(item or "")
            if genome_id:
                genome_ids.append(genome_id)
        if genome_ids:
            return list(dict.fromkeys(genome_ids))
        return self._scan_uploads_ids()

    def _scan_uploads_ids(self) -> list[str]:
        """Scan the uploads directories for genome ids with metadata.

        Uses ``os.scandir`` (no pathlib allocation per row) because the TTL
        rebuild touches every genome once; the directory entry type check avoids
        an extra stat for non-directories.
        """
        storage = getattr(self._uploads, "storage", None)
        uploads_root_path = getattr(storage, "uploads_dir", None)
        if uploads_root_path is None:
            return []
        genome_ids: list[str] = []
        try:
            prefixes = list(os.scandir(uploads_root_path))
        except OSError:
            return []
        for prefix in prefixes:
            try:
                if not prefix.is_dir():
                    continue
                entries = list(os.scandir(prefix.path))
            except OSError:
                continue
            for entry in entries:
                if not entry.is_dir():
                    continue
                if os.path.exists(os.path.join(entry.path, "genome_meta.json")):
                    genome_ids.append(entry.name)
        return genome_ids

    def _read_index_metadata(self, genome_id: str, uploads_root: str) -> dict[str, Any] | None:
        """Read only the cheap metadata fields needed to sort/filter the library.

        The derived manifest state (feature partitions, specificity directories)
        is deliberately *not* refreshed here: on a cold process that refresh is
        the dominant cost of the first page, and only the rows actually returned
        need it.  The caller marks the record as pending.
        """
        meta_path = os.path.join(uploads_root, genome_id[:2], genome_id, "genome_meta.json")
        try:
            with open(meta_path, encoding="utf-8") as handle:
                record = json.load(handle)
        except (OSError, ValueError):
            return None
        if not isinstance(record, dict):
            return None
        record["genome_id"] = genome_id
        record[_PENDING_SNAPSHOT] = True
        return record

    def _lazy_genome_records(self) -> list[dict[str, Any]]:
        """Build the ordered library index without refreshing every row's manifests.

        A cold first page needs every row's name to sort/filter, but the expensive
        per-row derived refresh is only required for the page that is returned.
        Rows already present in ``_genome_meta`` are reused when their metadata
        file version matches; everything else is a cheap ``genome_meta.json`` read
        flagged with :data:`_PENDING_SNAPSHOT` and refreshed on selection.
        """
        genome_ids = self._scan_genome_ids()
        storage = getattr(self._uploads, "storage", None)
        uploads_root_path = getattr(storage, "uploads_dir", None)
        uploads_root = str(uploads_root_path) if uploads_root_path is not None else None
        with self._meta_lock:
            cached_meta = dict(self._genome_meta)
            cached_versions = dict(self._genome_meta_versions)

        records: list[dict[str, Any]] = []
        versions: dict[str, tuple[int, int] | None] = {}
        for genome_id in genome_ids:
            record: dict[str, Any] | None = None
            version: tuple[int, int] | None = None
            if uploads_root is not None:
                try:
                    meta_stat = os.stat(os.path.join(uploads_root, genome_id[:2], genome_id, "genome_meta.json"))
                    version = (meta_stat.st_mtime_ns, meta_stat.st_size)
                    cached = cached_meta.get(genome_id)
                    if cached is not None and cached_versions.get(genome_id) == version:
                        record = cached
                except OSError:
                    record = None
                if record is None:
                    record = self._read_index_metadata(genome_id, uploads_root)
            if record is None:
                try:
                    record = self.get_genome_info(genome_id, copy=False)
                except (OSError, ValueError, NotFoundError):
                    logger.warning("Skipping unreadable genome metadata for %s", genome_id)
                    continue
            records.append(record)
            versions[genome_id] = version

        records.sort(key=lambda genome: str(genome.get("name") or ""))
        with self._meta_lock:
            self._list_cache = [str(genome.get("genome_id") or "") for genome in records]
            self._page_records_versions = versions
        return records

    @staticmethod
    def _name_conflict_counts(records: list[dict[str, Any]]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for record in records:
            name = str(record.get("name") or "")
            counts[name] = counts.get(name, 0) + 1
        return counts

    @staticmethod
    def _is_reference_entry(entry: dict[str, Any]) -> bool:
        return bool(entry.get("resource_id") or entry.get("is_demo_resource"))

    def _refresh_page_records(self, previous_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Revalidate the previous page index instead of re-reading every metadata file.

        On TTL expiry most rows are unchanged, so a single metadata-file stat per
        genome is enough to keep them; only new/changed rows are read again.  A
        full directory scan is included so external additions/removals are
        noticed on the same cadence as the TTL, not just on a service mutation.
        """
        storage = getattr(self._uploads, "storage", None)
        uploads_root_path = getattr(storage, "uploads_dir", None)
        uploads_root = str(uploads_root_path) if uploads_root_path is not None else None
        if uploads_root is not None:
            raw_ids = self._scan_uploads_ids()
        else:
            raw_ids = [str(r.get("genome_id") or "") for r in previous_records]
        with self._meta_lock:
            versions = dict(self._page_records_versions)
        by_id = {str(record.get("genome_id") or ""): record for record in previous_records}

        records: list[dict[str, Any]] = []
        new_versions: dict[str, tuple[int, int] | None] = {}
        for genome_id in raw_ids:
            version: tuple[int, int] | None = None
            if uploads_root is not None:
                try:
                    meta_stat = os.stat(os.path.join(uploads_root, genome_id[:2], genome_id, "genome_meta.json"))
                    version = (meta_stat.st_mtime_ns, meta_stat.st_size)
                except OSError:
                    version = None
            previous = by_id.get(genome_id)
            if previous is not None and version is not None and versions.get(genome_id) == version:
                records.append(previous)
                new_versions[genome_id] = version
                continue
            record = self._read_index_metadata(genome_id, uploads_root) if version is not None else None
            if record is None:
                try:
                    record = self.get_genome_info(genome_id, copy=False)
                except (OSError, ValueError, NotFoundError):
                    logger.warning("Skipping unreadable genome metadata for %s", genome_id)
                    continue
            records.append(record)
            new_versions[genome_id] = version

        records.sort(key=lambda genome: str(genome.get("name") or ""))
        with self._meta_lock:
            self._list_cache = [str(genome.get("genome_id") or "") for genome in records]
            self._page_records_versions = new_versions
        return records

    def _cached_genome_records(self) -> tuple[list[dict[str, Any]], dict[str, int]]:
        """Return the fresh record index, reusing it for a short TTL.

        The expensive part of a page request is proving every row's cache is
        current (two ``os.stat`` calls per genome).  Service mutations drop
        ``_list_cache``, which invalidates this snapshot immediately; a direct
        on-disk edit can lag by up to ``_PAGE_RECORDS_TTL_SECONDS``.  Full-list
        callers (``list_genomes``) keep the eager path.
        """
        ids_snapshot = tuple(self._list_cache or ())
        with self._meta_lock:
            cache = self._page_records_cache
            cached_at = self._page_records_cache_at
            cached_ids = self._page_records_cache_ids
        if (
            cache is not None
            and ids_snapshot
            and cached_ids == ids_snapshot
            and (time.monotonic() - cached_at) < _PAGE_RECORDS_TTL_SECONDS
        ):
            return cache
        with self._meta_lock:
            has_cached_records = self._page_records_cache is not None
        if has_cached_records and ids_snapshot:
            with self._meta_lock:
                previous = list(self._page_records_cache[0]) if self._page_records_cache else []
            records = self._refresh_page_records(previous)
        else:
            records = self._lazy_genome_records()
        conflicts = self._name_conflict_counts(records)
        with self._meta_lock:
            self._page_records_cache = (records, conflicts)
            self._page_records_cache_at = time.monotonic()
            self._page_records_cache_ids = tuple(self._list_cache or ())
        return records, conflicts

    def _filter_records(
        self,
        records: list[dict[str, Any]],
        *,
        query: str | None,
        source: str | None,
    ) -> list[dict[str, Any]]:
        needle = (query or "").strip().casefold()
        source_mode = (source or "all").strip().lower()
        filtered: list[dict[str, Any]] = []
        for entry in records:
            if source_mode == "reference" and not self._is_reference_entry(entry):
                continue
            if source_mode == "upload" and self._is_reference_entry(entry):
                continue
            if needle:
                haystack = [entry.get("name"), entry.get("filename")]
                haystack.extend((entry.get("annotation_filenames") or {}).keys())
                if not any(needle in str(value or "").casefold() for value in haystack):
                    continue
            filtered.append(entry)
        return filtered

    #: Fields the template selectors actually consume.  The summary view exists
    #: so design pages with a 10,000-row library do not pay the manifest refresh
    #: and multi-megabyte payload of the full metadata list.
    _SUMMARY_FIELDS = (
        "genome_id",
        "name",
        "indexed",
        "sequence_count",
        "seqids",
        "has_gff",
        "has_bed",
        "has_fai",
        "has_repeat",
        "fai_filename",
        "resource_id",
        "is_demo_resource",
        "status",
    )

    def list_genomes_summary_page(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
        query: str | None = None,
        source: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Return lightweight selector rows without any per-row manifest refresh.

        The stored metadata already carries the fields template selectors use
        (name, indexed flag, sequence ids, annotation/FAI markers).  Derived
        manifest state (feature partitions, specificity directories) is
        deliberately not reconciled here: callers that display it use the full
        list/page views, while selectors only need to know what exists.
        """
        records, conflicts = self._cached_genome_records()
        filtered = self._filter_records(records, query=query, source=source)
        total = len(filtered)
        if limit is None:
            selected = filtered[offset:] if offset else filtered
        else:
            selected = filtered[offset:offset + limit]
        rows: list[dict[str, Any]] = []
        for record in selected:
            row = {key: record[key] for key in self._SUMMARY_FIELDS if key in record}
            row["seqids"] = list(record.get("seqids") or [])
            # Stable booleans for selectors even when older metadata omitted them.
            row["has_gff"] = bool(record.get("has_gff", False))
            row["has_bed"] = bool(record.get("has_bed", False))
            row["has_fai"] = bool(record.get("has_fai", False))
            name = str(record.get("name") or "")
            count = conflicts.get(name, 1)
            row["name_conflict_count"] = count
            row["name_conflict"] = count > 1
            rows.append(row)
        return rows, total

    def _page_rows(
        self,
        records: list[dict[str, Any]],
        conflict_counts: dict[str, int],
        *,
        limit: int | None,
        offset: int,
        query: str | None,
        source: str | None,
    ) -> tuple[list[dict[str, Any]], int]:
        filtered = self._filter_records(records, query=query, source=source)
        total = len(filtered)
        if limit is None:
            selected = filtered[offset:] if offset else filtered
        else:
            selected = filtered[offset:offset + limit]
        rows: list[dict[str, Any]] = []
        for record in selected:
            if record.get(_PENDING_SNAPSHOT):
                # Only the returned page pays the per-row manifest refresh, and
                # the refreshed snapshot replaces the pending one in the cached
                # record list so later pages within the TTL reuse it instead of
                # re-reading a disk edit that arrived after the snapshot.
                genome_id = str(record.get("genome_id") or "")
                try:
                    refreshed = self.get_genome_info(genome_id, copy=False)
                except (OSError, ValueError, NotFoundError):
                    logger.warning("Skipping unreadable genome metadata for %s", genome_id)
                    continue
                for position, candidate in enumerate(records):
                    if candidate is record:
                        records[position] = refreshed
                        break
                record = refreshed
            entry = dict(record)
            entry.pop(_PENDING_SNAPSHOT, None)
            name = str(entry.get("name") or "")
            count = conflict_counts.get(name, 1)
            entry["name_conflict_count"] = count
            entry["name_conflict"] = count > 1
            rows.append(entry)
        return rows, total

    def list_genomes_page(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
        query: str | None = None,
        source: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Return one page of the library plus the filtered total.

        Only the requested rows are copied, and the fresh record index is reused
        for a short TTL (invalidated by every service mutation), so a 50-row API
        page neither copies nor re-stats the whole library on every request.
        Name-conflict markers are still computed over the whole library.
        """
        records, conflicts = self._cached_genome_records()
        return self._page_rows(
            records, conflicts, limit=limit, offset=offset, query=query, source=source
        )

    def list_genomes(self) -> list[dict[str, Any]]:
        """Return the full library, eagerly refreshed, sorted by name."""
        records = self._genome_records()
        conflicts = self._name_conflict_counts(records)
        rows, _total = self._page_rows(
            records, conflicts, limit=None, offset=0, query=None, source=None
        )
        return rows

    @staticmethod
    def _mark_name_conflicts(genomes: list[dict[str, Any]]) -> None:
        """Annotate each entry with how many entries share its display name.

        Entries are content-addressed, so two of them carrying the same name
        cost nothing on disk and nothing in a design that referenced a
        genome_id. What they cost is legibility: the library would show two
        rows that read identically, each with its own delete button, and the
        wrong click destroys a run's output irrecoverably.

        Nothing is rejected and nothing is renamed here. A duplicate name is
        often what the user meant — one entry per optimisation run under one
        family name — so the service reports the collision and leaves the
        naming decision where it belongs.
        """
        counts: dict[str, int] = {}
        for genome in genomes:
            name = str(genome.get("name") or "")
            counts[name] = counts.get(name, 0) + 1
        for genome in genomes:
            total = counts.get(str(genome.get("name") or ""), 1)
            genome["name_conflict_count"] = total
            genome["name_conflict"] = total > 1

    def _remember_validated_index(
        self, genome_id: str, index: FastaIndex, index_path: Path, fasta_path: Path
    ) -> None:
        """Cache an index this process just built, so its first read skips re-hashing.

        ``index_genome`` has just streamed the payload and written the index, so a
        fresh process-local entry is already validated.  The stat identity still
        guards later reads against a re-index/replacement.
        """
        try:
            index_stat = index_path.stat()
            fasta_stat = fasta_path.stat()
        except OSError:
            return
        key = (
            genome_id,
            index_stat.st_mtime_ns,
            index_stat.st_size,
            fasta_stat.st_size,
            fasta_stat.st_mtime_ns,
        )
        if self._index_cache_ttl_seconds <= 0:
            return
        with self._index_cache_lock:
            self._index_cache[key] = (time.monotonic(), index, fasta_path)
            self._index_cache.move_to_end(key)
            while len(self._index_cache) > _INDEX_CACHE_MAX_ENTRIES:
                self._index_cache.popitem(last=False)

    def _load_index(self, genome_id: str) -> tuple[FastaIndex, Path]:
        """Load FASTA index for a genome, raising if not indexed."""
        genome_id = self._canonical_genome_id(genome_id)
        fasta_path = self._uploads.get_path(genome_id)
        if fasta_path is None:
            raise NotFoundError("Genome", genome_id)
        genome_dir = self._uploads.genome_dir(genome_id)
        index_path = genome_dir / "fasta_index.json"
        if not index_path.exists():
            raise ValidationError(
                f"Genome {genome_id} has not been indexed. Upload and index first."
            )
        try:
            index_stat = index_path.stat()
            fasta_stat = fasta_path.stat()
        except OSError as exc:
            raise ValidationError(
                f"Genome {genome_id} has not been indexed. Upload and index first."
            ) from exc
        cache_key = (
            genome_id,
            index_stat.st_mtime_ns,
            index_stat.st_size,
            fasta_stat.st_size,
            fasta_stat.st_mtime_ns,
        )
        now = time.monotonic()
        with self._index_cache_lock:
            cached = self._index_cache.get(cache_key)
            if cached is not None and now - cached[0] < self._index_cache_ttl_seconds:
                self._index_cache.move_to_end(cache_key)
                return cached[1], cached[2]
        with self._index_cache_load_lock:
            with self._index_cache_lock:
                cached = self._index_cache.get(cache_key)
                if cached is not None and time.monotonic() - cached[0] < self._index_cache_ttl_seconds:
                    self._index_cache.move_to_end(cache_key)
                    return cached[1], cached[2]
            index = load_index(index_path, fasta_path)
            if not index_source_matches(index, fasta_path):
                raise ValidationError(
                    f"Genome {genome_id} FASTA changed after indexing. Re-index the genome before reading coordinates."
                )
            if self._index_cache_ttl_seconds > 0:
                with self._index_cache_lock:
                    self._index_cache[cache_key] = (time.monotonic(), index, fasta_path)
                    self._index_cache.move_to_end(cache_key)
                    while len(self._index_cache) > _INDEX_CACHE_MAX_ENTRIES:
                        self._index_cache.popitem(last=False)
        return index, fasta_path

    def _feature_partition_dir(self, genome_id: str, kind: str) -> Path:
        genome_id = self._canonical_genome_id(genome_id)
        return self._uploads.genome_dir(genome_id) / f"{kind}_features_by_seqid"

    # ------------------------------------------------------------------
    # Feature type catalog (P2-h)
    # ------------------------------------------------------------------
    def _type_histogram_failure_key(
        self, genome_id: str, kind: str, seqid: str | None, partition_dir: Path
    ) -> tuple[str, str, str | None, str | None]:
        generation = load_partition_manifest(partition_dir).get("generation")
        return (genome_id, kind, seqid, str(generation) if generation else None)

    def _type_histogram_recently_failed(self, key: tuple[str, str, str | None, str | None]) -> bool:
        with self._type_histogram_failures_lock:
            failed_at = self._type_histogram_failures.get(key)
        return failed_at is not None and time.monotonic() - failed_at < _TYPE_HISTOGRAM_RETRY_SECONDS

    def _remember_type_histogram_failure(self, key: tuple[str, str, str | None, str | None]) -> None:
        now = time.monotonic()
        with self._type_histogram_failures_lock:
            self._type_histogram_failures[key] = now
            if len(self._type_histogram_failures) > 32:
                oldest = next(iter(self._type_histogram_failures), None)
                if oldest is not None:
                    self._type_histogram_failures.pop(oldest, None)

    def get_feature_types(
        self,
        genome_id: str,
        seqid: str | None = None,
        annotation_track: str | None = None,
    ) -> dict[str, Any]:
        """Which annotation types this genome carries, and how many of each.

        The counts cover the whole ``seqid``/``track`` selection, never a window
        total, and they come from the per-seqid partition manifest the
        publication pass already wrote. No annotation record is read here, so a
        client may poll this while moving around the genome. A store written
        before the histogram existed reports ``available: false`` and asks for
        an explicit rebuild instead of scanning the annotation to invent numbers.
        """
        genome_id = self._canonical_genome_id(genome_id)
        info = self.get_genome_info(genome_id)
        track = str(annotation_track or "reference").strip().lower()
        if track == "te":
            track = "repeat"
        if track not in {"reference", "repeat"}:
            raise ValidationError("Annotation track must be reference or repeat.")
        # Same kinds the feature query reads for this track, so the catalog can
        # never promise a type the query would not return.
        kinds = ("gff", "bed", "cds") if track == "reference" else ("repeat",)
        genome_dir = self._uploads.genome_dir(genome_id)
        counts: dict[str, int] = {}
        revisions: list[str] = []
        available = True
        rebuild_required = False
        for kind in kinds:
            partition_dir = self._feature_partition_dir(genome_id, kind)
            manifest = load_partition_manifest(partition_dir)
            if not manifest:
                # No manifest is only a problem when records exist without a
                # partition store to count them from.
                if (genome_dir / f"{kind}_features.json").exists():
                    available = False
                    rebuild_required = True
                continue
            per_seqid = manifest.get("type_counts")
            if not isinstance(per_seqid, dict):
                # Legacy store: build the histogram once from its partitions
                # instead of reporting the type filter as permanently unavailable.
                histogram = load_type_histogram(partition_dir, seqid)
                failure_key = self._type_histogram_failure_key(genome_id, kind, seqid, partition_dir)
                if (
                    histogram is None
                    and partition_feature_count(partition_dir) is not None
                    and not self._type_histogram_recently_failed(failure_key)
                ):
                    lock_path = genome_dir / ".annotation-write.lock"
                    with _interprocess_annotation_lock(lock_path):
                        histogram = load_type_histogram(partition_dir, seqid)
                        if histogram is None:
                            try:
                                histogram = build_type_histogram(partition_dir, seqid)
                            except (OSError, ValueError, TypeError):
                                histogram = None
                            if histogram is None:
                                self._remember_type_histogram_failure(failure_key)
                per_seqid = (histogram or {}).get("type_counts")
            if not isinstance(per_seqid, dict):
                available = False
                rebuild_required = True
                continue
            generation = manifest.get("generation")
            if isinstance(generation, str) and generation:
                revisions.append(f"{kind}:{generation}")
            for stored_seqid, per_type in per_seqid.items():
                if seqid and stored_seqid != seqid:
                    continue
                if not isinstance(per_type, dict):
                    available = False
                    rebuild_required = True
                    continue
                for feature_type, raw_count in per_type.items():
                    try:
                        value = int(raw_count)
                    except (TypeError, ValueError):
                        continue
                    counts[str(feature_type)] = counts.get(str(feature_type), 0) + value
        types = [
            {"type": feature_type, "count": value}
            for feature_type, value in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        ]
        note = "" if available else (
            "This annotation store predates the type catalog; re-publish the annotation file "
            "(attach it again) to rebuild the counts."
        )
        return {
            "genome_id": genome_id,
            "genome_name": info.get("name"),
            "track": track,
            "seqid": seqid,
            # Derived from the partition generation, which changes on every
            # republication: clients can treat it as the catalog's own identity.
            "annotation_revision": ";".join(sorted(revisions)) or None,
            "types": types,
            "total": sum(row["count"] for row in types),
            "available": available,
            "rebuild_required": rebuild_required,
            "note": note,
        }

    def _window_index_entries(
        self, genome_id: str, kind: str, seqid: str, partition_dir: Path
    ) -> list[list[int]] | None:
        """Parsed byte-offset index for one partition, cached by store generation."""
        generation = partition_store_generation(partition_dir)
        key = (genome_id, kind, seqid)
        with self._window_index_cache_lock:
            cached = self._window_index_cache.get(key)
            if cached is not None and cached[0] == generation:
                self._window_index_cache.move_to_end(key)
                return cached[1]
        entries = load_window_index(partition_dir, seqid)
        if entries is None:
            return None
        approx_bytes = len(entries) * 160
        with self._window_index_cache_lock:
            previous = self._window_index_cache.pop(key, None)
            if previous is not None:
                self._window_index_cache_bytes -= len(previous[1]) * 160
            self._window_index_cache[key] = (generation, entries)
            self._window_index_cache_bytes += approx_bytes
            while (
                self._window_index_cache_bytes > self._window_index_cache_max_bytes
                and len(self._window_index_cache) > 1
            ):
                _, evicted = self._window_index_cache.popitem(last=False)
                self._window_index_cache_bytes -= len(evicted[1]) * 160
        return entries

    def _load_feature_window(
        self, genome_id: str, kind: str, seqid: str, start: int, end: int
    ) -> list[dict[str, Any]] | None:
        """Windowed read through the byte-offset index; None falls back to full partition."""
        genome_id = self._canonical_genome_id(genome_id)
        genome_dir = self._uploads.genome_dir(genome_id)
        if not genome_dir.is_dir():
            return None
        partition_dir = self._feature_partition_dir(genome_id, kind)
        if not partition_manifest_exists(partition_dir):
            return None
        lock_path = genome_dir / ".annotation-write.lock"
        index_path = window_index_path(partition_dir, seqid)
        with _interprocess_annotation_lock(lock_path, shared=True):
            if not index_path.exists():
                # Need the writer lock to publish the index; retry outside the read lock.
                pass
            else:
                entries = self._window_index_entries(genome_id, kind, seqid, partition_dir)
                if entries is not None:
                    try:
                        return read_window_features(partition_dir, seqid, entries, start, end)
                    except (OSError, ValueError):
                        return None
        with _interprocess_annotation_lock(lock_path):
            if not index_path.exists():
                try:
                    build_window_index_from_partition(partition_dir, seqid)
                except (OSError, ValueError):
                    return None
            entries = self._window_index_entries(genome_id, kind, seqid, partition_dir)
            if entries is None:
                return None
            try:
                return read_window_features(partition_dir, seqid, entries, start, end)
            except (OSError, ValueError):
                return None

    def _load_partitioned_features(self, genome_id: str, kind: str, seqid: str) -> list[dict[str, Any]] | None:
        """Read a stable generation, upgrading to a writer lock for legacy migration."""
        genome_id = self._canonical_genome_id(genome_id)
        genome_dir = self._uploads.genome_dir(genome_id)
        if not genome_dir.is_dir():
            # Nothing on disk: there is no store to lock and nothing to load.
            # The lock file itself would materialize the directory, so a read
            # must bail out before taking it.
            return None
        lock_path = genome_dir / ".annotation-write.lock"
        partition_dir = self._feature_partition_dir(genome_id, kind)
        with _interprocess_annotation_lock(lock_path, shared=True):
            if partition_manifest_exists(partition_dir):
                return self._load_partitioned_features_locked(genome_id, kind, seqid)
        with _interprocess_annotation_lock(lock_path):
            return self._load_partitioned_features_locked(genome_id, kind, seqid)

    def _load_partitioned_features_locked(self, genome_id: str, kind: str, seqid: str) -> list[dict[str, Any]] | None:
        """Load one sequence while the caller holds a stable store lock."""
        genome_id = self._canonical_genome_id(genome_id)
        genome_dir = self._uploads.genome_dir(genome_id)
        source_path = genome_dir / f"{kind}_features.json"
        partition_dir = self._feature_partition_dir(genome_id, kind)
        key = (genome_id, kind, seqid)
        with self._feature_partition_lock:
            generation = partition_store_generation(partition_dir)
            if key in self._feature_cache and self._feature_cache_versions.get(key) == generation:
                self._feature_cache.move_to_end(key)
                return self._feature_cache[key]
            self._drop_feature_cache_entry(key)
            if not partition_manifest_exists(partition_dir):
                if not source_path.exists():
                    return []
                try:
                    build_feature_partitions_from_json(partition_dir, source_path)
                except Exception:
                    logger.exception("Failed to migrate %s feature store for %s", kind, genome_id)
                    return None
                generation = partition_store_generation(partition_dir)
            features = load_feature_partition(partition_dir, seqid)
            entry_bytes = self._estimate_feature_list_bytes(features)
            if entry_bytes > self._feature_cache_max_bytes:
                # C06: an entry larger than the whole budget is returned
                # read-through and never made resident. It must not occupy a
                # cache slot or distort the byte accounting.
                self._drop_feature_cache_entry(key)
                return features
            self._feature_cache[key] = features
            self._feature_cache_versions[key] = generation
            self._feature_cache_bytes[key] = entry_bytes
            self._feature_cache.move_to_end(key)
            total_bytes = sum(self._feature_cache_bytes.values())
            while total_bytes > self._feature_cache_max_bytes and len(self._feature_cache) > 1:
                evicted_key, _ = self._feature_cache.popitem(last=False)
                evicted_bytes = self._feature_cache_bytes.get(evicted_key, 0)
                self._drop_feature_cache_entry(evicted_key)
                total_bytes -= evicted_bytes
            return features

    def _drop_feature_cache_entry(self, key: tuple[str, str, str]) -> None:
        """C1: remove one cache entry from all three bookkeeping tables in one
        place so value/generation/byte sets can never diverge."""
        self._feature_cache.pop(key, None)
        self._feature_cache_versions.pop(key, None)
        self._feature_cache_bytes.pop(key, None)

    @staticmethod
    def _estimate_feature_list_bytes(features: list[dict[str, Any]]) -> int:
        """C1/C06: approximate resident bytes for a cached feature partition.

        Bounded two-level walk (feature dict, its direct values, and one nested
        level for attributes): string contents and shared objects are not
        double-counted. This is a stable accounting number for the cache
        budget only — it is neither a process RSS bound nor a tracemalloc
        peak. Called once per insert, never on cache hits.
        """
        total = sys.getsizeof(features)
        for feature in features:
            total += sys.getsizeof(feature)
            for key, value in feature.items():
                total += sys.getsizeof(key)
                if isinstance(value, dict):
                    total += sys.getsizeof(value)
                    for nested_key, nested_value in value.items():
                        total += sys.getsizeof(nested_key) + sys.getsizeof(nested_value)
                elif isinstance(value, (list, tuple)):
                    total += sys.getsizeof(value)
                    for item in value:
                        if isinstance(item, str):
                            total += sys.getsizeof(item)
                else:
                    total += sys.getsizeof(value)
        return total

    def _load_feature_file(self, genome_id: str, kind: str, seqid: str | None = None) -> list[dict[str, Any]] | None:
        genome_id = self._canonical_genome_id(genome_id)
        genome_dir = self._uploads.genome_dir(genome_id)
        path = genome_dir / f"{kind}_features.json"
        if seqid:
            partitioned = self._load_partitioned_features(genome_id, kind, seqid)
            if partitioned is not None:
                return partitioned
        if not path.exists():
            return []
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
        return data.get("features", [])

    def _load_cds_features(self, genome_id: str, seqid: str | None = None) -> list[dict[str, Any]]:
        return self._load_feature_file(genome_id, "cds", seqid) or []

    def rename_genome(self, genome_id: str, name: str) -> dict[str, Any]:
        """Update the display name without changing content-addressed storage."""
        genome_id = self._canonical_genome_id(genome_id)
        clean_name = name.strip()
        if not clean_name or len(clean_name) > 200:
            raise ValidationError("Genome name must contain 1-200 characters.")
        info = self.get_genome_info(genome_id)
        info = {**info, "name": clean_name}
        return self._publish_genome_metadata(genome_id, info)

    def delete_genome(self, genome_id: str) -> dict[str, Any]:
        """Delete a genome payload plus indexes, annotations, and metadata.

        The payload goes first and the metadata afterwards, so a background job
        still reading those bytes would break. The reader-reference window makes
        that a refused request (409, with the blocking job ids) rather than a
        half-deleted genome; the check and the deletion share one exclusive
        window so a reader cannot slip in between them.
        """
        genome_id = self._canonical_genome_id(genome_id)
        with get_genome_reference_registry().begin_delete(genome_id):
            self.get_genome_info(genome_id)
            deleted = self._uploads.delete_genome(genome_id)
            if not deleted:
                raise NotFoundError("Genome", genome_id)
            with self._meta_lock:
                self._genome_meta.pop(genome_id, None)
                self._genome_meta_versions.pop(genome_id, None)
                self._list_cache = None
            with self._index_cache_lock:
                for key in [key for key in self._index_cache if key[0] == genome_id]:
                    self._index_cache.pop(key, None)
        return {"genome_id": genome_id, "deleted": True}

    @staticmethod
    def _validate_fai_lines(lines) -> int:
        """Validate decoded FAI lines without retaining the complete file."""
        records = 0
        for line_number, line in enumerate(lines, 1):
            if not line.strip():
                continue
            fields = line.split("\t")
            if len(fields) < 5 or not fields[0].strip():
                raise ValidationError(f"Invalid FAI file at line {line_number}: expected 5 tab-separated columns.")
            try:
                length, offset, line_bases, line_bytes = (int(value) for value in fields[1:5])
            except ValueError as exc:
                raise ValidationError(f"Invalid FAI file at line {line_number}: numeric columns are required.") from exc
            if min(length, offset, line_bases, line_bytes) < 0 or line_bases <= 0 or line_bytes < line_bases:
                raise ValidationError(f"Invalid FAI file at line {line_number}: invalid sequence offsets or line widths.")
            records += 1
        if records == 0:
            raise ValidationError("FAI file contains no index records.")
        return records

    @classmethod
    def validate_fai(cls, data: bytes) -> int:
        """Validate FAI bytes without mutating genome state and return record count."""
        if not data:
            raise ValidationError("FAI file is empty.")
        try:
            return cls._validate_fai_lines(data.decode("utf-8").splitlines())
        except UnicodeDecodeError as exc:
            raise ValidationError("FAI file must be valid UTF-8 text.") from exc

    @classmethod
    def validate_fai_stream(cls, stream: BinaryIO) -> int:
        """Validate a seekable FAI upload incrementally and restore its cursor."""
        original_position = stream.tell()
        max_size = get_settings().max_upload_size
        try:
            stream.seek(0, 2)
            if stream.tell() > max_size:
                raise FileTooLargeError(stream.tell(), max_size)
            stream.seek(0)
            text = io.TextIOWrapper(stream, encoding="utf-8", newline=None)
            try:
                return cls._validate_fai_lines(text)
            finally:
                # TextIOWrapper otherwise closes the UploadFile backing stream.
                text.detach()
        except UnicodeDecodeError as exc:
            raise ValidationError("FAI file must be valid UTF-8 text.") from exc
        finally:
            stream.seek(original_position)

    def add_fai(self, genome_id: str, data: bytes, filename: str) -> dict[str, Any]:
        """Compatibility wrapper for bounded in-memory FAI callers."""
        return self.add_fai_stream(genome_id, io.BytesIO(data), filename)

    def add_fai_stream(self, genome_id: str, stream: BinaryIO, filename: str) -> dict[str, Any]:
        """Validate and atomically store a streamed samtools FASTA index."""
        genome_id = self._canonical_genome_id(genome_id)
        from ..storage.uploads import _sanitize_filename

        records = self.validate_fai_stream(stream)
        # Same delete mutual exclusion as annotation writes: the FAI file and the
        # metadata publish must not race a genome deletion.
        with get_genome_reference_registry().reference(genome_id, "fai_write"):
            info = self.get_genome_info(genome_id)
            genome_dir = self._uploads.get_genome_dir(genome_id)
            safe_filename = _sanitize_filename(filename or "reference.fai")
            if not safe_filename.lower().endswith(".fai"):
                safe_filename += ".fai"
            fai_path = genome_dir / safe_filename
            staged_path: Path | None = None
            original_position = stream.tell()
            copied = 0
            max_size = get_settings().max_upload_size
            try:
                stream.seek(0)
                with tempfile.NamedTemporaryFile(
                    mode="wb", dir=genome_dir, prefix=f".{safe_filename}.", delete=False,
                ) as staged:
                    staged_path = Path(staged.name)
                    while chunk := stream.read(1024 * 1024):
                        copied += len(chunk)
                        if copied > max_size:
                            raise FileTooLargeError(copied, max_size)
                        staged.write(chunk)
                staged_path.replace(fai_path)
                staged_path = None
            finally:
                stream.seek(original_position)
                if staged_path is not None:
                    staged_path.unlink(missing_ok=True)
            info = {
                **info,
                "has_fai": True,
                "fai_filename": safe_filename,
                "fai_size": copied,
                "fai_records": records,
            }
            self._publish_genome_metadata(genome_id, info)
            return {"genome_id": genome_id, "filename": safe_filename, "size": copied, "records": records}

    # ------------------------------------------------------------------
    # Annotation support (GFF/BED)
    # ------------------------------------------------------------------
    def add_annotation(
        self,
        genome_id: str,
        data: bytes,
        filename: str,
        fmt: str = "auto",
        role: str = "reference",
    ):
        """Compatibility wrapper for adding a bounded in-memory annotation."""
        from io import BytesIO

        return self.add_annotation_stream(genome_id, BytesIO(data), filename, fmt=fmt, role=role)

    def add_annotation_stream(
        self,
        genome_id: str,
        stream: BinaryIO,
        filename: str,
        fmt: str = "auto",
        role: str = "reference",
    ) -> dict[str, Any]:
        """Serialize and stream one reference or repeat annotation update."""
        canonical_id = self._canonical_genome_id(genome_id)
        # Hold the reader reference for the whole validate/write/publish window:
        # a concurrent DELETE must be refused (409) instead of removing the
        # genome directory while this request is still streaming into it.
        with get_genome_reference_registry().reference(canonical_id, "annotation_write"):
            # Resolve existence before any write-side path helper runs: get_genome_dir
            # would create the directory, turning an unknown id into an empty
            # "genome" whose only file is the annotation written next. A genome with
            # neither metadata nor a biological payload must 404 here, before a lock
            # file or staging file exists.
            self.get_genome_info(canonical_id)
            genome_dir = self._uploads.get_genome_dir(canonical_id)
            with _interprocess_annotation_lock(genome_dir / ".annotation-write.lock"):
                return self._add_annotation_stream_unlocked(canonical_id, stream, filename, fmt, role)

    def _add_annotation_stream_unlocked(
        self,
        genome_id: str,
        stream: BinaryIO,
        filename: str,
        fmt: str = "auto",
        role: str = "reference",
    ) -> dict[str, Any]:
        """Stream an annotation into an isolated store while publication is locked."""
        from ..storage.uploads import _sanitize_filename

        genome_id = self._canonical_genome_id(genome_id)
        genome_dir = self._uploads.get_genome_dir(genome_id)
        annotation_role = str(role or "reference").strip().lower()
        if annotation_role == "te":
            annotation_role = "repeat"
        if annotation_role not in {"reference", "repeat"}:
            raise ValidationError("Annotation role must be reference or repeat.")

        requested_format = str(fmt or "auto").strip().lower()
        if requested_format not in {"auto", "gff", "gff3", "gtf", "bed"}:
            raise ValidationError("Annotation type must be auto, gff, gff3, gtf, or bed.")
        parser_format = "gff3" if requested_format == "gff" else requested_format
        safe_filename = _sanitize_filename(filename)
        stored_filename = safe_filename if annotation_role == "reference" else f"repeat-{safe_filename}"
        ann_path = genome_dir / stored_filename
        # Annotation input and feature-store construction are disk-streamed;
        # do not apply the in-memory sequence/batch parser limit here.
        size_limit = get_settings().max_upload_size
        total = 0
        try:
            stream.seek(0)
        except (AttributeError, OSError):
            pass
        upload_temp: Path | None = None
        parse_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=genome_dir, prefix=f".{stored_filename}.", suffix=".upload", delete=False,
            ) as handle:
                upload_temp = Path(handle.name)
                while chunk := stream.read(1024 * 1024):
                    total += len(chunk)
                    if total > size_limit:
                        raise FileTooLargeError(total, size_limit)
                    handle.write(chunk)

            parse_path = upload_temp
            if safe_filename.lower().endswith(_ANNOTATION_COMPRESSION_SUFFIXES):
                # BGZF is a valid multi-member gzip stream, so gzip.open reads
                # .bgz/.bgzf annotations exactly like .gz ones.
                expanded_size = 0
                with tempfile.NamedTemporaryFile(
                    mode="wb", dir=genome_dir, prefix=f".{stored_filename}.", suffix=".expanded", delete=False,
                ) as target:
                    parse_path = Path(target.name)
                    with gzip.open(upload_temp, "rb") as source:
                        while chunk := source.read(1024 * 1024):
                            expanded_size += len(chunk)
                            if expanded_size > size_limit:
                                raise FileTooLargeError(expanded_size, size_limit)
                            target.write(chunk)
        except (OSError, EOFError) as exc:
            if upload_temp is not None:
                upload_temp.unlink(missing_ok=True)
            if parse_path is not None and parse_path != upload_temp:
                parse_path.unlink(missing_ok=True)
            raise ValidationError("Failed to decompress annotation gzip stream.") from exc
        except Exception:
            if upload_temp is not None:
                upload_temp.unlink(missing_ok=True)
            if parse_path is not None and parse_path != upload_temp:
                parse_path.unlink(missing_ok=True)
            raise

        assert upload_temp is not None and parse_path is not None
        format_filename = _strip_compression_suffix(safe_filename)
        annotation_format_warnings: list[str] = []
        format_inferred = False
        if requested_format != "auto":
            annotation_format = parser_format
        else:
            annotation_format = _annotation_format_from_filename(format_filename)
            if annotation_format is None:
                sniff = _sniff_annotation_format(parse_path)
                if sniff.format is None and sniff.data_lines == 0:
                    # F17 empty-set policy (200 + feature_count=0 + warning).
                    # A file with zero data rows — empty, comment-only, or a
                    # header-only GFF3 without a version directive — has nothing
                    # that could be mis-parsed, and ``gff_parser._finish_parse``
                    # only escalates ``parsed == 0 and data_lines > 0``.  Known
                    # suffixes already return an empty store here, so rejecting
                    # only the unknown-suffix path would make the outcome depend
                    # on the filename.  Every parser yields zero features for
                    # zero rows, so defaulting to ``gff3`` mis-reads nothing;
                    # ``format_inferred`` stays True so the warning is surfaced.
                    annotation_format = "gff3"
                    format_inferred = True
                    annotation_format_warnings.append(
                        f"{safe_filename} contains no annotation feature rows; "
                        f"storing an empty {annotation_format} feature store"
                    )
                elif sniff.format is None:
                    upload_temp.unlink(missing_ok=True)
                    if parse_path != upload_temp:
                        parse_path.unlink(missing_ok=True)
                    raise ValidationError(
                        f"Could not determine annotation format for {safe_filename}: "
                        f"line {sniff.line_number}, column {sniff.column_number} is not valid "
                        f"GFF3/GTF/BED ({sniff.reason}); "
                        "pass annotation_type=gff3, gtf, or bed explicitly."
                    )
                else:
                    annotation_format = sniff.format
                    format_inferred = True
                    annotation_format_warnings.append(
                        f"annotation format inferred from content as {annotation_format} "
                        f"for {safe_filename}"
                    )
        ann_type = "repeat" if annotation_role == "repeat" else ("bed" if annotation_format == "bed" else "gff")
        ann_json = genome_dir / f"{ann_type}_features.json"
        partition_dir = genome_dir / f"{ann_type}_features_by_seqid"
        try:
            with self._feature_partition_lock:
                manifest = write_feature_store(
                    partition_dir,
                    ann_json,
                    iter_annotation_file(parse_path, format_hint=annotation_format),
                )
                for key in list(self._feature_cache):
                    if key[0] == genome_id and key[1] == ann_type:
                        # C1: unified removal clears value, generation, and
                        # byte accounting together.
                        self._drop_feature_cache_entry(key)
        except Exception as exc:
            upload_temp.unlink(missing_ok=True)
            if parse_path != upload_temp:
                parse_path.unlink(missing_ok=True)
            logger.exception("Failed to index %s annotation for %s", ann_type, genome_id)
            raise ValidationError(f"Failed to parse annotation: {exc}") from exc

        upload_temp.replace(ann_path)
        if parse_path != upload_temp:
            parse_path.unlink(missing_ok=True)
        feature_count = int(manifest.get("feature_count", 0))
        info = self.get_genome_info(genome_id)
        filenames = dict(info.get("annotation_filenames") or {})
        counts = dict(info.get("annotation_feature_counts") or {})
        formats = dict(info.get("annotation_formats") or {})
        inferred_formats = dict(info.get("annotation_format_inferred") or {})
        warnings_by_kind = dict(info.get("annotation_warnings") or {})
        filenames[ann_type] = safe_filename
        counts[ann_type] = feature_count
        formats[ann_type] = annotation_format
        inferred_formats[ann_type] = format_inferred
        warnings_by_kind[ann_type] = annotation_format_warnings
        info = {
            **info,
            f"has_{ann_type}": True,
            # Retained solely for older clients; repeat uploads must not replace it.
            "annotation_filename": info.get("annotation_filename") if annotation_role == "repeat" else safe_filename,
            "annotation_filenames": filenames,
            "annotation_feature_counts": counts,
            "annotation_formats": formats,
            "annotation_format_inferred": inferred_formats,
            "annotation_warnings": warnings_by_kind,
            "features_count": sum(counts.values()),
        }
        info = self._refresh_annotation_feature_count(genome_id, info)
        self._publish_genome_metadata(genome_id, info)
        result: dict[str, Any] = {
            "feature_count": feature_count,
            "type": ann_type,
            "format": annotation_format,
            "role": annotation_role,
        }
        # Additive-only: the marker is present exactly when the parser was
        # inferred, so existing explicit-format clients keep the frozen shape.
        if format_inferred:
            result["format_inferred"] = True
            result["warnings"] = list(annotation_format_warnings)
        return result

    def _load_annotation_features(
        self,
        genome_id: str,
        feature_type: str | None = None,
        seqid: str | None = None,
        region_start: int | None = None,
        region_end: int | None = None,
        annotation_track: str | None = None,
    ) -> list[dict[str, Any]]:
        """Materialize labelled records for hierarchy and promoter callers."""
        return [self._enrich_feature(feature, provenance)
                for feature, provenance in self._iter_annotation_features(
                    genome_id, feature_type, seqid, region_start, region_end, annotation_track,
                )]

    def _iter_annotation_features(
        self,
        genome_id: str,
        feature_type: str | None = None,
        seqid: str | None = None,
        region_start: int | None = None,
        region_end: int | None = None,
        annotation_track: str | None = None,
    ):
        """Yield raw records with request-local provenance, without copying them."""
        genome_id = self._canonical_genome_id(genome_id)
        ft_lower = feature_type.lower() if feature_type else None
        track_lower = str(annotation_track or "").strip().lower() or None
        if track_lower == "te":
            track_lower = "repeat"
        if track_lower not in {None, "reference", "repeat"}:
            raise ValidationError("Annotation track must be reference or repeat.")
        if track_lower == "repeat":
            kinds = ("repeat",)
        elif ft_lower == "orf":
            kinds = ("cds",)
        elif ft_lower == "bed":
            kinds = ("bed",)
        elif ft_lower == "gff":
            kinds = ("gff",)
        elif ft_lower == "cds":
            kinds = ("gff", "cds")
        else:
            kinds = ("gff", "bed", "cds") if track_lower == "reference" else ("gff", "bed", "repeat", "cds")

        for kind in kinds:
            loaded = None
            if seqid and region_start is not None and region_end is not None:
                loaded = self._load_feature_window(genome_id, kind, seqid, region_start, region_end)
            if loaded is None:
                loaded = self._load_feature_file(genome_id, kind, seqid)
            if not loaded:
                continue
            annotation_format = kind if kind in ("gff", "bed") else None
            annotation_track_name = "repeat" if kind == "repeat" else ("reference" if kind in {"gff", "bed"} else "derived")
            for feature in loaded:
                if seqid and feature.get("seqid") != seqid:
                    continue
                try:
                    f_start = int(feature.get("start", 0))
                    f_end = int(feature.get("end", 0))
                except (TypeError, ValueError):
                    continue
                if region_start is not None and region_end is not None and (f_end < region_start or f_start > region_end):
                    continue
                if ft_lower == "orf" and feature.get("source") != "orf":
                    continue
                if ft_lower == "cds" and not (
                    str(feature.get("type", "")).lower() == "cds" or feature.get("source") == "orf"
                ):
                    continue
                # Preserve legacy format selectors and case-insensitive type matching.
                if ft_lower and ft_lower not in LEGACY_TYPE_SELECTORS and (
                    str(feature.get("type", "")).strip().lower() != ft_lower.strip()
                ):
                    continue
                yield feature, (annotation_track_name, annotation_format)

    @staticmethod
    def _enrich_feature(feature: dict[str, Any], provenance: tuple[str, str | None]) -> dict[str, Any]:
        """Attach annotation provenance to one record that is about to be returned."""
        track_name, annotation_format = provenance
        enriched = {**feature, "annotation_track": track_name}
        if annotation_format:
            enriched["annotation_format"] = annotation_format
        return enriched

    def _iter_unscoped_repeat_features(self, genome_id: str):
        """Yield repeat features without materializing a whole-genome JSON payload."""
        genome_dir = self._uploads.genome_dir(self._canonical_genome_id(genome_id))
        source_path = genome_dir / "repeat_features.json"
        if not source_path.exists():
            return
        yield from iter_feature_store(self._feature_partition_dir(genome_id, "repeat"), source_path)

    # ------------------------------------------------------------------
    # Feature query (paginated)
    # ------------------------------------------------------------------
    def get_features(
        self,
        genome_id: str,
        feature_type: str | None = None,
        seqid: str | None = None,
        search: str | None = None,
        min_length: int | None = None,
        max_length: int | None = None,
        offset: int = 0,
        limit: int = 50,
        page: int | None = None,
        page_size: int | None = None,
        strand: str | None = None,
        region_start: int | None = None,
        region_end: int | None = None,
        include_ancestors: bool = False,
        annotation_track: str | None = None,
        **_,
    ) -> dict[str, Any]:
        """Get paginated features (CDS/ORF/GFF/BED) for a genome."""
        genome_id = self._canonical_genome_id(genome_id)
        # Support page/page_size aliases
        if page is not None and page > 0:
            offset = (page - 1) * (page_size or limit)
        if page_size is not None:
            limit = page_size
        if (region_start is None) != (region_end is None):
            raise ValidationError("region_start and region_end must be provided together")
        if region_start is not None and (region_start < 1 or region_end < region_start):
            raise ValidationError("Invalid feature region bounds")

        normalized_track = str(annotation_track or "").strip().lower()
        stream_repeat_page = seqid is None and feature_type is None and normalized_track in {"repeat", "te"} and not include_ancestors
        features = ((feature, ("repeat", None)) for feature in self._iter_unscoped_repeat_features(genome_id)) if stream_repeat_page else self._iter_annotation_features(
            genome_id, feature_type, seqid, region_start, region_end, annotation_track,
        )
        # Scoped repeat tracks retain their historical coordinate sort. Other
        # paths count every match but keep only the page, in source order.
        sort_repeat_page = not stream_repeat_page and normalized_track in {"repeat", "te"}
        selected = []
        total = 0
        search_lower = str(search).lower() if search else None
        for f, provenance in features:
            if seqid and f.get("seqid") != seqid:
                continue
            if strand and f.get("strand") != strand:
                continue
            f_start = int(f.get("start", 0))
            f_end = int(f.get("end", 0))
            # The same 1-based closed overlap the reference iterator applies.
            # The unscoped repeat page streams past that iterator, so without it
            # a requested window returned every chromosome's records. Reusing
            # the coordinates already parsed above keeps the two paths on one
            # rule and adds no second conversion.
            if region_start is not None and region_end is not None and (f_end < region_start or f_start > region_end):
                continue
            f_len = f_end - f_start + 1
            # length_nt may be present for ORFs
            f_len_nt = int(f.get("length_nt", f_len))
            f_len = f_len_nt or f_len
            if min_length is not None and f_len < int(min_length):
                continue
            if max_length is not None and f_len > int(max_length):
                continue
            if search_lower:
                searchable = " ".join([
                    str(f.get("feature_id", "")),
                    str(f.get("seqid", "")),
                    str(f.get("source", "")),
                    json.dumps(f.get("attributes", {})),
                ]).lower()
                if search_lower not in searchable:
                    continue
            if sort_repeat_page or offset <= total < offset + limit:
                selected.append((f, provenance))
            total += 1

        if sort_repeat_page:
            selected.sort(key=lambda record: (
                str(record[0].get("seqid", "")),
                int(record[0].get("start", 0)),
                int(record[0].get("end", 0)),
                str(record[0].get("feature_id", "")),
            ))
            selected = selected[offset:offset + limit]
        items = [self._enrich_feature(feature, provenance) for feature, provenance in selected]
        annotation_context: dict[str, Any] | None = None
        if include_ancestors and items and str(annotation_track or "").lower() not in {"repeat", "te"}:
            # Resolve parents from the complete overlap set rather than the page.
            # This keeps a paginated CDS/exon usable for inherited GFF/GTF metadata.
            hierarchy_features = self._load_annotation_features(
                genome_id, None, seqid, region_start, region_end, "reference",
            )
            items, ancestor_count, unresolved_parent_ids = _annotation_ancestor_closure(items, hierarchy_features)
            annotation_context = {
                "ancestors_included": ancestor_count,
                "unresolved_parent_ids": unresolved_parent_ids,
                "complete": not unresolved_parent_ids,
            }
        current_page = (offset // limit) + 1 if limit > 0 else 1
        result = {
            "items": items,
            "total": total,
            "offset": offset,
            "limit": limit,
            "page": current_page,
            "page_size": limit,
            "total_pages": (total + limit - 1) // limit if limit > 0 else 0,
            "has_more": offset + limit < total,
        }
        if annotation_context is not None:
            result["annotation_context"] = annotation_context
        return result

    # ------------------------------------------------------------------
    # Promoter primer design
    # ------------------------------------------------------------------
    def design_promoter_primers(
        self,
        genome_id: str,
        feature_id: str | None = None,
        seqid: str | None = None,
        cds_start: int | None = None,
        cds_end: int | None = None,
        strand: str = "+",
        upstream: int = 2000,
        downstream: int = 200,
        design_params: dict[str, Any] | None = None,
        job=None,
        **_,
    ) -> dict[str, Any]:
        """Design primers targeting a promoter region."""
        if not genome_id:
            raise ValidationError("genome_id is required")
        genome_id = self._canonical_genome_id(genome_id)

        index, fasta_path = self._load_index(genome_id)
        transcript_id: str | None = None

        # If feature_id given, resolve a transcript/CDS deterministically
        if feature_id:
            features = self._load_annotation_features(genome_id)
            feat, transcript_id = _select_promoter_feature(features, feature_id)
            if feat is None:
                raise NotFoundError("Feature", feature_id)
            seqid = feat.get("seqid", seqid)
            cds_start = int(feat.get("start", 0))
            cds_end = int(feat.get("end", 0))
            strand = str(feat.get("strand", strand))

        if seqid is None or cds_start is None or cds_end is None:
            raise ValidationError("seqid, cds_start, and cds_end are required when feature_id is not provided")

        cds_start = int(cds_start)
        cds_end = int(cds_end)

        entry = index.get_entry(seqid)
        if entry is None:
            raise ValidationError(f"Sequence '{seqid}' not found in genome index")

        _progress(job, percent=10, message="Computing promoter region...", stage="promoter")

        region = compute_promoter_region(
            seqid=seqid,
            cds_start=cds_start,
            cds_end=cds_end,
            strand=strand,
            upstream=upstream,
            downstream=downstream,
            seq_length=entry.length,
        )
        region.genome_id = genome_id

        # Read promoter sequence
        _progress(job, percent=30, message="Extracting promoter sequence...", stage="promoter")
        seq_start_0 = region.start - 1
        seq_end_0 = region.end
        seq_str = read_sequence(fasta_path, entry, start=seq_start_0, end=seq_end_0)
        region.sequence = seq_str

        # Build Primer3 args
        args = build_promoter_args(region, design_params or {})
        seq_args = args["seq_args"]
        global_args = args["global_args"]

        _progress(job, percent=50, message="Running primer design...", stage="promoter")

        runner = get_runner()
        try:
            result = runner.design_primers(seq_args, global_args)
        except Exception as e:
            raise AppError(f"Primer design failed: {e}", error_code="primer3_error") from e

        # Convert pairs and attach the shared genomic interval contract.  Before
        # this the payload mixed 1-based inclusive promoter_region coordinates
        # with unlabelled template-local 0-based pairs and carried no
        # coordinate_system at all (wave-2 #9).
        from .design_service import _attach_reference_interval, _primer_results_to_pairs
        pairs = _primer_results_to_pairs(runner, result)
        template_offset_0 = region.start - 1
        for pair in pairs:
            _attach_reference_interval(pair, region.sequence, seqid=seqid, offset=template_offset_0)

        _progress(job, percent=100, message=f"Found {len(pairs)} primer pairs", stage="promoter")

        return {
            "genome_id": genome_id,
            "coordinate_system": "chromosome",
            "coordinate_system_detail": {
                "promoter_region": "chromosome 1-based inclusive",
                "pairs": (
                    "chromosome 1-based inclusive in *_genomic_start/end; "
                    "template-local 0-based half-open in left_start/left_end/"
                    "right_binding_start/right_end/template_start/template_end"
                ),
                "cds": "chromosome 1-based inclusive",
            },
            "promoter_region": {
                "seqid": seqid,
                "start": region.start,
                "end": region.end,
                "strand": strand,
                "length": region.length,
                "upstream": region.upstream_bp,
                "downstream": region.downstream_bp,
                "actual_upstream": region.actual_upstream,
                "actual_downstream": region.actual_downstream,
                "truncated": region.truncated,
                "sequence": seq_str,
                "gc_percent": _gc_percent(seq_str),
                "coordinate_system": "chromosome",
                "interval_semantics": "1-based-inclusive",
            },
            "pair_count": len(pairs),
            "pairs": pairs,
            "raw": result,
            "cds": {
                "start": cds_start, "end": cds_end, "strand": strand,
                "feature_id": feature_id, "transcript_id": transcript_id,
                "coordinate_system": "chromosome",
                "interval_semantics": "1-based-inclusive",
            },
        }

    def extract_gene_cds(self, genome_id: str, gene_id: str, transcript_id: str | None = None, job=None) -> dict[str, Any]:
        """流式提取目标基因 CDS；读锁保证扫描属于同一注释快照。

        单遍或两遍由 ``PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS`` 与注释库已发布
        的 CDS 行数估计决定；两遍模式只让第二遍持有 CDS 列，输出与单遍完全一致。
        """
        from ..genome.gene_cds import extract_gene_cds

        def cds_row_estimate(counts: object) -> int:
            """CDS rows from published type counts only — never an annotation scan.

            Accepts both shapes the store publishes: the partition manifest's
            ``type_counts`` (``{seqid: {type: count}}``) and the complete type
            histogram's flat ``types`` (``{type: count}``) sidecar for a legacy
            store whose manifest predates type counts.
            """
            total = 0
            if isinstance(counts, dict):
                for feature_type, value in counts.items():
                    if isinstance(value, dict):
                        total += cds_row_estimate(value)
                    elif str(feature_type).lower() == "cds":
                        try:
                            total += int(value)
                        except (TypeError, ValueError):
                            continue
            return total

        genome_id = self._canonical_genome_id(genome_id)
        with get_genome_reference_registry().reference(genome_id, "gene_cds", job_id=getattr(job, "job_id", None)):
            genome_dir = self._uploads.genome_dir(genome_id)
            with _interprocess_annotation_lock(genome_dir / ".annotation-write.lock", shared=True):
                index, fasta_path = self._load_index(genome_id)
                source = genome_dir / "gff_features.json"
                if not source.exists():
                    raise ValidationError("请先上传包含 CDS 的 GFF3/GTF 注释。BED 或 ORF 扫描不能替代基因 CDS 注释。")
                partition_dir = self._feature_partition_dir(genome_id, "gff")
                revision = partition_store_generation(partition_dir)
                type_counts = load_partition_manifest(partition_dir).get("type_counts")
                if not isinstance(type_counts, dict) or not type_counts:
                    # Legacy store without manifest counts: fall back to the
                    # complete histogram sidecar if one was published. A missing
                    # count means no estimate, which keeps the single pass.
                    type_counts = (load_type_histogram(partition_dir) or {}).get("types")
                estimated_cds_rows = cds_row_estimate(type_counts) or None
                _progress(job, percent=5, message="正在查找基因与转录本", stage="annotation")

                def read_region(seqid, start, end):
                    return read_sequence(fasta_path, index.get_entry(seqid), start=start, end=end)

                def checkpoint():
                    if job is not None:
                        job.cancellation_token.check()

                result = extract_gene_cds(
                    lambda: iter_feature_store(partition_dir, source),
                    read_region,
                    {entry.seqid: entry.length for entry in index.entries.values()},
                    gene_id, transcript_id, checkpoint,
                    estimated_cds_rows=estimated_cds_rows,
                )
                header, sequence_lines = result["fasta"].split("\n", 1)
                result["fasta"] = f"{header} genome_id={genome_id} annotation_revision={revision or 'legacy'}\n{sequence_lines}"
                _progress(job, percent=100, message="CDS 提取完成", stage="completed")
                return {**result, "genome_id": genome_id, "annotation_revision": revision}

    def read_sequence_region(self, genome_id: str, seqid: str, start: int, end: int) -> str:
        """Read a subsequence from an indexed genome (0-based, half-open)."""
        genome_id = self._canonical_genome_id(genome_id)
        index, fasta_path = self._load_index(genome_id)
        entry = index.get_entry(seqid)
        if entry is None:
            raise ValidationError(f"Sequence '{seqid}' not found in genome index")
        return read_sequence(fasta_path, entry, start=start, end=end)

    def extract_coordinate_region(
        self, genome_id: str, seqid: str, position: int, upstream: int = 500, downstream: int = 500,
    ) -> dict[str, Any]:
        """Extract a bounded region around a 1-based chromosome coordinate."""
        genome_id = self._canonical_genome_id(genome_id)
        index, fasta_path = self._load_index(genome_id)
        entry = index.get_entry(seqid)
        if entry is None:
            raise ValidationError(f"Sequence '{seqid}' not found in genome index")
        position = int(position)
        upstream = int(upstream)
        downstream = int(downstream)
        if position < 1 or position > entry.length:
            raise ValidationError(f"Position must be between 1 and {entry.length:,} for {seqid}.")
        if upstream < 0 or downstream < 0:
            raise ValidationError("Upstream and downstream lengths must be non-negative.")
        start = max(0, position - 1 - upstream)
        end = min(entry.length, position + downstream)
        sequence = read_sequence(fasta_path, entry, start=start, end=end)
        return {
            "genome_id": genome_id, "seqid": seqid, "sequence": sequence,
            "start": start, "end": end, "length": len(sequence),
            "position": position, "target_start": position - 1 - start, "target_length": 1,
            "upstream": position - 1 - start, "downstream": end - position,
            "chromosome_length": entry.length,
        }


# Process-local service for the currently configured data root. The repository
# and service hold absolute storage paths/caches, so a sequential app created
# with a different PRIMER_DATA_DIR must receive a fresh instance rather than
# silently using the previous app's directory.
_service: GenomeService | None = None
_service_data_dir: Path | None = None
_service_lock = threading.Lock()


def get_genome_service() -> GenomeService:
    global _service, _service_data_dir
    data_dir = get_settings().data_dir.resolve()
    if _service is None or _service_data_dir != data_dir:
        with _service_lock:
            if _service is None or _service_data_dir != data_dir:
                _service = GenomeService()
                _service_data_dir = data_dir
    return _service
