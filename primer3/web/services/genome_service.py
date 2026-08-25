"""Genome / CDS / promoter workflow service."""
from __future__ import annotations

import gzip
import json
import logging
import threading
import uuid
from pathlib import Path
from typing import Any, BinaryIO

from ..errors import AppError, NotFoundError, ValidationError
from ..genome import (
    FastaIndex, index_fasta, save_index, load_index,
    find_orfs, read_sequence,
    parse_annotation_file, build_interval_index, query_overlaps,
    compute_promoter_region, build_primer_design_args as build_promoter_args,
)
from ..primer3_adapter import get_runner
from ..reference_resources import get_builtin_resource
from ..repositories.upload_repository import UploadRepository, get_upload_repository
from ..settings import get_settings
from ..storage.uploads import UploadStorage

logger = logging.getLogger(__name__)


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


class GenomeService:
    """Handles genome upload, indexing, CDS scanning, and promoter primer design."""

    def __init__(self, upload_repo: UploadRepository | None = None):
        self._uploads = upload_repo or get_upload_repository()
        self._genome_meta: dict[str, dict[str, Any]] = {}  # genome_id -> metadata
        self._list_cache: list[dict[str, Any]] | None = None
        self._meta_lock = threading.Lock()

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

    def write_upload_chunk(self, upload_id: str, chunk_index: int, data: bytes, expected_sha256: str | None = None) -> dict[str, Any]:
        return self._uploads.write_chunk(upload_id, chunk_index, data, expected_sha256)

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
        meta_path = self._uploads.get_genome_dir(upload["file_hash"]) / "genome_meta.json"
        with meta_path.open("w") as meta_handle:
            json.dump(info, meta_handle, indent=2)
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
    def index_genome(self, file_hash: str, job=None) -> dict[str, Any]:
        """Index an uploaded FASTA file."""
        fasta_path = self._uploads.get_path(file_hash)
        if fasta_path is None:
            raise NotFoundError("Uploaded file", file_hash)

        genome_dir = self._uploads.get_genome_dir(file_hash)
        index_path = genome_dir / "fasta_index.json"
        meta_path = genome_dir / "genome_meta.json"

        def on_progress(pct: float, msg: str):
            _progress(job, percent=pct, message=msg, stage="indexing")

        _progress(job, percent=0, message="Starting FASTA indexing...", stage="indexing")
        index = index_fasta(fasta_path, progress_callback=on_progress)

        save_index(index, index_path)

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
            "has_fai": bool(existing_info.get("has_fai", False)),
            "seqids": index.seqids(),
            "features_count": 0,
        }

        # Check if features already scanned
        cds_path = genome_dir / "cds_features.json"
        if cds_path.exists():
            try:
                with open(cds_path) as f:
                    cds_data = json.load(f)
                info["features_count"] = len(cds_data.get("features", []))
            except Exception:
                pass

        with open(meta_path, "w") as f:
            json.dump(info, f, indent=2)

        with self._meta_lock:
            self._genome_meta[file_hash] = info
            self._list_cache = None
        _progress(job, percent=100, message=f"Indexed {index.sequence_count} sequences", stage="indexing")
        return info

    # Alias for the route
    def index_uploaded_genome(self, file_hash: str, filename: str = "", stored_path: str = "", job=None) -> dict[str, Any]:
        """Backwards-compatible alias for index_genome."""
        return self.index_genome(file_hash, job=job)

    def get_genome_info(self, genome_id: str) -> dict[str, Any]:
        with self._meta_lock:
            if genome_id in self._genome_meta:
                return self._genome_meta[genome_id]
        genome_dir = self._uploads.get_genome_dir(genome_id)
        meta_path = genome_dir / "genome_meta.json"
        if meta_path.exists():
            with open(meta_path) as f:
                info = json.load(f)
            # Refresh features count
            cds_path = genome_dir / "cds_features.json"
            if cds_path.exists():
                try:
                    with open(cds_path) as f:
                        cds_data = json.load(f)
                    info["features_count"] = len(cds_data.get("features", []))
                except Exception:
                    pass
            else:
                info.setdefault("features_count", 0)
            info.setdefault("gc_percent", 0.0)
            with self._meta_lock:
                self._genome_meta[genome_id] = info
            return info
        # Check if file exists and derive basic info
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
        }

    def list_genomes(self) -> list[dict[str, Any]]:
        """List all genomes that have metadata."""
        with self._meta_lock:
            if self._list_cache is not None:
                return self._list_cache
        genomes = []
        uploads_dir = self._uploads.storage.uploads_dir
        if uploads_dir.exists():
            for hash_prefix_dir in uploads_dir.iterdir():
                if not hash_prefix_dir.is_dir():
                    continue
                for hash_dir in hash_prefix_dir.iterdir():
                    if not hash_dir.is_dir():
                        continue
                    meta_path = hash_dir / "genome_meta.json"
                    gid = hash_dir.name
                    with self._meta_lock:
                        if gid in self._genome_meta:
                            genomes.append(self._genome_meta[gid])
                            continue
                    if meta_path.exists():
                        try:
                            with open(meta_path) as f:
                                info = json.load(f)
                            with self._meta_lock:
                                self._genome_meta[gid] = info
                            genomes.append(info)
                        except Exception:
                            pass
        genomes.sort(key=lambda g: g.get("name", ""))
        with self._meta_lock:
            self._list_cache = genomes
        return genomes

    def _load_index(self, genome_id: str) -> tuple[FastaIndex, Path]:
        """Load FASTA index for a genome, raising if not indexed."""
        fasta_path = self._uploads.get_path(genome_id)
        if fasta_path is None:
            raise NotFoundError("Genome", genome_id)
        genome_dir = self._uploads.get_genome_dir(genome_id)
        index_path = genome_dir / "fasta_index.json"
        if not index_path.exists():
            raise ValidationError(
                f"Genome {genome_id} has not been indexed. Upload and index first."
            )
        index = load_index(index_path, fasta_path)
        return index, fasta_path

    # ------------------------------------------------------------------
    # CDS / ORF scanning
    # ------------------------------------------------------------------
    def scan_cds(
        self,
        genome_id: str,
        min_orf_length: int = 150,
        start_codons: list[str] | None = None,
        stop_codons: list[str] | None = None,
        both_strands: bool = True,
        seqid: str | None = None,
        job=None,
        **_,  # swallow extra params that may come from older callers
    ) -> dict[str, Any]:
        """Scan genome for ORFs/CDS features."""
        min_length = int(min_orf_length or 150)
        sc = start_codons or ["ATG"]
        stc = stop_codons or ["TAA", "TAG", "TGA"]
        bs = bool(both_strands)

        index, fasta_path = self._load_index(genome_id)
        genome_dir = self._uploads.get_genome_dir(genome_id)
        cds_path = genome_dir / "cds_features.json"

        all_orfs: list[dict[str, Any]] = []
        seqids = [seqid] if seqid else index.seqids()
        total_seqs = len(seqids)

        _progress(job, percent=0, message=f"Scanning {total_seqs} sequences for ORFs...",
                  stage="cds_scan", items_total=total_seqs, items_processed=0)

        for i, sid in enumerate(seqids):
            entry = index.get_entry(sid)
            if entry is None:
                continue
            _progress(job, items_processed=i, percent=(i / total_seqs * 100) if total_seqs else 0,
                      message=f"Scanning {sid} ({entry.length:,} bp)...",
                      stage="cds_scan")
            seq_str = read_sequence(fasta_path, entry)
            orfs = find_orfs(
                seq_str,
                min_length=min_length,
                start_codons=sc,
                stop_codons=stc,
                both_strands=bs,
                seqid=sid,
            )
            all_orfs.extend(orfs)

        params = {
            "min_orf_length": min_length,
            "start_codons": sc,
            "stop_codons": stc,
            "both_strands": bs,
            "seqid": seqid,
        }

        # Persist
        with open(cds_path, "w") as f:
            json.dump({"features": all_orfs, "params": params}, f)

        # Update genome meta
        meta_path = genome_dir / "genome_meta.json"
        if meta_path.exists():
            try:
                with open(meta_path) as f:
                    info = json.load(f)
                info["features_count"] = len(all_orfs)
                with open(meta_path, "w") as f:
                    json.dump(info, f, indent=2)
                with self._meta_lock:
                    self._genome_meta[genome_id] = info
                    self._list_cache = None
            except Exception:
                pass
        else:
            with self._meta_lock:
                self._list_cache = None

        _progress(job, percent=100, message=f"Found {len(all_orfs)} ORFs", stage="cds_scan",
                  items_processed=total_seqs, items_total=total_seqs)

        return {
            "genome_id": genome_id,
            "feature_count": len(all_orfs),
            "features": all_orfs,
            "params": params,
        }

    def _load_cds_features(self, genome_id: str) -> list[dict[str, Any]]:
        genome_dir = self._uploads.get_genome_dir(genome_id)
        cds_path = genome_dir / "cds_features.json"
        if not cds_path.exists():
            return []
        with open(cds_path) as f:
            data = json.load(f)
        return data.get("features", [])

    def rename_genome(self, genome_id: str, name: str) -> dict[str, Any]:
        """Update the display name without changing content-addressed storage."""
        clean_name = name.strip()
        if not clean_name or len(clean_name) > 200:
            raise ValidationError("Genome name must contain 1-200 characters.")
        info = self.get_genome_info(genome_id)
        genome_dir = self._uploads.get_genome_dir(genome_id)
        meta_path = genome_dir / "genome_meta.json"
        info = {**info, "name": clean_name}
        with open(meta_path, "w") as f:
            json.dump(info, f, indent=2)
        with self._meta_lock:
            self._genome_meta[genome_id] = info
            self._list_cache = None
        return info

    def add_fai(self, genome_id: str, data: bytes, filename: str) -> dict[str, Any]:
        """Validate and store a samtools FASTA index alongside a genome."""
        from ..storage.uploads import _sanitize_filename

        if not data:
            raise ValidationError("FAI file is empty.")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationError("FAI file must be valid UTF-8 text.") from exc
        records = 0
        for line_number, line in enumerate(text.splitlines(), 1):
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

        info = self.get_genome_info(genome_id)
        genome_dir = self._uploads.get_genome_dir(genome_id)
        safe_filename = _sanitize_filename(filename or "reference.fai")
        if not safe_filename.lower().endswith(".fai"):
            safe_filename += ".fai"
        fai_path = genome_dir / safe_filename
        with open(fai_path, "wb") as f:
            f.write(data)
        info = {
            **info,
            "has_fai": True,
            "fai_filename": safe_filename,
            "fai_size": len(data),
            "fai_records": records,
        }
        meta_path = genome_dir / "genome_meta.json"
        with open(meta_path, "w") as f:
            json.dump(info, f, indent=2)
        with self._meta_lock:
            self._genome_meta[genome_id] = info
            self._list_cache = None
        return {"genome_id": genome_id, "filename": safe_filename, "size": len(data), "records": records}

    # ------------------------------------------------------------------
    # Annotation support (GFF/BED)
    # ------------------------------------------------------------------
    def add_annotation(self, genome_id: str, data: bytes, filename: str, fmt: str = "auto"):
        """Add a GFF/GTF/BED annotation file to a genome."""
        from ..storage.uploads import _sanitize_filename
        genome_dir = self._uploads.get_genome_dir(genome_id)
        # Save annotation file with sanitized name to prevent path traversal
        safe_filename = _sanitize_filename(filename)
        ann_path = genome_dir / safe_filename
        with open(ann_path, "wb") as f:
            f.write(data)

        parse_path = ann_path
        if safe_filename.lower().endswith(".gz"):
            parse_path = genome_dir / safe_filename[:-3]
            try:
                with gzip.open(ann_path, "rb") as source, open(parse_path, "wb") as target:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break
                        target.write(chunk)
            except (OSError, EOFError) as exc:
                raise ValidationError("Failed to decompress annotation gzip stream.") from exc

        try:
            features = parse_annotation_file(parse_path, format_hint=fmt if fmt != "auto" else None)
        except Exception as e:
            raise ValidationError(f"Failed to parse annotation: {e}")

        is_bed = parse_path.name.lower().endswith(".bed")
        ann_type = "bed" if is_bed else "gff"
        ann_json = genome_dir / f"{ann_type}_features.json"
        with open(ann_json, "w") as f:
            json.dump({"features": features}, f)

        # Update meta
        meta_path = genome_dir / "genome_meta.json"
        if meta_path.exists():
            try:
                with open(meta_path) as f:
                    info = json.load(f)
                info[f"has_{ann_type}"] = True
                info["annotation_filename"] = safe_filename
                with open(meta_path, "w") as f:
                    json.dump(info, f, indent=2)
                with self._meta_lock:
                    self._genome_meta[genome_id] = info
                    self._list_cache = None
            except Exception:
                pass

        return {"feature_count": len(features), "type": ann_type}

    def _load_annotation_features(self, genome_id: str, feature_type: str | None = None) -> list[dict[str, Any]]:
        genome_dir = self._uploads.get_genome_dir(genome_id)
        features = []
        for fname in ("gff_features.json", "bed_features.json"):
            p = genome_dir / fname
            if p.exists():
                try:
                    with open(p) as f:
                        data = json.load(f)
                    features.extend(data.get("features", []))
                except Exception:
                    pass
        # Also load CDS/ORF features
        cds = self._load_cds_features(genome_id)
        features.extend(cds)
        if feature_type:
            ft_lower = feature_type.lower()
            if ft_lower in ("cds", "orf"):
                features = [f for f in features if f.get("source") == "orf"]
            elif ft_lower == "gff":
                features = [f for f in features if f.get("source") in ("gff3", "gtf", "gff")]
            elif ft_lower == "bed":
                features = [f for f in features if f.get("source") == "bed"]
        return features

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
        **_,
    ) -> dict[str, Any]:
        """Get paginated features (CDS/ORF/GFF/BED) for a genome."""
        # Support page/page_size aliases
        if page is not None and page > 0:
            offset = (page - 1) * (page_size or limit)
        if page_size is not None:
            limit = page_size

        features = self._load_annotation_features(genome_id, feature_type)

        # Filter
        filtered = []
        for f in features:
            if seqid and f.get("seqid") != seqid:
                continue
            if strand and f.get("strand") != strand:
                continue
            f_start = int(f.get("start", 0))
            f_end = int(f.get("end", 0))
            f_len = f_end - f_start + 1
            # length_nt may be present for ORFs
            f_len_nt = int(f.get("length_nt", f_len))
            f_len = f_len_nt or f_len
            if min_length is not None and f_len < int(min_length):
                continue
            if max_length is not None and f_len > int(max_length):
                continue
            if search:
                search_lower = str(search).lower()
                searchable = " ".join([
                    str(f.get("feature_id", "")),
                    str(f.get("seqid", "")),
                    str(f.get("source", "")),
                    json.dumps(f.get("attributes", {})),
                ]).lower()
                if search_lower not in searchable:
                    continue
            filtered.append(f)

        total = len(filtered)
        items = filtered[offset:offset + limit]
        current_page = (offset // limit) + 1 if limit > 0 else 1
        return {
            "items": items,
            "total": total,
            "offset": offset,
            "limit": limit,
            "page": current_page,
            "page_size": limit,
            "total_pages": (total + limit - 1) // limit if limit > 0 else 0,
            "has_more": offset + limit < total,
        }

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

        index, fasta_path = self._load_index(genome_id)

        # If feature_id given, look up CDS feature
        if feature_id:
            features = self._load_annotation_features(genome_id)
            feat = None
            for f in features:
                if f.get("feature_id") == feature_id:
                    feat = f
                    break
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

        # Convert pairs
        from .design_service import _primer_results_to_pairs
        pairs = _primer_results_to_pairs(runner, result)

        _progress(job, percent=100, message=f"Found {len(pairs)} primer pairs", stage="promoter")

        return {
            "promoter_region": {
                "seqid": seqid,
                "start": region.start,
                "end": region.end,
                "strand": strand,
                "length": region.length,
                "upstream": upstream,
                "downstream": downstream,
                "sequence": seq_str,
                "gc_percent": _gc_percent(seq_str),
            },
            "pair_count": len(pairs),
            "pairs": pairs,
            "raw": result,
            "cds": {"start": cds_start, "end": cds_end, "strand": strand, "feature_id": feature_id},
        }

    def read_sequence_region(self, genome_id: str, seqid: str, start: int, end: int) -> str:
        """Read a subsequence from an indexed genome (0-based, half-open)."""
        index, fasta_path = self._load_index(genome_id)
        entry = index.get_entry(seqid)
        if entry is None:
            raise ValidationError(f"Sequence '{seqid}' not found in genome index")
        return read_sequence(fasta_path, entry, start=start, end=end)


# Singleton
_service: GenomeService | None = None


def get_genome_service() -> GenomeService:
    global _service
    if _service is None:
        _service = GenomeService()
    return _service
