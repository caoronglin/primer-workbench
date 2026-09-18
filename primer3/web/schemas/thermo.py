"""Thermodynamic analysis request/response schemas."""
from __future__ import annotations

import os
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .common import MAX_REQUEST_SEQUENCE_LENGTH

TmMethod = Literal["santalucia", "breslauer"]
SaltCorrectionMethod = Literal["santalucia", "owczarzy", "schildkraut"]


class ThermoConditions(BaseModel):
    """Primer3-py ThermoAnalysis conditions with safe physical bounds."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    mv_conc: float = Field(default=50.0, ge=0.0, le=1000.0)
    dv_conc: float = Field(default=1.5, ge=0.0, le=100.0)
    dntp_conc: float = Field(default_factory=lambda: 0.6 if os.getenv("PRIMER_LEGACY_DNTP") == "1" else 0.25, ge=0.0, le=100.0)
    dna_conc: float = Field(default=50.0, gt=0.0, le=1_000_000.0)
    dmso_conc: float = Field(default=0.0, ge=0.0, le=20.0)
    dmso_fact: float = Field(default=0.6, gt=0.0, le=2.0)
    formamide_conc: float = Field(default=0.0, ge=0.0, le=10.0)
    annealing_temp_c: float = Field(default=-10.0, ge=-100.0, le=100.0)
    temp_c: float = Field(default=37.0, ge=-20.0, le=100.0)
    max_nn_length: int = Field(default=60, ge=1, le=200)
    max_loop: int = Field(default=30, ge=1, le=100)
    tm_method: TmMethod = "santalucia"
    # Accept both the user-facing singular spelling and Primer3's plural
    # spelling through the alias while keeping one canonical response field.
    salt_corrections_method: SaltCorrectionMethod = Field(
        default="santalucia", alias="salt_correction_method"
    )


class ThermoRequest(ThermoConditions):
    """Single-sequence thermodynamics request."""

    sequence: str = Field(..., min_length=4, max_length=MAX_REQUEST_SEQUENCE_LENGTH)


class PairThermoRequest(ThermoConditions):
    """Pair thermodynamics request."""

    left_sequence: str = Field(..., min_length=4, max_length=MAX_REQUEST_SEQUENCE_LENGTH)
    right_sequence: str = Field(..., min_length=4, max_length=MAX_REQUEST_SEQUENCE_LENGTH)


class ThermoResponse(BaseModel):
    """JSON-ready thermodynamics response; fields are optional for unavailable engines."""

    model_config = ConfigDict(extra="allow")

    sequence: str | None = None
    input_valid: bool = True
    invalid_characters: list[str] = Field(default_factory=list)
    ambiguous_bases: list[str] = Field(default_factory=list)
    tm: float | None = None
    hairpin_dg: float | None = None
    hairpin_tm: float | None = None
    homodimer_dg: float | None = None
    homodimer_tm: float | None = None
    hairpin_risk: str = "unknown"
    homodimer_risk: str = "unknown"
    warnings: list[str] = Field(default_factory=list)
    thermo_parameters: dict = Field(default_factory=dict)
    thresholds: dict = Field(default_factory=dict)
