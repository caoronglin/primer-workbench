"""Primer3 parameter registry and low-level operations."""

import asyncio
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query

from ...errors import ValidationError

router = APIRouter(tags=["primer3"])

_PARAMS_PATH = Path(__file__).parent.parent.parent / "data" / "primer3_params.json"


@lru_cache(maxsize=1)
def _load_params() -> dict[str, Any]:
    """Load parameter registry from JSON file."""
    if _PARAMS_PATH.exists():
        with open(_PARAMS_PATH) as f:
            return json.load(f)
    return _build_default_params()


def _build_default_params() -> dict[str, Any]:
    """Build default parameter registry covering key Primer3 params."""
    categories = [
        {"id": "basic", "name_zh": "基础参数", "name_en": "Basic Parameters", "params": [
            {"key": "PRIMER_NUM_RETURN", "category": "basic", "scope": "global", "value_type": "integer",
             "default_value": 5, "min": 1, "max": 100,
             "description_zh": "返回引物对数量", "description_en": "Number of primer pairs to return"},
            {"key": "PRIMER_PRODUCT_SIZE_RANGE", "category": "basic", "scope": "global", "value_type": "range-list",
             "default_value": [[80, 400]],
             "description_zh": "PCR产物大小范围", "description_en": "PCR product size ranges"},
        ]},
        {"id": "primer_size", "name_zh": "引物长度", "name_en": "Primer Size", "params": [
            {"key": "PRIMER_MIN_SIZE", "category": "primer_size", "scope": "global", "value_type": "integer",
             "default_value": 18, "min": 10, "max": 40,
             "description_zh": "引物最小长度", "description_en": "Minimum primer length"},
            {"key": "PRIMER_OPT_SIZE", "category": "primer_size", "scope": "global", "value_type": "integer",
             "default_value": 20, "min": 10, "max": 40,
             "description_zh": "引物最优长度", "description_en": "Optimum primer length"},
            {"key": "PRIMER_MAX_SIZE", "category": "primer_size", "scope": "global", "value_type": "integer",
             "default_value": 27, "min": 10, "max": 50,
             "description_zh": "引物最大长度", "description_en": "Maximum primer length"},
        ]},
        {"id": "primer_tm", "name_zh": "熔解温度", "name_en": "Melting Temperature", "params": [
            {"key": "PRIMER_MIN_TM", "category": "primer_tm", "scope": "global", "value_type": "number",
             "default_value": 56.0, "min": 30, "max": 80,
             "description_zh": "最小熔解温度(°C)", "description_en": "Minimum Tm (°C)"},
            {"key": "PRIMER_OPT_TM", "category": "primer_tm", "scope": "global", "value_type": "number",
             "default_value": 60.0, "min": 30, "max": 80,
             "description_zh": "最优熔解温度(°C)", "description_en": "Optimum Tm (°C)"},
            {"key": "PRIMER_MAX_TM", "category": "primer_tm", "scope": "global", "value_type": "number",
             "default_value": 64.0, "min": 30, "max": 80,
             "description_zh": "最大熔解温度(°C)", "description_en": "Maximum Tm (°C)"},
        ]},
        {"id": "primer_gc", "name_zh": "GC含量", "name_en": "GC Content", "params": [
            {"key": "PRIMER_MIN_GC", "category": "primer_gc", "scope": "global", "value_type": "number",
             "default_value": 30.0, "min": 0, "max": 100,
             "description_zh": "最小GC含量(%)", "description_en": "Minimum GC content (%)"},
            {"key": "PRIMER_MAX_GC", "category": "primer_gc", "scope": "global", "value_type": "number",
             "default_value": 70.0, "min": 0, "max": 100,
             "description_zh": "最大GC含量(%)", "description_en": "Maximum GC content (%)"},
        ]},
    ]
    total = sum(len(c["params"]) for c in categories)
    return {"categories": categories, "total_params": total, "source": "built-in"}


@router.get("/primer3/params")
async def get_params(category: str | None = Query(None), advanced: bool | None = Query(None)):
    """Get Primer3 parameter registry."""
    data = _load_params()
    if category:
        data["categories"] = [c for c in data["categories"] if c["id"] == category]
    return data


@router.post("/primer3/run")
async def primer3_run(body: dict):
    """Run a supported low-level Primer3 operation.

    This endpoint intentionally validates operation and sequence before dispatch;
    callers receive a normal 4xx response instead of an import/runtime 500.
    """
    operation = str(body.get("operation") or "").strip()
    aliases = {
        "calcTm": "calc_tm",
        "calcHairpinTm": "calc_hairpin_tm",
        "reverseComplement": "reverse_complement",
    }
    operation = aliases.get(operation, operation)
    supported = {
        "engine_info",
        "available_operations",
        "reverse_complement",
        "calc_tm",
        "calc_hairpin_tm",
    }
    if operation not in supported:
        raise ValidationError(f"Unsupported Primer3 API operation: {operation}")

    args = body.get("args") or {}
    if not isinstance(args, dict):
        raise ValidationError("args must be an object")
    if operation == "engine_info":
        from .engine import engine_info

        return await engine_info()
    if operation == "available_operations":
        return {"operations": sorted(supported)}

    sequence = args.get("sequence", body.get("sequence", ""))
    if not isinstance(sequence, str) or not sequence.strip():
        raise ValidationError("sequence is required")
    loop = asyncio.get_running_loop()
    if operation == "reverse_complement":
        from ...services.sequence_service import get_sequence_service

        result = await loop.run_in_executor(
            None,
            get_sequence_service().reverse_complement,
            sequence,
        )
        return {"result": result}

    from ...services.thermo_service import get_thermo_service

    result = await loop.run_in_executor(
        None,
        lambda: get_thermo_service().analyze_single(sequence).get("tm"),
    )
    return {"result": result}
