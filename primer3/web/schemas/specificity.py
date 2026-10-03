"""Specificity request schemas."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

MAX_SPECIFICITY_PRIMER_LENGTH = 1000
MAX_SPECIFICITY_PAIR_PAYLOAD_CHARS = 10_000_000


def _validate_specificity_pairs(pairs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bound nested pair data without materializing another large JSON string."""
    total = 0

    def count(value: Any) -> None:
        nonlocal total
        if isinstance(value, str):
            total += len(value)
        elif isinstance(value, dict):
            total += len(value) * 2
            for key, item in value.items():
                count(key)
                count(item)
        elif isinstance(value, (list, tuple)):
            total += len(value)
            for item in value:
                count(item)
        elif value is not None:
            total += 16
        if total > MAX_SPECIFICITY_PAIR_PAYLOAD_CHARS:
            raise ValueError(
                f"specificity pair payload must not exceed {MAX_SPECIFICITY_PAIR_PAYLOAD_CHARS} characters"
            )

    try:
        count(pairs)
    except RecursionError as exc:
        raise ValueError("specificity pair payload nesting is too deep") from exc
    for index, pair in enumerate(pairs):
        for key in ("left_sequence", "left_seq", "right_sequence", "right_seq"):
            sequence = pair.get(key)
            if sequence is None:
                continue
            if not isinstance(sequence, str):
                raise ValueError(f"pair {index + 1} {key} must be a string")
            if len(sequence) > MAX_SPECIFICITY_PRIMER_LENGTH:
                raise ValueError(
                    f"pair {index + 1} {key} must not exceed {MAX_SPECIFICITY_PRIMER_LENGTH} bases"
                )
    return pairs


class _BoundedSpecificityPairsModel(BaseModel):
    @field_validator("pairs", check_fields=False)
    @classmethod
    def validate_pair_payload(cls, value: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return _validate_specificity_pairs(value)


class BowtieSpecificityRequest(_BoundedSpecificityPairsModel):
    """Bowtie 1 mismatch scoring request."""

    genome_id: str = Field(..., min_length=1, max_length=200, description="Canonical reference ID or a uniquely resolvable legacy display name")
    pairs: list[dict[str, Any]] = Field(..., min_length=1, max_length=200)
    max_mismatches: int = Field(default=3, ge=0, le=3)
    window_size: int = Field(default=10000, ge=1000, le=10000)
    seqid: str | None = Field(default=None, min_length=1, max_length=255)
    position: int | None = Field(default=None, ge=1)
    site_limit: int = Field(default=100, ge=1, le=100)
    max_amplicon_length: int = Field(default=2000, ge=1, le=100000)


class LegacyGenomeSpecificityRequest(_BoundedSpecificityPairsModel):
    """Bounded form-compatible payload for the legacy local-scan endpoint."""

    genome_id: str = Field(..., min_length=1, max_length=200)
    pairs: list[dict[str, Any]] = Field(..., min_length=1, max_length=200)
    max_mismatches: int = Field(default=0, ge=0, le=5)


class BlastSpecificityRequest(_BoundedSpecificityPairsModel):
    """Primer-BLAST-style genome specificity request."""

    genome_id: str = Field(..., min_length=1, max_length=200, description="Canonical reference ID or a uniquely resolvable legacy display name")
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
