"""Primer3 parameter registry and low-level operations."""

import asyncio
import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query

from ...errors import ValidationError
from ...input_limits import enforce_text_length
from ...primer3_adapter import get_runner
from ...schemas.thermo import ThermoConditions
from ...services.thermo_service import _thermo_to_dict
from ...workers import get_io_executor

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
             "default_value": 3, "min": 1, "max": 100,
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
    data = copy.deepcopy(_load_params())
    if category:
        data["categories"] = [c for c in data["categories"] if c["id"] == category]
    if advanced is not None:
        data["categories"] = [
            {**category_data, "params": [
                param for param in category_data.get("params", [])
                if bool(param.get("advanced", False)) is advanced
            ]}
            for category_data in data["categories"]
        ]
    data["total_params"] = sum(len(c.get("params", [])) for c in data["categories"])
    data["filters"] = {"category": category, "advanced": advanced}
    return data

@router.post("/primer3/run")
async def primer3_run(body: dict):
    """Run a validated low-level Primer3 utility operation.

    The endpoint exposes the operations implemented by the installed
    primer3-py ThermoAnalysis object instead of routing every request through
    single-primer Tm analysis.  Results are normalized to JSON-safe fields and
    include the exact reaction conditions used by the runner.
    """
    operation = str(body.get("operation") or "").strip()
    aliases = {
        "calcTm": "calc_tm",
        "calcHairpin": "calc_hairpin",
        "calcHairpinTm": "calc_hairpin_tm",
        "calcHomodimer": "calc_homodimer",
        "calcHomodimerTm": "calc_homodimer_tm",
        "calcHeterodimer": "calc_heterodimer",
        "calcHeterodimerTm": "calc_heterodimer_tm",
        "calcEndStability": "calc_end_stability",
        "reverseComplement": "reverse_complement",
    }
    operation = aliases.get(operation, operation)
    supported = {
        "engine_info",
        "available_operations",
        "reverse_complement",
        "calc_tm",
        "calc_hairpin",
        "calc_hairpin_tm",
        "calc_homodimer",
        "calc_homodimer_tm",
        "calc_heterodimer",
        "calc_heterodimer_tm",
        "calc_end_stability",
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

    def clean_arg_sequence(value: Any, label: str) -> str:
        if not isinstance(value, str):
            raise ValidationError(f"{label} is required")
        enforce_text_length(value, label)
        sequence_value = "".join(value.split()).upper()
        if len(sequence_value) < 4:
            raise ValidationError(f"{label} must contain at least 4 bases")
        return sequence_value

    sequence = clean_arg_sequence(args.get("sequence", body.get("sequence", "")), "sequence")
    condition_keys = set(ThermoConditions.model_fields)
    condition_input = {key: args[key] for key in condition_keys if key in args}
    if "salt_correction_method" in args:
        condition_input["salt_correction_method"] = args["salt_correction_method"]
    try:
        conditions = ThermoConditions.model_validate(condition_input).model_dump()
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    def run_operation() -> dict[str, Any]:
        runner = get_runner()
        if operation == "reverse_complement":
            from ...services.sequence_service import get_sequence_service
            return {
                "operation": operation,
                "result": get_sequence_service().reverse_complement(sequence),
            }
        if operation == "calc_tm":
            result: Any = runner.calc_tm(sequence, **conditions)
            return {"operation": operation, "result": float(result), "conditions": conditions}
        if operation in {"calc_hairpin", "calc_hairpin_tm"}:
            raw = runner.calc_hairpin(sequence, **conditions)
        elif operation in {"calc_homodimer", "calc_homodimer_tm"}:
            raw = runner.calc_homodimer(sequence, **conditions)
        else:
            sequence_two = clean_arg_sequence(
                args.get("sequence2", args.get("sequence_2", args.get("right_sequence", ""))),
                "sequence2",
            )
            if operation in {"calc_heterodimer", "calc_heterodimer_tm"}:
                raw = runner.calc_heterodimer(sequence, sequence_two, **conditions)
            else:
                raw = runner.calc_end_stability(sequence, sequence_two, **conditions)
        report = _thermo_to_dict(raw)
        result = report["tm"] if operation.endswith("_tm") else report
        return {
            "operation": operation,
            "result": result,
            "conditions": conditions,
            "thermo_report": report,
        }

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(get_io_executor(), run_operation)
