"""Primer3 parameter registry schema."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ParamMeta(BaseModel):
    """Metadata for a single Primer3 parameter."""
    key: str
    category: str
    scope: str = Field(..., description="sequence|global|thermo|masking|output")
    value_type: str = Field(..., description="string|number|integer|boolean|range|list|region-list|choice")
    default_value: Any = None
    choices: list[str] | None = None
    min: float | int | None = None
    max: float | int | None = None
    primer3_manual_section: str | None = None
    description_zh: str = ""
    description_en: str = ""
    examples: list[Any] = Field(default_factory=list)
    advanced: bool = False
    deprecated: bool = False
    seq_args: bool = False  # belongs in SEQUENCE_* args


class ParamCategory(BaseModel):
    """Group of related parameters."""
    id: str
    name_zh: str
    name_en: str
    description_zh: str = ""
    description_en: str = ""
    params: list[ParamMeta]
