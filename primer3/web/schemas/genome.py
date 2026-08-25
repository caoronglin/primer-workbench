"""Genome/upload/CDS/promoter schemas."""
from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field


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
    has_fai: bool = False
    fai_filename: str | None = None
    fai_size: int | None = None
    annotation_filename: str | None = None
    features_count: int = 0


class GenomeRenameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class FastaSequence(BaseModel):
    seqid: str
    description: str = ""
    length: int
    offset: int  # byte offset in file


class ScanCdsRequest(BaseModel):
    # genome_id comes from URL path; body can override specific seqid
    min_orf_length: int = Field(default=300, ge=30, description="Minimum ORF length in bp (including stop codon)")
    start_codons: list[str] = Field(default_factory=lambda: ["ATG"])
    stop_codons: list[str] = Field(default_factory=lambda: ["TAA", "TAG", "TGA"])
    both_strands: bool = True
    seqid: str | None = None  # scan specific sequence only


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


class GenomeFeatureQuery(BaseModel):
    genome_id: str
    feature_type: str | None = None  # cds/orf/gff/bed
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
