"""Schemas for experimental bisulfite methylation primer design."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from .design import MAX_DESIGN_SEQUENCE_LENGTH


METHPRIMER_CITATION = (
    "Li LC, Dahiya R. MethPrimer: designing primers for methylation PCRs. "
    "Bioinformatics. 2002;18(11):1427-1431. doi:10.1093/bioinformatics/18.11.1427"
)


class MethylationRegion(BaseModel):
    """0-based, half-open region represented as start,length."""

    start: int = Field(ge=0)
    length: int = Field(ge=1)


class MethylationDesignRequest(BaseModel):
    """Input for the experimental MethPrimer-inspired workflow."""

    sequence: str = Field(..., min_length=10, max_length=MAX_DESIGN_SEQUENCE_LENGTH)
    sequence_id: str | None = Field(default=None, max_length=200)
    mode: Literal["bsp", "msp"] = "bsp"
    target_region: MethylationRegion | None = None
    auto_cpg_island: bool = True
    cpg_window_size: int = Field(default=200, ge=50, le=10000)
    cpg_window_shift: int = Field(default=1, ge=1, le=10000)
    cpg_min_gc: float = Field(default=50.0, ge=0, le=100)
    cpg_min_obs_exp: float = Field(default=0.6, ge=0, le=10)
    max_islands: int = Field(default=5, ge=1, le=50)
    num_return: int = Field(default=5, ge=1, le=100)
    primer_size_min: int = Field(default=18, ge=10, le=40)
    primer_size_opt: int = Field(default=20, ge=10, le=40)
    primer_size_max: int = Field(default=27, ge=10, le=50)
    primer_tm_min: float = Field(default=56.0, ge=30, le=80)
    primer_tm_opt: float = Field(default=60.0, ge=30, le=80)
    primer_tm_max: float = Field(default=64.0, ge=30, le=80)
    primer_gc_min: float = Field(default=30.0, ge=0, le=100)
    primer_gc_max: float = Field(default=70.0, ge=0, le=100)
    product_size_range: tuple[int, int] = (80, 400)
    msp_max_3prime_distance: int = Field(default=3, ge=1, le=20)
    msp_max_product_tm_difference: float = Field(default=5.0, ge=0, le=30)
    allow_relaxed_msp_matching: bool = False

    @model_validator(mode="after")
    def validate_constraints(self):
        if not (self.primer_size_min <= self.primer_size_opt <= self.primer_size_max):
            raise ValueError("primer size requires min <= opt <= max")
        if not (self.primer_tm_min <= self.primer_tm_opt <= self.primer_tm_max):
            raise ValueError("primer Tm requires min <= opt <= max")
        if self.primer_gc_min > self.primer_gc_max:
            raise ValueError("primer GC requires min <= max")
        low, high = self.product_size_range
        if low < 1 or high < low:
            raise ValueError("product size range requires 1 <= min <= max")
        cleaned_length = len("".join(ch for ch in self.sequence.upper() if ch in "ACGTN"))
        if self.target_region and self.target_region.start + self.target_region.length > cleaned_length:
            raise ValueError("target region exceeds sequence length")
        return self


class MethylationDesignResponse(BaseModel):
    """Result envelope with explicit experimental provenance."""

    status: str
    experimental: bool = True
    source: str = METHPRIMER_CITATION
    algorithm: str = "MethPrimer-inspired bisulfite conversion workflow"
    mode: Literal["bsp", "msp"]
    sequence_length: int
    cpg_count: int
    islands: list[dict[str, Any]] = Field(default_factory=list)
    selected_regions: list[dict[str, int]] = Field(default_factory=list)
    conversion: dict[str, Any] = Field(default_factory=dict)
    pairs: list[dict[str, Any]] = Field(default_factory=list)
    msp_pair_sets: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    message: str | None = None
