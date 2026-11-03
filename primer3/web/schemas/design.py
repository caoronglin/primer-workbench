"""Primer design request/response schemas."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, model_validator

from ..primer3_args import validate_raw_primer3_args
from .common import MAX_REQUEST_SEQUENCE_LENGTH

VALIDATION_STATUSES = ("pass", "warning", "fail", "not_screened")


class SequenceRegion(BaseModel):
    """A region within a sequence (start, length)."""
    start: int = Field(ge=0)
    length: int = Field(ge=0)


# Bounds the design template: primer design is CPU-bound and memory-hungry, so
# we cap how large a single design request template may be. This is well above
# realistic amplicon/gene templates while preventing multi-megabyte payloads
# from exhausting the worker pool. The number itself is shared with the other
# sequence endpoints (see MAX_REQUEST_SEQUENCE_LENGTH).
MAX_DESIGN_SEQUENCE_LENGTH: int = MAX_REQUEST_SEQUENCE_LENGTH
VALID_TASK_MODES = {
    "generic",
    "pick_pcr_primers",
    "pick_pcr_primers_and_hybridization_probe",
    "pick_left_only",
    "pick_right_only",
    "pick_hyb_probe_only",
    "check_primers",
}
VALID_PRIMER_TYPES = {"pair", "left", "right", "probe"}


class PrimerDesignRequest(BaseModel):
    """Request body for POST /api/v1/design."""
    sequence: str = Field(
        ...,
        min_length=10,
        max_length=MAX_DESIGN_SEQUENCE_LENGTH,
        description="Template sequence (ACGTN)",
    )
    sequence_id: str | None = Field(default=None, description="Optional FASTA sequence identifier")
    sequence_name: str | None = Field(default=None, description="Optional FASTA header/name")
    genome_id: str | None = Field(default=None, description="Optional indexed reference genome/species")
    coordinate_seqid: str | None = Field(default=None, description="Chromosome/contig identifier for genomic coordinates")
    coordinate_offset: int = Field(default=0, ge=0, description="0-based genomic offset of the design template")
    coordinate_position: int | None = Field(default=None, ge=1, description="Optional 1-based genomic coordinate used to center the context window")
    coordinate_start: int | None = Field(default=None, ge=1, description="Optional 1-based inclusive start of the selected genomic interval")
    coordinate_end: int | None = Field(default=None, ge=1, description="Optional 1-based inclusive end of the selected genomic interval")
    context_window_start: int | None = Field(default=None, ge=0, description="Optional 0-based half-open Bowtie context window start")
    context_window_end: int | None = Field(default=None, ge=1, description="Optional 0-based half-open Bowtie context window end")
    sequence_quality: str | None = None

    # Basic parameters
    preset_id: str | None = Field(default="qpcr", description="Preset template ID")
    task_mode: str = Field(default="pick_pcr_primers", description="Primer3 task mode")
    primer_type: str = Field(default="pair", description="Requested oligo type")
    auto_optimize: bool = Field(default=False, description="Retry with relaxed constraints when no primers are found")
    prefer_terminal_gc: bool = Field(default=False, description="Prefer C/G at both 5′ and 3′ ends of each primer")
    explain_results: bool = Field(default=False, description="Keep Primer3 rejection explanations")
    include_raw_result: bool = Field(
        default=False,
        description=(
            "Return the complete positional Primer3 candidate pool in `raw`. "
            "Disabled by default: the structured `pairs` list already carries the "
            "selected candidates, and the raw pool can exceed 700 KB per response."
        ),
    )
    screen_specificity: bool = Field(
        default=False,
        description=(
            "Opt in to whole-genome specificity verification. Disabled means no "
            "whole-genome BLAST/Bowtie job is queued; `bowtie_enabled` only adds "
            "Bowtie evidence to a screening that was already requested."
        ),
    )
    specificity_max_mismatches: int = Field(default=2, ge=0, le=5)
    specificity_prefilter_min_primer3_score: float = Field(
        default=60.0, ge=0.0, le=100.0,
        description="Minimum Primer3 quality score before whole-genome specificity screening",
    )
    specificity_prefilter_min_validation_score: float = Field(
        default=60.0, ge=0.0, le=100.0,
        description="Minimum composite validation score before whole-genome specificity screening",
    )
    specificity_candidate_multiplier: int = Field(
        default=10, ge=1, le=20,
        description="Maximum specificity candidates per requested pair before the absolute cap",
    )
    specificity_candidate_cap: int = Field(
        default=200, ge=1, le=200,
        description="Absolute maximum candidate pairs sent to Bowtie or BLAST",
    )
    bowtie_enabled: bool = Field(default=False, description="Opt in to independent Bowtie 1 evidence alongside automatic whole-genome BLAST verification; only BLAST determines the real specificity score")
    bowtie_window_scoring: bool = Field(default=False, description="Opt in to legacy synchronous 10 KB Bowtie scoring; automatic design verification stays whole-genome")
    bowtie_max_mismatches: int = Field(default=2, ge=0, le=3, description="Bowtie 1 -v mismatch limit")
    bowtie_window_size: int = Field(default=10000, ge=1000, le=10000, description="Maximum local Bowtie scoring window in bp")
    num_return: int = Field(default=3, ge=1, le=100)
    primer_size_min: int = Field(default=18, ge=10, le=40)
    primer_size_opt: int = Field(default=20, ge=10, le=40)
    primer_size_max: int = Field(default=27, ge=10, le=50)
    primer_tm_min: float = Field(default=56.0, ge=30, le=80)
    primer_tm_opt: float = Field(default=60.0, ge=30, le=80)
    primer_tm_max: float = Field(default=64.0, ge=30, le=80)
    primer_gc_min: float = Field(default=30.0, ge=0, le=100)
    primer_gc_max: float = Field(default=70.0, ge=0, le=100)
    product_size_ranges: list[tuple[int, int]] = Field(default=[(80, 400)])

    # Regions
    included_regions: list[SequenceRegion] = Field(default_factory=list)
    target_regions: list[SequenceRegion] = Field(default_factory=list)
    excluded_regions: list[SequenceRegion] = Field(default_factory=list)
    boundary_protection: dict[str, Any] | bool | None = None

    # Advanced / raw Primer3 params passthrough
    seq_args: dict[str, Any] = Field(default_factory=dict)
    global_args: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_constraints(self):
        if self.task_mode not in VALID_TASK_MODES:
            raise ValueError(f"unsupported task_mode: {self.task_mode}")
        if self.primer_type not in VALID_PRIMER_TYPES:
            raise ValueError(f"unsupported primer_type: {self.primer_type}")
        if not (self.primer_size_min <= self.primer_size_opt <= self.primer_size_max):
            raise ValueError("primer size requires min <= opt <= max")
        if not (self.primer_tm_min <= self.primer_tm_opt <= self.primer_tm_max):
            raise ValueError("primer Tm requires min <= opt <= max")
        if self.primer_gc_min > self.primer_gc_max:
            raise ValueError("primer GC requires min <= max")
        for low, high in self.product_size_ranges:
            if low < 1 or high < low:
                raise ValueError("product size ranges require 1 <= min <= max")
        if self.specificity_candidate_cap < self.num_return:
            raise ValueError("specificity candidate cap must be >= num_return")
        # Primer3 receives a cleaned DNA template; region bounds must be checked
        # against that same coordinate space, not raw FASTA/header/whitespace.
        cleaned = "".join(ch for ch in self.sequence.upper() if ch in "ACGTN")
        n = len(cleaned)
        for group_name, regions in (("included_regions", self.included_regions), ("target_regions", self.target_regions), ("excluded_regions", self.excluded_regions)):
            for region in regions:
                if region.start + region.length > n:
                    raise ValueError(f"{group_name} region exceeds sequence length")
        if (self.coordinate_start is None) != (self.coordinate_end is None):
            raise ValueError("coordinate_start and coordinate_end must be supplied together")
        if self.coordinate_start is not None and self.coordinate_end is not None:
            if self.coordinate_end < self.coordinate_start:
                raise ValueError("coordinate interval requires start <= end")
            if self.coordinate_position is not None and not (self.coordinate_start <= self.coordinate_position <= self.coordinate_end):
                raise ValueError("coordinate_position must fall inside the coordinate interval")
        if (self.context_window_start is None) != (self.context_window_end is None):
            raise ValueError("context_window_start and context_window_end must be supplied together")
        if self.context_window_start is not None and self.context_window_end is not None:
            if self.context_window_end <= self.context_window_start:
                raise ValueError("context window requires start < end")
            if self.context_window_end - self.context_window_start > self.bowtie_window_size:
                raise ValueError("context window exceeds bowtie_window_size")
        validate_raw_primer3_args(self.seq_args, context="seq_args")
        validate_raw_primer3_args(self.global_args, context="global_args")
        # Structured locations in this API always use 0-based template indices.
        # Primer3 also changes its input coordinate interpretation when this is 1.
        first_base = self.global_args.get("PRIMER_FIRST_BASE_INDEX", 0)
        if str(first_base) not in {"0", "0.0"}:
            raise ValueError(
                "PRIMER_FIRST_BASE_INDEX must be 0 in structured design; "
                "use the low-level Primer3 interface for other indexing modes"
            )
        if "SEQUENCE_TEMPLATE" in self.seq_args:
            raise ValueError("SEQUENCE_TEMPLATE must be supplied via sequence")
        return self

    # Validation options
    strict_bases_only: bool = True


class ThermoResult(BaseModel):
    """Thermodynamic analysis result for a single primer."""
    sequence: str
    tm: float | None = None
    hairpin_dg: float | None = None
    hairpin_tm: float | None = None
    homodimer_dg: float | None = None
    homodimer_tm: float | None = None
    hairpin_risk: str = "pass"  # high/warning/pass
    homodimer_risk: str = "pass"


class PairThermoResult(BaseModel):
    """Thermodynamic analysis for a primer pair."""
    heterodimer_dg: float | None = None
    heterodimer_tm: float | None = None
    heterodimer_risk: str = "pass"
    tm_diff: float | None = None
    tm_diff_risk: str = "pass"
    end_stability_left: float | None = None
    end_stability_right: float | None = None


class PrimerPair(BaseModel):
    """A single primer pair result."""
    pair_id: int
    left_seq: str
    right_seq: str
    left_start: int | None = None
    left_length: int | None = None
    right_start: int | None = None
    right_length: int | None = None
    product_size: int
    left_tm: float
    right_tm: float
    left_gc: float
    right_gc: float
    pair_penalty: float
    quality: str  # excellent/good/acceptable/poor
    internal_seq: str = ""
    internal_start: int | None = None
    internal_length: int | None = None
    internal_tm: float | None = None
    internal_gc: float | None = None
    left_end: int | None = None
    right_binding_start: int | None = None
    right_end: int | None = None
    left_strand: str = "+"
    right_strand: str = "-"
    genome_seqid: str | None = None
    coordinate_system: str = "template"
    left_genomic_start: int | None = None
    left_genomic_end: int | None = None
    right_genomic_start: int | None = None
    right_genomic_end: int | None = None
    internal_genomic_start: int | None = None
    internal_genomic_end: int | None = None
    product_sequence: str = ""
    template_sequence: str = ""
    template_id: str | None = None
    template_name: str | None = None
    template_start: int | None = None
    template_end: int | None = None
    rank: int | None = None
    quality_score: float = 0.0
    primer3_score: float = 0.0
    validation_score: float = 0.0
    validation_status: str = "not_screened"
    computational_score: float = 0.0
    verification_score: float | None = None
    recommendation_score: float | None = None
    recommendation_tier: str = "pending"
    recommendation_eligible: bool = False
    recommendation_rank: int | None = None
    exclusion_reasons: list[str] = Field(default_factory=list)
    validation: dict[str, Any] = Field(default_factory=dict)
    candidate_rank: int | None = None
    left_mismatch_count: int = 0
    right_mismatch_count: int = 0
    internal_mismatch_count: int = 0
    mismatch_count: int = 0
    left_mismatch_rate: float = 0.0
    right_mismatch_rate: float = 0.0
    internal_mismatch_rate: float = 0.0
    mismatch_rate: float = 0.0
    left_thermo: ThermoResult | None = None
    right_thermo: ThermoResult | None = None
    pair_thermo: PairThermoResult | None = None
    compl_any: float = 0
    compl_end: float = 0
    terminal_gc_score: int = 0
    boundary_passes: bool | None = None
    bowtie: dict[str, Any] | None = None
    specificity: dict[str, Any] | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_validation_status(cls, values):
        """Map legacy null/missing/unknown status to the explicit not-screened state."""
        if isinstance(values, dict):
            values = dict(values)
            status = values.get("validation_status")
            if status is None or status == "unknown":
                values["validation_status"] = "not_screened"
        return values


class DesignMetrics(BaseModel):
    """Metrics about the design run."""
    sequence_length: int
    gc_content: float
    invalid_characters: int = 0
    n_count: int = 0
    engine: str = "bindings"


class PrimerDesignResponse(BaseModel):
    """Response from POST /api/v1/design."""
    status: str = "ok"
    pair_count: int
    pairs: list[PrimerPair]
    requested_pair_count: int = 0
    candidate_count: int = 0
    candidate_multiplier: int = 100
    screening_candidate_count: int = 0
    screening_filtered_count: int = 0
    screening_prefilter: dict[str, Any] | None = None
    screening_candidates: list[PrimerPair] = Field(default_factory=list)
    ranking_method: str | None = None
    raw: dict[str, Any] | None = None
    template_sequence: str | None = None
    metrics: DesignMetrics
    preset_id: str | None = None
    optimization: dict[str, Any] | None = None
    job_id: str | None = None
    task_mode: str | None = None
    primer_type: str | None = None
    genome_id: str | None = None
    genome_name: str | None = None
    specificity_job_id: str | None = None
    specificity_job_ids: list[dict[str, Any]] | None = None
    specificity_status: str | None = None
    specificity_engine: str | None = None
    specificity_message: str | None = None
    specificity_error: str | None = None
    specificity_index_status: dict[str, str] | None = None
    bowtie_status: str | None = None
    bowtie_scope: str | None = None
    bowtie_summary: dict[str, Any] | None = None
    bowtie_message: str | None = None
    bowtie_error: str | None = None
    blast_status: str | None = None
    blast_scope: str | None = None
    blast_message: str | None = None
    blast_summary: dict[str, Any] | None = None
    blast_error: str | None = None
    sequence_id: str | None = None
    sequence_name: str | None = None
    genome_seqid: str | None = None
    coordinate_offset: int = 0
    coordinate_position: int | None = None
    coordinate_start: int | None = None
    coordinate_end: int | None = None
    boundary_protection: dict[str, Any] | None = None
    engine: dict[str, Any] | None = None
    message: str | None = None


class NoPrimersResponse(BaseModel):
    """Response when no primers are found."""
    status: str = "no_primers"
    message: str
    suggestions: list[str] = Field(default_factory=list)
