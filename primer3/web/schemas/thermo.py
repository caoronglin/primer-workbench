"""Thermodynamic analysis schemas."""
from __future__ import annotations

from pydantic import BaseModel, Field


class ThermoRequest(BaseModel):
    """Single-sequence thermodynamics request."""
    sequence: str = Field(..., min_length=4)
    mv_conc: float = 50.0
    dv_conc: float = 0.0
    dntp_conc: float = 0.0
    dna_conc: float = 50.0
    temp_c: float = 37.0
    max_loop: int = 30


class PairThermoRequest(BaseModel):
    """Pair thermodynamics request."""
    left_sequence: str = Field(..., min_length=4)
    right_sequence: str = Field(..., min_length=4)
    mv_conc: float = 50.0
    dv_conc: float = 0.0
    dntp_conc: float = 0.0
    dna_conc: float = 50.0
    temp_c: float = 37.0


class ThermoResponse(BaseModel):
    tm: float | None = None
    hairpin_dg: float | None = None
    hairpin_tm: float | None = None
    homodimer_dg: float | None = None
    homodimer_tm: float | None = None
    hairpin_risk: str = "pass"
    homodimer_risk: str = "pass"
    warnings: list[str] = Field(default_factory=list)
