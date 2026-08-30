"""Specificity request schemas."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class BowtieSpecificityRequest(BaseModel):
    """Bowtie 1 mismatch scoring request."""

    genome_id: str = Field(..., min_length=64, max_length=64, pattern=r"^[0-9a-fA-F]{64}$")
    pairs: list[dict[str, Any]] = Field(..., min_length=1, max_length=200)
    max_mismatches: int = Field(default=3, ge=0, le=3)
    window_size: int = Field(default=10000, ge=1000, le=10000)
    seqid: str | None = Field(default=None, min_length=1, max_length=255)
    position: int | None = Field(default=None, ge=1)
    site_limit: int = Field(default=100, ge=1, le=100)
    max_amplicon_length: int = Field(default=2000, ge=1, le=100000)


class BlastSpecificityRequest(BaseModel):
    """Primer-BLAST-style genome specificity request."""

    genome_id: str = Field(..., min_length=64, max_length=64, pattern=r"^[0-9a-fA-F]{64}$")
    pairs: list[dict[str, Any]] = Field(..., min_length=1, max_length=200)
    max_mismatches: int = Field(default=2, ge=0, le=5)
    max_gaps: int = Field(default=1, ge=0, le=1)
    word_size: int = Field(default=7, ge=4, le=20)
    evalue: float = Field(default=1000, gt=0, le=1_000_000)
    site_limit: int = Field(default=100, ge=1, le=1000)
    max_amplicon_length: int = Field(default=2000, ge=1, le=100000)
    min_amplicon_length: int = Field(default=1, ge=1, le=100000)
    threads: int = Field(default=1, ge=1, le=16)
    max_hsps: int = Field(default=3, ge=1, le=10)
    query_coverage: float = Field(default=100.0, ge=90.0, le=100.0)
    dust: Literal["no", "yes"] = "no"
    strand: Literal["both", "plus", "minus"] = "both"

    @model_validator(mode="after")
    def validate_amplicon_bounds(self):
        if self.min_amplicon_length > self.max_amplicon_length:
            raise ValueError("min_amplicon_length must not exceed max_amplicon_length")
        return self
