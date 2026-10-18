"""Genome/upload/CDS/promoter schemas."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .common import MAX_REQUEST_SEQUENCE_LENGTH


class UploadInitRequest(BaseModel):
    filename: str
    file_size: int = Field(ge=0)
    file_hash: str | None = None
    content_type: str | None = None
    file_type: str = "fasta"  # fasta/gff/bed/csv/tsv/xlsx


class ChunkUploadRequest(BaseModel):
    upload_id: str
    chunk_index: int = Field(ge=0)
    total_chunks: int = Field(ge=1)


class UploadCompleteRequest(BaseModel):
    upload_id: str


class UploadInfo(BaseModel):
    upload_id: str
    filename: str
    file_size: int
    file_type: str
    status: str  # initiated/uploading/complete/failed
    uploaded_chunks: int = 0
    total_chunks: int = 0
    sha256: str | None = None


class FeatureTypeCount(BaseModel):
    """One annotation type as written in the source file, never normalized."""

    type: str
    count: int


class FeatureTypeCatalog(BaseModel):
    """Whole-selection type counts for a genome/seqid/track.

    ``count`` is the total number of records of that type across the selected
    sequence (or the whole track when ``seqid`` is null) — not a window total.
    ``available: false`` means the store predates the catalog and the counts
    must be rebuilt by re-publishing the annotation; the counts are then empty
    rather than guessed from a full annotation scan.
    """

    genome_id: str
    genome_name: str | None = None
    track: str
    seqid: str | None = None
    annotation_revision: str | None = None
    types: list[FeatureTypeCount]
    total: int = 0
    available: bool = True
    rebuild_required: bool = False
    note: str = ""


class GenomeInfo(BaseModel):
    genome_id: str
    name: str
    file_size: int
    sequence_count: int = 0
    total_length: int = 0
    gc_percent: float = 0.0
    indexed: bool = False
    has_gff: bool = False
    has_bed: bool = False
    has_repeat: bool = False
    has_fai: bool = False
    index_backend: str | None = None
    index_format: str | None = None
    index_tool: str | None = None
    index_tool_version: str | None = None
    fai_filename: str | None = None
    fai_size: int | None = None
    # Legacy single-file field. Use the per-format fields when more than one
    # annotation source is attached.
    annotation_filename: str | None = None
    annotation_filenames: dict[str, str] = Field(default_factory=dict)
    annotation_feature_counts: dict[str, int] = Field(default_factory=dict)
    annotation_formats: dict[str, str] = Field(default_factory=dict)
    # Per-annotation-source marker: True when ``annotation_type=auto`` had to
    # infer the parser from content because the filename suffix was unknown.
    annotation_format_inferred: dict[str, bool] = Field(default_factory=dict)
    annotation_warnings: dict[str, list[str]] = Field(default_factory=dict)
    features_count: int = 0
    specificity_indexes: dict[str, dict[str, Any]] = Field(default_factory=dict)


class GenomeRenameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class GeneCdsRequest(BaseModel):
    """精确匹配注释 ID；默认选最长 CDS，不猜测基因别名。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    gene_id: str = Field(min_length=1, max_length=256, pattern=r"^\S+$")
    transcript_id: str | None = Field(default=None, min_length=1, max_length=256, pattern=r"^\S+$")


class GeneCdsJobResponse(BaseModel):
    genome_id: str
    job_id: str
    status: str


class SequenceTemplateCreateRequest(BaseModel):
    """Paste a template sequence and save it as a reusable genome/template.

    The sequence is cleaned (uppercased, whitespace/headers stripped); IUPAC
    characters are allowed. Length is bounded by MAX_REQUEST_SEQUENCE_LENGTH
    so this endpoint cannot bypass the design-template budget.
    """
    name: str = Field(min_length=1, max_length=200)
    sequence: str = Field(min_length=1, max_length=MAX_REQUEST_SEQUENCE_LENGTH)


class FastaSequence(BaseModel):
    seqid: str
    description: str = ""
    length: int
    offset: int  # byte offset in file


class CdsFeature(BaseModel):
    feature_id: str
    seqid: str
    start: int  # 1-based
    end: int
    strand: str  # + or -
    frame: int = 0
    length_nt: int = 0
    length_aa: int = 0
    protein_seq: str | None = None
    source: str = "orf"  # orf/gff/bed
    attributes: dict[str, str] = Field(default_factory=dict)


class PromoterDesignRequest(BaseModel):
    genome_id: str
    feature_id: str | None = None
    seqid: str | None = None
    cds_start: int | None = None
    cds_end: int | None = None
    strand: str = "+"
    upstream: int = Field(default=2000, ge=0, le=50000, description="bp upstream of CDS start")
    downstream: int = Field(default=200, ge=0, le=5000, description="bp downstream into CDS")
    design_params: dict[str, Any] = Field(default_factory=dict)


class PromoterRegionResult(BaseModel):
    """``promoter_region`` block of a promoter-design result.

    Coordinates are chromosome 1-based inclusive (``start``/``end``); the
    ``sequence`` is exactly ``genome[start-1:end]``.
    """
    model_config = ConfigDict(extra="allow")

    seqid: str
    start: int
    end: int
    strand: str
    length: int
    upstream: int | None = None
    downstream: int | None = None
    actual_upstream: int | None = None
    actual_downstream: int | None = None
    truncated: bool = False
    sequence: str = ""
    gc_percent: float | None = None
    coordinate_system: str | None = None
    interval_semantics: str | None = None


class PromoterCdsResult(BaseModel):
    """``cds`` block of a promoter-design result; chromosome 1-based inclusive."""
    model_config = ConfigDict(extra="allow")

    start: int | None = None
    end: int | None = None
    strand: str | None = None
    feature_id: str | None = None
    transcript_id: str | None = None
    coordinate_system: str | None = None
    interval_semantics: str | None = None


class PromoterDesignResult(BaseModel):
    """Result payload of a ``promoter_design`` job (read via ``GET /jobs/{id}``).

    ``pairs`` follow the shared design-pair contract: ``*_genomic_start/end``
    are chromosome 1-based inclusive (matching ``coordinate_system``), while
    ``left_start``/``right_binding_start``/``template_start`` remain the
    template-local 0-based half-open values Primer3 produced.
    """
    model_config = ConfigDict(extra="allow")

    genome_id: str | None = None
    coordinate_system: str | None = None
    coordinate_system_detail: dict[str, str] = Field(default_factory=dict)
    promoter_region: PromoterRegionResult | None = None
    pair_count: int = 0
    pairs: list[dict[str, Any]] = Field(default_factory=list)
    cds: PromoterCdsResult | None = None
    warnings: list[str] = Field(default_factory=list)
    raw: Any = None


class GenomeFeatureQuery(BaseModel):
    genome_id: str
    feature_type: str | None = None  # cds/orf/gff/bed
    annotation_track: Literal["reference", "repeat", "te"] | None = None
    seqid: str | None = None
    search: str | None = None
    min_length: int | None = None
    max_length: int | None = None
    page: int = 1
    page_size: int = 50


class LocalSpecificityRequest(BaseModel):
    primer_seq: str
    template_seq: str
    max_mismatches: int = Field(default=0, ge=0, le=5)
