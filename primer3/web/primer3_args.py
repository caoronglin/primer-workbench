"""Shared validation for raw Primer3 argument dictionaries.

The typed design request validates its raw seq_args/global_args, but custom
presets and batch params can carry global_args that bypass that schema. This
module centralizes the guard so every path that can reach libprimer3 rejects
the keys that let Primer3 open caller-controlled files.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

DENIED_RAW_ARGS = frozenset({
    "PRIMER_THERMODYNAMIC_PARAMETERS_PATH",
    "PRIMER_MISPRIMING_LIBRARY",
    "PRIMER_MISHYB_LIBRARY",
})
_RAW_REGION_ARGS = frozenset({
    "SEQUENCE_INCLUDED_REGION",
    "SEQUENCE_TARGET",
    "SEQUENCE_EXCLUDED_REGION",
    "SEQUENCE_PRIMER_PAIR_OK_REGION_LIST",
})


def validate_raw_primer3_args(values: Mapping[str, Any] | None, *, context: str = "global_args") -> None:
    """Reject unsafe or unsupported raw Primer3 argument keys.

    Raises ValueError so pydantic validators keep their 422 semantics; callers
    outside a validator must convert it to ValidationError.
    """
    if not values:
        return
    for key in values:
        if not isinstance(key, str) or not key.isupper() or not (key.startswith("PRIMER_") or key.startswith("SEQUENCE_")):
            raise ValueError(f"unsupported raw Primer3 argument in {context}: {key}")
        if key in DENIED_RAW_ARGS or key.endswith(("_PATH", "_FILE", "_LIBRARY")):
            raise ValueError(f"unsafe raw Primer3 argument in {context}: {key}")
        if key in _RAW_REGION_ARGS:
            raise ValueError(f"raw region argument must use typed region fields: {key}")
