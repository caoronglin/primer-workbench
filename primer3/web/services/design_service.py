"""Primer design business logic."""
from __future__ import annotations

import copy
import logging
from typing import Any

from ..errors import ValidationError, Primer3Error, InvalidSequenceError
from ..primer3_adapter import get_runner
from ..repositories.preset_repository import PresetRepository, get_preset_repository

logger = logging.getLogger(__name__)

# Valid DNA bases (uppercase)
VALID_BASES = set("ACGTN")

# Default global args (mirrors analysis.DEFAULT_GLOBAL_ARGS)
DEFAULT_GLOBAL_ARGS: dict[str, Any] = {
    "PRIMER_NUM_RETURN": 5,
    "PRIMER_PRODUCT_SIZE_RANGE": [[80, 400]],
    "PRIMER_MIN_SIZE": 18,
    "PRIMER_OPT_SIZE": 20,
    "PRIMER_MAX_SIZE": 27,
    "PRIMER_MIN_TM": 56.0,
    "PRIMER_OPT_TM": 60.0,
    "PRIMER_MAX_TM": 64.0,
    "PRIMER_MIN_GC": 30.0,
    "PRIMER_MAX_GC": 70.0,
}

# Thermodynamic thresholds
THERMO_THRESHOLDS = {
    "max_tm_difference_c": 2.0,
    "warning_dg_kcal_per_mol": -3.0,
    "fail_dg_kcal_per_mol": -6.0,
}


def clean_sequence(sequence: str) -> str:
    """Normalize FASTA/plain DNA input into uppercase sequence without whitespace or headers."""
    lines = []
    for line in str(sequence).splitlines():
        if line.lstrip().startswith(">"):
            continue
        lines.append(line)
    return "".join("".join(lines).split()).upper()


def clean_sequence_strict(sequence: str) -> tuple[str, list[str]]:
    """Return Primer3-safe sequence plus sorted list of removed invalid characters."""
    cleaned = clean_sequence(sequence)
    removed = sorted(set(cleaned) - VALID_BASES)
    safe = "".join(b for b in cleaned if b in VALID_BASES)
    return safe, removed


def _gc_percent(seq: str) -> float:
    if not seq:
        return 0.0
    gc = seq.count("G") + seq.count("C")
    return gc / len(seq) * 100.0


def _count_invalid(seq: str) -> int:
    return sum(1 for b in seq if b not in VALID_BASES)


def _dg_kcal(dg: Any) -> float | None:
    try:
        if dg is None:
            return None
        return round(float(dg) / 1000.0, 3)
    except (TypeError, ValueError):
        return None


def _dg_risk(dg_kcal: float | None) -> str:
    if dg_kcal is None:
        return "unknown"
    if dg_kcal < THERMO_THRESHOLDS["fail_dg_kcal_per_mol"]:
        return "high"
    if dg_kcal < THERMO_THRESHOLDS["warning_dg_kcal_per_mol"]:
        return "warning"
    return "pass"


def _terminal_gc_score(pair: dict[str, Any]) -> int:
    """Score C/G at both 5′ and 3′ termini of both oligos."""
    score = 0
    for sequence in (pair.get("left_seq") or "", pair.get("right_seq") or ""):
        if sequence:
            score += int(sequence[0].upper() in "CG")
            score += int(sequence[-1].upper() in "CG")
    return score


def _quality_label(penalty: Any) -> str:
    try:
        score = max(0.0, 100.0 - float(penalty))
    except (TypeError, ValueError):
        return "poor"
    if score >= 95.0:
        return "excellent"
    if score >= 85.0:
        return "good"
    if score >= 70.0:
        return "acceptable"
    return "poor"


def _thermo_result_to_dict(result: Any) -> dict[str, Any]:
    """Convert a Primer3 ThermoResult-like object to dict."""
    dg = getattr(result, "dg", None)
    dg_kcal = _dg_kcal(dg)
    return {
        "structure_found": bool(getattr(result, "structure_found", False)),
        "tm": getattr(result, "tm", None),
        "dg": dg,
        "dg_kcal_per_mol": dg_kcal,
        "dh": getattr(result, "dh", None),
        "ds": getattr(result, "ds", None),
        "risk": _dg_risk(dg_kcal),
    }


def _thermo_failure(operation: str, exc: Exception) -> tuple[str, dict[str, str]]:
    """Map a thermo exception to an explicit, safe caller-facing status."""
    details = getattr(exc, "details", {}) or {}
    if isinstance(exc, Primer3Error) and details.get("capability") == "thermodynamics":
        return "unavailable", {
            "code": str(details.get("reason", "thermodynamics_unavailable")),
            "message": getattr(exc, "message", str(exc)),
        }

    logger.warning("Thermodynamic operation %s failed", operation, exc_info=True)
    return "error", {
        "code": f"{operation}_calculation_failed",
        "message": f"{operation.replace('_', ' ').capitalize()} calculation failed.",
    }


def _end_stability_measurement(
    runner, seq1: str, seq2: str, side: str
) -> tuple[float | None, str, dict[str, str] | None]:
    """Calculate one directional 3' end-stability measurement."""
    if not seq1 or not seq2:
        return None, "unavailable", {
            "code": "missing_primer_sequence",
            "message": f"{side.capitalize()} primer end stability requires both primer sequences.",
        }

    operation = f"end_stability_{side}"
    try:
        result = runner.calc_end_stability(seq1, seq2)
    except Exception as exc:
        status, error = _thermo_failure(operation, exc)
        return None, status, error

    raw_dg = result.get("dg") if isinstance(result, dict) else getattr(result, "dg", None)
    dg_kcal = _dg_kcal(raw_dg)
    if dg_kcal is None:
        return None, "unavailable", {
            "code": "end_stability_value_unavailable",
            "message": f"{side.capitalize()} primer end stability did not return a usable dG value.",
        }
    return dg_kcal, "available", None


def _primer_thermo_report(runner, sequence: str) -> dict[str, Any]:
    """Compute single-primer thermo report using runner."""
    cleaned = clean_sequence(sequence)
    try:
        hairpin = _thermo_result_to_dict(runner.calc_hairpin(cleaned))
    except Exception:
        hairpin = {"structure_found": False, "tm": None, "dg": None,
                   "dg_kcal_per_mol": None, "dh": None, "ds": None, "risk": "unknown"}
    try:
        homodimer = _thermo_result_to_dict(runner.calc_homodimer(cleaned))
    except Exception:
        homodimer = {"structure_found": False, "tm": None, "dg": None,
                     "dg_kcal_per_mol": None, "dh": None, "ds": None, "risk": "unknown"}
    try:
        tm = runner.calc_tm(cleaned)
    except Exception:
        tm = None

    risks = [hairpin["risk"], homodimer["risk"]]
    if "high" in risks:
        risk_level = "high"
    elif "warning" in risks:
        risk_level = "warning"
    elif all(r == "pass" for r in risks):
        risk_level = "pass"
    else:
        risk_level = "unknown"

    return {
        "sequence": cleaned,
        "tm": tm,
        "hairpin_dg": hairpin.get("dg_kcal_per_mol"),
        "hairpin_tm": hairpin.get("tm"),
        "homodimer_dg": homodimer.get("dg_kcal_per_mol"),
        "homodimer_tm": homodimer.get("tm"),
        "hairpin_risk": hairpin["risk"],
        "homodimer_risk": homodimer["risk"],
        "risk_level": risk_level,
    }


def _pair_thermo_report(runner, left_seq: str, right_seq: str,
                        left_tm: float | None, right_tm: float | None) -> dict[str, Any]:
    """Compute primer-pair thermo report."""
    if not left_seq or not right_seq:
        _, left_status, left_error = _end_stability_measurement(
            runner, left_seq, right_seq, "left"
        )
        _, right_status, right_error = _end_stability_measurement(
            runner, right_seq, left_seq, "right"
        )
        return {
            "heterodimer_dg": None,
            "heterodimer_tm": None,
            "heterodimer_risk": "unknown",
            "tm_diff": None,
            "tm_diff_risk": "unknown",
            "end_stability_left": None,
            "end_stability_right": None,
            "end_stability_left_status": left_status,
            "end_stability_right_status": right_status,
            "end_stability_left_error": left_error,
            "end_stability_right_error": right_error,
        }
    try:
        heterodimer = _thermo_result_to_dict(runner.calc_heterodimer(left_seq, right_seq))
    except Exception:
        heterodimer = {"dg_kcal_per_mol": None, "tm": None, "risk": "unknown"}

    tm_diff = None
    tm_diff_risk = "unknown"
    if left_tm is not None and right_tm is not None:
        tm_diff = round(abs(float(left_tm) - float(right_tm)), 3)
        if tm_diff <= THERMO_THRESHOLDS["max_tm_difference_c"]:
            tm_diff_risk = "pass"
        elif tm_diff <= THERMO_THRESHOLDS["max_tm_difference_c"] + 3.0:
            tm_diff_risk = "warning"
        else:
            tm_diff_risk = "high"

    # End stability is directional: reverse the arguments for the right
    # primer so both 3' ends are measured independently.
    end_stab_left, left_status, left_error = _end_stability_measurement(
        runner, left_seq, right_seq, "left"
    )
    end_stab_right, right_status, right_error = _end_stability_measurement(
        runner, right_seq, left_seq, "right"
    )

    return {
        "heterodimer_dg": heterodimer.get("dg_kcal_per_mol"),
        "heterodimer_tm": heterodimer.get("tm"),
        "heterodimer_risk": heterodimer.get("risk", "unknown"),
        "tm_diff": tm_diff,
        "tm_diff_risk": tm_diff_risk,
        "end_stability_left": end_stab_left,
        "end_stability_right": end_stab_right,
        "end_stability_left_status": left_status,
        "end_stability_right_status": right_status,
        "end_stability_left_error": left_error,
        "end_stability_right_error": right_error,
    }


def _primer_results_to_pairs(runner, result: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert Primer3 raw result dict into list of PrimerPair dicts matching schema."""
    pair_count = int(result.get("PRIMER_PAIR_NUM_RETURNED", 0) or 0)
    pairs = []
    if pair_count == 0:
        left_count = int(result.get("PRIMER_LEFT_NUM_RETURNED", 0) or 0)
        right_count = int(result.get("PRIMER_RIGHT_NUM_RETURNED", 0) or 0)
        internal_count = int(result.get("PRIMER_INTERNAL_NUM_RETURNED", 0) or 0)
        single_count = max(left_count, right_count, internal_count)
        for idx in range(single_count):
            left_loc = result.get(f"PRIMER_LEFT_{idx}")
            right_loc = result.get(f"PRIMER_RIGHT_{idx}")
            internal_loc = result.get(f"PRIMER_INTERNAL_{idx}")
            left_seq = result.get(f"PRIMER_LEFT_{idx}_SEQUENCE", "")
            right_seq = result.get(f"PRIMER_RIGHT_{idx}_SEQUENCE", "")
            internal_seq = result.get(f"PRIMER_INTERNAL_{idx}_SEQUENCE", "")
            left_start, left_len = (left_loc[0], left_loc[1]) if isinstance(left_loc, (list, tuple)) and len(left_loc) >= 2 else (0, 0)
            right_start, right_len = (right_loc[0], right_loc[1]) if isinstance(right_loc, (list, tuple)) and len(right_loc) >= 2 else (0, 0)
            left_thermo = _primer_thermo_report(runner, left_seq) if left_seq else None
            right_thermo = _primer_thermo_report(runner, right_seq) if right_seq else None
            penalty = result.get(f"PRIMER_LEFT_{idx}_PENALTY") or result.get(f"PRIMER_RIGHT_{idx}_PENALTY") or result.get(f"PRIMER_INTERNAL_{idx}_PENALTY")
            pairs.append({
                "pair_id": idx,
                "left_seq": left_seq,
                "right_seq": right_seq,
                "internal_seq": internal_seq,
                "left_start": left_start,
                "left_length": left_len,
                "right_start": right_start,
                "right_length": right_len,
                "product_size": result.get(f"PRIMER_PAIR_{idx}_PRODUCT_SIZE") or 0,
                "left_tm": result.get(f"PRIMER_LEFT_{idx}_TM"),
                "right_tm": result.get(f"PRIMER_RIGHT_{idx}_TM"),
                "left_gc": result.get(f"PRIMER_LEFT_{idx}_GC_PERCENT"),
                "right_gc": result.get(f"PRIMER_RIGHT_{idx}_GC_PERCENT"),
                "internal_tm": result.get(f"PRIMER_INTERNAL_{idx}_TM"),
                "internal_gc": result.get(f"PRIMER_INTERNAL_{idx}_GC_PERCENT"),
                "pair_penalty": penalty or 0,
                "quality": _quality_label(penalty),
                "left_thermo": left_thermo,
                "right_thermo": right_thermo,
                "pair_thermo": None,
                "compl_any": 0,
                "compl_end": 0,
            })
        if pairs:
            return pairs
    for idx in range(pair_count):
        left_loc = result.get(f"PRIMER_LEFT_{idx}")
        right_loc = result.get(f"PRIMER_RIGHT_{idx}")
        left_start, left_len = (left_loc[0], left_loc[1]) if isinstance(left_loc, (list, tuple)) and len(left_loc) >= 2 else (0, 0)
        right_start, right_len = (right_loc[0], right_loc[1]) if isinstance(right_loc, (list, tuple)) and len(right_loc) >= 2 else (0, 0)

        left_seq = result.get(f"PRIMER_LEFT_{idx}_SEQUENCE", "")
        right_seq = result.get(f"PRIMER_RIGHT_{idx}_SEQUENCE", "")
        left_tm = result.get(f"PRIMER_LEFT_{idx}_TM")
        right_tm = result.get(f"PRIMER_RIGHT_{idx}_TM")
        left_gc = result.get(f"PRIMER_LEFT_{idx}_GC_PERCENT")
        right_gc = result.get(f"PRIMER_RIGHT_{idx}_GC_PERCENT")
        product_size = result.get(f"PRIMER_PAIR_{idx}_PRODUCT_SIZE")
        penalty = result.get(f"PRIMER_PAIR_{idx}_PENALTY")
        compl_any = result.get(f"PRIMER_PAIR_{idx}_COMPL_ANY_TH", 0)
        compl_end = result.get(f"PRIMER_PAIR_{idx}_COMPL_END_TH", 0)

        left_thermo = _primer_thermo_report(runner, left_seq) if left_seq else None
        right_thermo = _primer_thermo_report(runner, right_seq) if right_seq else None
        pair_thermo = _pair_thermo_report(runner, left_seq, right_seq,
                                          left_thermo["tm"] if left_thermo else left_tm,
                                          right_thermo["tm"] if right_thermo else right_tm)

        pairs.append({
            "pair_id": idx,
            "left_seq": left_seq,
            "right_seq": right_seq,
            "left_start": left_start,
            "left_length": left_len,
            "right_start": right_start,
            "right_length": right_len,
            "product_size": product_size,
            "left_tm": left_tm,
            "right_tm": right_tm,
            "left_gc": left_gc,
            "right_gc": right_gc,
            "pair_penalty": penalty,
            "quality": _quality_label(penalty),
            "left_thermo": {
                "sequence": left_seq,
                "tm": left_thermo["tm"] if left_thermo else None,
                "hairpin_dg": left_thermo["hairpin_dg"] if left_thermo else None,
                "hairpin_tm": left_thermo["hairpin_tm"] if left_thermo else None,
                "homodimer_dg": left_thermo["homodimer_dg"] if left_thermo else None,
                "homodimer_tm": left_thermo["homodimer_tm"] if left_thermo else None,
                "hairpin_risk": left_thermo["hairpin_risk"] if left_thermo else "unknown",
                "homodimer_risk": left_thermo["homodimer_risk"] if left_thermo else "unknown",
            } if left_thermo else None,
            "right_thermo": {
                "sequence": right_seq,
                "tm": right_thermo["tm"] if right_thermo else None,
                "hairpin_dg": right_thermo["hairpin_dg"] if right_thermo else None,
                "hairpin_tm": right_thermo["hairpin_tm"] if right_thermo else None,
                "homodimer_dg": right_thermo["homodimer_dg"] if right_thermo else None,
                "homodimer_tm": right_thermo["homodimer_tm"] if right_thermo else None,
                "hairpin_risk": right_thermo["hairpin_risk"] if right_thermo else "unknown",
                "homodimer_risk": right_thermo["homodimer_risk"] if right_thermo else "unknown",
            } if right_thermo else None,
            "pair_thermo": pair_thermo,
            "compl_any": compl_any or 0,
            "compl_end": compl_end or 0,
        })
    return pairs


def _optimization_attempts(base_args: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Generate progressively relaxed parameter sets for auto-optimize."""
    relaxed = dict(base_args)
    relaxed.update({
        "PRIMER_MIN_TM": min(float(relaxed.get("PRIMER_MIN_TM", 56.0)), 54.0),
        "PRIMER_MAX_TM": max(float(relaxed.get("PRIMER_MAX_TM", 64.0)), 68.0),
        "PRIMER_MIN_GC": min(float(relaxed.get("PRIMER_MIN_GC", 30.0)), 20.0),
        "PRIMER_MAX_GC": max(float(relaxed.get("PRIMER_MAX_GC", 70.0)), 80.0),
        "PRIMER_MIN_SIZE": min(int(relaxed.get("PRIMER_MIN_SIZE", 18)), 16),
        "PRIMER_MAX_SIZE": max(int(relaxed.get("PRIMER_MAX_SIZE", 27)), 32),
    })

    wider_product = dict(relaxed)
    existing_ranges = base_args.get("PRIMER_PRODUCT_SIZE_RANGE", [[80, 400]])
    widened = []
    ranges = existing_ranges if isinstance(existing_ranges, list) else [[80, 400]]
    for item in ranges:
        if isinstance(item, (list, tuple)) and len(item) == 2:
            low = max(40, int(item[0]) - 100)
            high = max(low + 40, int(item[1]) + 500)
            widened.append([low, high])
    wider_product["PRIMER_PRODUCT_SIZE_RANGE"] = widened or [[60, 1200]]

    broad = dict(wider_product)
    broad["PRIMER_PRODUCT_SIZE_RANGE"] = [[60, 1200]]

    return [
        ("Relax Tm/GC/Size", relaxed),
        ("Widen product range", wider_product),
        ("Broad fallback", broad),
    ]


def _diff_args(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    changes = []
    for key in sorted(set(before) | set(after)):
        old = before.get(key)
        new = after.get(key)
        if old != new:
            changes.append({"key": key, "before": old, "after": new})
    return changes


def _apply_boundary_protection(seq_args: dict[str, Any], config: dict[str, Any] | None,
                                template_length: int) -> dict[str, Any]:
    """Apply boundary protection: constrain primers to windows flanking targets."""
    settings = config if isinstance(config, dict) else {}
    enabled = bool(settings.get("enabled", True))
    size = int(settings.get("size", 100) or 100)
    if not enabled:
        return {"enabled": False, "size": size, "targets": [],
                "pair_ok_regions": [], "included_region": None,
                "message": "Boundary protection disabled."}

    target_val = seq_args.get("SEQUENCE_TARGET")
    targets = []
    if target_val is None:
        return {"enabled": True, "size": size, "targets": [],
                "pair_ok_regions": [], "included_region": None,
                "message": "Boundary protection enabled but no target specified."}
    if isinstance(target_val, (list, tuple)):
        if len(target_val) == 2 and all(isinstance(v, (int, float)) for v in target_val):
            targets = [[int(target_val[0]), int(target_val[1])]]
        else:
            for item in target_val:
                if isinstance(item, (list, tuple)) and len(item) == 2:
                    targets.append([int(item[0]), int(item[1])])

    pair_ok_regions = []
    included_ranges = []
    for start, length in targets:
        target_end = start + length
        if start < 0 or length <= 0 or target_end > template_length:
            raise ValidationError(
                f"Target region [{start}, {length}] is outside template bounds",
                details={"target": [start, length], "template_length": template_length},
            )
        left_start = max(0, start - size)
        left_len = start - left_start
        right_start = target_end
        right_len = min(size, template_length - right_start)
        if left_len <= 0 or right_len <= 0:
            raise ValidationError(
                "Target is too close to sequence edge for boundary protection",
                details={"target": [start, length], "size": size},
            )
        pair_ok_regions.append([left_start, left_len, right_start, right_len])
        included_ranges.append((left_start, right_start + right_len))

    if included_ranges:
        inc_start = min(s for s, _ in included_ranges)
        inc_end = max(e for _, e in included_ranges)
        existing = seq_args.get("SEQUENCE_INCLUDED_REGION")
        if existing:
            ex_list = list(existing) if isinstance(existing, (list, tuple)) else None
            if ex_list and len(ex_list) == 2:
                ex_start = int(ex_list[0])
                ex_end = ex_start + int(ex_list[1])
                if ex_start <= inc_start and ex_end >= inc_end:
                    pass  # existing is larger, keep it
                else:
                    seq_args["SEQUENCE_INCLUDED_REGION"] = [inc_start, inc_end - inc_start]
            else:
                seq_args["SEQUENCE_INCLUDED_REGION"] = [inc_start, inc_end - inc_start]
        else:
            seq_args["SEQUENCE_INCLUDED_REGION"] = [inc_start, inc_end - inc_start]

    seq_args["SEQUENCE_PRIMER_PAIR_OK_REGION_LIST"] = pair_ok_regions
    return {
        "enabled": True,
        "size": size,
        "targets": targets,
        "pair_ok_regions": pair_ok_regions,
        "included_region": seq_args.get("SEQUENCE_INCLUDED_REGION"),
        "message": f"Boundary protection: {size} bp flanking windows.",
    }


class DesignService:
    """Primer3 design service - orchestrates primer design with preset merging,
    auto-optimization, and thermodynamic analysis."""

    def __init__(self, preset_repo: PresetRepository | None = None):
        self._presets = preset_repo or get_preset_repository()

    def design(self, request_data: dict[str, Any]) -> dict[str, Any]:
        """Run primer design.

        Args:
            request_data: Dict matching PrimerDesignRequest schema fields.

        Returns:
            Dict matching PrimerDesignResponse schema.
        """
        # Extract and clean sequence
        original_sequence = str(request_data.get("sequence", ""))
        display_sequence = clean_sequence(original_sequence)
        strict_bases = request_data.get("strict_bases_only", True)

        if strict_bases:
            sequence, removed_invalid = clean_sequence_strict(original_sequence)
        else:
            sequence = display_sequence
            removed_invalid = sorted(set(display_sequence) - VALID_BASES)

        if not sequence:
            raise InvalidSequenceError("Sequence is empty after cleaning; please provide a valid DNA sequence.")

        # Build global args from preset + defaults + request overrides
        preset_id = request_data.get("preset_id") or "qpcr"
        try:
            preset = self._presets.get_preset(preset_id)
        except Exception:
            preset = self._presets.get_preset("qpcr")
            preset_id = "qpcr"

        global_args: dict[str, Any] = {}
        global_args.update(DEFAULT_GLOBAL_ARGS)
        global_args.update(preset.get("global_args", {}))

        # Apply top-level request fields as global args
        num_return = int(request_data.get("num_return", 5))
        global_args["PRIMER_NUM_RETURN"] = num_return
        global_args["PRIMER_MIN_SIZE"] = int(request_data.get("primer_size_min", global_args.get("PRIMER_MIN_SIZE", 18)))
        global_args["PRIMER_OPT_SIZE"] = int(request_data.get("primer_size_opt", global_args.get("PRIMER_OPT_SIZE", 20)))
        global_args["PRIMER_MAX_SIZE"] = int(request_data.get("primer_size_max", global_args.get("PRIMER_MAX_SIZE", 27)))
        global_args["PRIMER_MIN_TM"] = float(request_data.get("primer_tm_min", global_args.get("PRIMER_MIN_TM", 56.0)))
        global_args["PRIMER_OPT_TM"] = float(request_data.get("primer_tm_opt", global_args.get("PRIMER_OPT_TM", 60.0)))
        global_args["PRIMER_MAX_TM"] = float(request_data.get("primer_tm_max", global_args.get("PRIMER_MAX_TM", 64.0)))
        global_args["PRIMER_MIN_GC"] = float(request_data.get("primer_gc_min", global_args.get("PRIMER_MIN_GC", 30.0)))
        global_args["PRIMER_MAX_GC"] = float(request_data.get("primer_gc_max", global_args.get("PRIMER_MAX_GC", 70.0)))

        product_ranges = request_data.get("product_size_ranges") or [[80, 400]]
        global_args["PRIMER_PRODUCT_SIZE_RANGE"] = [list(r) for r in product_ranges]

        # Overlay raw global_args first; structured workflow controls below remain canonical.
        raw_global = request_data.get("global_args") or {}
        if isinstance(raw_global, dict):
            global_args.update(raw_global)
        # Primer3 bindings require integer flags; Python bools stringify to
        # True/False and are rejected by the native argument parser.
        global_args = {
            key: int(value) if isinstance(value, bool) else value
            for key, value in global_args.items()
        }

        task_mode = request_data.get("task_mode") or "pick_pcr_primers"
        primer_type = request_data.get("primer_type") or "pair"
        global_args["PRIMER_TASK"] = task_mode
        # Primer3 bindings accept 0/1 for pick flags, not Python booleans.
        pick_flags = {
            "pair": (1, 1, 0),
            "left": (1, 0, 0),
            "right": (0, 1, 0),
            "probe": (1, 1, 1),
        }.get(primer_type, (1, 1, 0))
        global_args["PRIMER_PICK_LEFT_PRIMER"] = pick_flags[0]
        global_args["PRIMER_PICK_RIGHT_PRIMER"] = pick_flags[1]
        global_args["PRIMER_PICK_INTERNAL_OLIGO"] = pick_flags[2]

        # Build seq_args
        seq_args: dict[str, Any] = {}
        seq_args.update(request_data.get("seq_args") or {})
        seq_args.setdefault("SEQUENCE_ID", request_data.get("sequence_id") or "primer")
        seq_args["SEQUENCE_TEMPLATE"] = sequence

        # Regions
        included = request_data.get("included_regions") or []
        if included:
            # If multiple, Primer3 expects them interleaved; use last/first as simple approach
            # For multiple regions, SEQUENCE_INCLUDED_REGION can be a flat list
            flat = []
            for r in included:
                if isinstance(r, dict):
                    flat.extend([int(r.get("start", 0)), int(r.get("length", 0))])
                elif isinstance(r, (list, tuple)) and len(r) == 2:
                    flat.extend([int(r[0]), int(r[1])])
            if len(flat) == 2:
                seq_args["SEQUENCE_INCLUDED_REGION"] = flat
            elif len(flat) > 2:
                seq_args["SEQUENCE_INCLUDED_REGION"] = flat

        targets = request_data.get("target_regions") or []
        if targets:
            flat = []
            for r in targets:
                if isinstance(r, dict):
                    flat.extend([int(r.get("start", 0)), int(r.get("length", 0))])
                elif isinstance(r, (list, tuple)) and len(r) == 2:
                    flat.extend([int(r[0]), int(r[1])])
            if len(flat) == 2:
                seq_args["SEQUENCE_TARGET"] = flat
            elif len(flat) > 2:
                seq_args["SEQUENCE_TARGET"] = flat

        excluded = request_data.get("excluded_regions") or []
        if excluded:
            flat = []
            for r in excluded:
                if isinstance(r, dict):
                    flat.extend([int(r.get("start", 0)), int(r.get("length", 0))])
                elif isinstance(r, (list, tuple)) and len(r) == 2:
                    flat.extend([int(r[0]), int(r[1])])
            if len(flat) == 2:
                seq_args["SEQUENCE_EXCLUDED_REGION"] = flat
            elif len(flat) > 2:
                seq_args["SEQUENCE_EXCLUDED_REGION"] = flat

        # Boundary protection
        boundary_summary = _apply_boundary_protection(
            seq_args, request_data.get("boundary_protection"), len(sequence)
        )

        runner = get_runner()
        engine_info = runner.capabilities()

        # Metrics
        metrics = {
            "sequence_length": len(display_sequence),
            "gc_content": round(_gc_percent(display_sequence), 2),
            "invalid_characters": _count_invalid(display_sequence),
            "n_count": display_sequence.count("N"),
            "engine": engine_info.get("backend", "unknown"),
        }

        # Auto-optimize
        auto_optimize = bool(request_data.get("auto_optimize", False))
        result, pairs, optimization, error = self._design_with_optimization(
            runner, seq_args, global_args, auto_optimize
        )

        if pairs and bool(request_data.get("prefer_terminal_gc", False)):
            for pair in pairs:
                pair["terminal_gc_score"] = _terminal_gc_score(pair)
            pairs.sort(key=lambda pair: (-pair.get("terminal_gc_score", 0), float(pair.get("pair_penalty") or 0)))

        if error is not None:
            return {
                "status": "no_primers",
                "pair_count": 0,
                "pairs": [],
                "raw": {"error": error},
                "metrics": metrics,
                "preset_id": preset_id,
                "optimization": optimization,
                "boundary_protection": boundary_summary,
                "engine": engine_info,
                "message": "No primers found. Try relaxing parameters or extending the template.",
            }

        if not pairs:
            suggestions = self._no_primer_suggestions(sequence, result)
            return {
                "status": "no_primers",
                "pair_count": 0,
                "pairs": [],
                "raw": result,
                "metrics": metrics,
                "preset_id": preset_id,
                "optimization": optimization,
                "boundary_protection": boundary_summary,
                "engine": engine_info,
                "message": "No primers found with current parameters.",
                "suggestions": suggestions,
            }

        return {
            "status": "ok",
            "pair_count": len(pairs),
            "pairs": pairs,
            "raw": result,
            "metrics": metrics,
            "preset_id": preset_id,
            "optimization": optimization,
            "boundary_protection": boundary_summary,
            "engine": engine_info,
        }

    def _design_with_optimization(
        self,
        runner,
        seq_args: dict[str, Any],
        global_args: dict[str, Any],
        auto_optimize: bool,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any], str | None]:
        base_args = dict(global_args)
        attempts: list[tuple[str, dict[str, Any]]] = [("current", base_args)]
        if auto_optimize:
            attempts.extend(_optimization_attempts(base_args))

        attempt_results = []
        last_result: dict[str, Any] = {}
        last_error: str | None = None

        for label, args in attempts:
            try:
                result = runner.design_primers(seq_args, args)
                pairs = _primer_results_to_pairs(runner, result)
                last_result = result
                last_error = None
                attempt_results.append({
                    "label": label,
                    "pair_count": len(pairs),
                    "changes": _diff_args(base_args, args),
                })
                if pairs:
                    return result, pairs, {
                        "used": label != "current",
                        "attempts": attempt_results,
                        "selected_label": label,
                        "changes": _diff_args(base_args, args),
                    }, None
            except Exception as exc:
                last_error = str(exc)
                attempt_results.append({
                    "label": label,
                    "pair_count": 0,
                    "error": last_error,
                    "changes": _diff_args(base_args, args),
                })

        return last_result, [], {
            "used": False,
            "attempts": attempt_results,
            "selected_label": None,
            "changes": [],
        }, last_error

    def _no_primer_suggestions(self, sequence: str, raw: dict[str, Any]) -> list[str]:
        suggestions = []
        if len(sequence) < 80:
            suggestions.append("Template is very short; provide at least 80-120 bp of flanking sequence.")
        raw_text = str(raw)
        if "PRODUCT_SIZE_RANGE" in raw_text or "product size" in raw_text.lower():
            suggestions.append("Product size range may not fit the template; try a smaller range.")
        suggestions.extend([
            "Widen the Tm range (e.g., 56-64°C).",
            "Widen the GC range (e.g., 30-70%).",
            "Check that included/target/excluded regions are within template coordinates.",
            "Enable auto_optimize to progressively relax parameters.",
        ])
        return suggestions


# Singleton
_service: DesignService | None = None


def get_design_service() -> DesignService:
    global _service
    if _service is None:
        _service = DesignService()
    return _service
