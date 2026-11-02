"""Evidence-based primer-pair quality and qPCR validation checks."""
from __future__ import annotations

import math
from typing import Any

from ..errors import ValidationError
from .thermo_service import THERMO_THRESHOLDS, get_thermo_service

VALID_BASES = set("ACGT")

# These are transparent screening criteria rather than estimates of PCR
# success. Primer3's thermodynamic cutoff is kept as the authoritative hard
# structure threshold; sequence and assay bands are shown in the response so
# users can audit or override them in a laboratory protocol.
QUALITY_THRESHOLDS: dict[str, Any] = {
    "primer_length_preferred": [18, 25],
    "primer_length_acceptable": [16, 27],
    "gc_preferred_percent": [40, 60],
    "gc_acceptable_percent": [35, 65],
    "primer3_gc_allowed_percent": [20, 80],
    "max_poly_x": 5,
    "tm_difference_preferred_c": 2.0,
    "thermodynamic_structure_tm_c": THERMO_THRESHOLDS["max_structure_tm_c"],
    "end_stability_warning_kcal_per_mol": THERMO_THRESHOLDS["warning_end_stability_kcal_per_mol"],
    "end_stability_max_kcal_per_mol": THERMO_THRESHOLDS["max_end_stability_kcal_per_mol"],
    "qpcr_amplicon_preferred_bp": [70, 220],
    "qpcr_amplicon_acceptable_bp": [50, 300],
    "qpcr_efficiency_preferred_percent": [90, 110],
    "qpcr_r2_preferred": 0.98,
}

SCORE_WEIGHTS = {
    "tm_match": 10,
    "gc_content": 15,
    "gc_clamp": 10,
    "poly_x": 10,
    "length": 5,
    "hairpin": 15,
    "homodimer": 10,
    "heterodimer": 10,
    "end_stability": 5,
    "mismatch_rate": 10,
}


def _gc_pct(seq: str) -> float:
    return (seq.count("G") + seq.count("C")) / len(seq) * 100.0 if seq else 0.0


def _gc_content_score(gc: float) -> tuple[float, str]:
    if 40 <= gc <= 60:
        return 1.0, "ideal"
    if 35 <= gc < 40 or 60 < gc <= 65:
        return 0.7, "acceptable"
    if 20 <= gc < 35 or 65 < gc <= 80:
        return 0.4, "borderline"
    return 0.0, "poor"


def _gc_clamp_score(seq: str) -> tuple[float, str, dict[str, Any]]:
    """Score the 3′ context without treating a GC clamp as a guarantee."""
    if not seq:
        return 0.0, "missing", {"window": "", "gc_count": 0, "terminal_base": None, "terminal_gc_run": 0}
    window = seq[-min(5, len(seq)):]
    gc_count = sum(base in "GC" for base in window)
    terminal_base = seq[-1]
    terminal_gc_run = 0
    for base in reversed(seq):
        if base not in "GC":
            break
        terminal_gc_run += 1
    details = {
        "window": window,
        "gc_count": gc_count,
        "terminal_base": terminal_base,
        "terminal_is_gc": terminal_base in "GC",
        "terminal_gc_run": terminal_gc_run,
    }
    if terminal_gc_run >= 3 or gc_count >= 4:
        return 0.4, "overclamped", details
    if terminal_base in "GC" and 1 <= gc_count <= 2:
        return 1.0, "good", details
    if terminal_base in "GC" or gc_count > 0:
        return 0.7, "moderate", details
    return 0.35, "missing", details


def _max_poly_run(seq: str) -> tuple[int, str]:
    if not seq:
        return 0, ""
    max_len = cur_len = 1
    max_base = seq[0]
    for index in range(1, len(seq)):
        if seq[index] == seq[index - 1]:
            cur_len += 1
            if cur_len > max_len:
                max_len, max_base = cur_len, seq[index]
        else:
            cur_len = 1
    return max_len, max_base


def _max_repeat_run(seq: str, unit_length: int) -> dict[str, Any]:
    """Return the longest tandem repeat of a di-/tri-nucleotide unit."""
    if len(seq) < unit_length * 2:
        return {"unit_length": unit_length, "unit": "", "copies": 0, "length": 0}
    best = {"unit_length": unit_length, "unit": "", "copies": 0, "length": 0}
    for start in range(0, len(seq) - unit_length + 1):
        unit = seq[start:start + unit_length]
        copies = 1
        while seq[start + copies * unit_length:start + (copies + 1) * unit_length] == unit:
            copies += 1
        if copies > best["copies"]:
            best = {"unit_length": unit_length, "unit": unit, "copies": copies, "length": copies * unit_length}
    return best


def _normalised_entropy(seq: str) -> float:
    if not seq:
        return 0.0
    total = len(seq)
    entropy = 0.0
    for base in VALID_BASES:
        count = seq.count(base)
        if count:
            p = count / total
            entropy -= p * math.log2(p)
    return round(entropy / 2.0, 3)  # log2(4) is the maximum for A/C/G/T


def _sequence_features(seq: str) -> dict[str, Any]:
    left_window = seq[:min(5, len(seq))]
    right_window = seq[-min(5, len(seq)):]
    terminal_gc_run = 0
    for base in reversed(seq):
        if base not in "GC":
            break
        terminal_gc_run += 1
    return {
        "gc_5p_percent": round(_gc_pct(left_window), 1),
        "gc_3p_percent": round(_gc_pct(right_window), 1),
        "gc_gradient_3p_minus_5p": round(_gc_pct(right_window) - _gc_pct(left_window), 1),
        "terminal_base": seq[-1] if seq else None,
        "terminal_is_gc": bool(seq and seq[-1] in "GC"),
        "terminal_gc_run": terminal_gc_run,
        "normalised_entropy": _normalised_entropy(seq),
        "max_dinucleotide_repeat": _max_repeat_run(seq, 2),
        "max_trinucleotide_repeat": _max_repeat_run(seq, 3),
    }


def _poly_x_score(seq: str, max_run: int = 5) -> tuple[float, dict[str, Any]]:
    run_len, base = _max_poly_run(seq)
    if run_len <= max_run:
        status = "pass"
        score = 1.0
    elif run_len == max_run + 1:
        status = "warning"
        score = 0.5
    else:
        status = "fail"
        score = 0.0
    info = {
        "max_run": run_len,
        "base": base,
        "status": status,
        "threshold": max_run,
        "max_dinucleotide_repeat": _max_repeat_run(seq, 2),
    }
    return score, info


def _tm_match_score(tm_diff: float | None) -> tuple[float, str]:
    if tm_diff is None:
        return 0.5, "unknown"
    if tm_diff <= 1.0:
        return 1.0, "excellent"
    if tm_diff <= QUALITY_THRESHOLDS["tm_difference_preferred_c"]:
        return 0.85, "good"
    if tm_diff <= 3.0:
        return 0.5, "warning"
    if tm_diff <= 5.0:
        return 0.25, "poor"
    return 0.0, "fail"


def _length_score(length: int) -> tuple[float, str]:
    preferred = QUALITY_THRESHOLDS["primer_length_preferred"]
    acceptable = QUALITY_THRESHOLDS["primer_length_acceptable"]
    if preferred[0] <= length <= preferred[1]:
        return 1.0, "ideal"
    if acceptable[0] <= length <= acceptable[1]:
        return 0.7, "acceptable"
    return 0.3, "borderline"


def _dg_score(dg: float | None) -> tuple[float, str]:
    """Compatibility fallback for thermo test doubles without Tm risk."""
    if dg is None:
        return 0.5, "unknown"
    if dg >= THERMO_THRESHOLDS["warning_dg_kcal_per_mol"]:
        return 1.0, "pass"
    if dg >= THERMO_THRESHOLDS["fail_dg_kcal_per_mol"]:
        return 0.5, "warning"
    return 0.0, "high"


def _risk_score(report: dict[str, Any] | None, dg: float | None = None) -> tuple[float, str]:
    report = report or {}
    risk = report.get("risk")
    if risk in {"pass", "warning", "high", "unknown"}:
        return {"pass": (1.0, "pass"), "warning": (0.5, "warning"), "high": (0.0, "high"), "unknown": (0.5, "unknown")} [risk]
    return _dg_score(dg)


def _end_stability_score(
    value: float | None,
    structure_found: bool | None = None,
    available: bool | None = None,
) -> tuple[float, str]:
    """Score positive Primer3 end-disruption energy against its 9 kcal cutoff.

    Evidence order is deliberate: an unavailable measurement is scored as
    ``unknown`` *before* the "no structure" shortcut, so a failed calculation
    can never inherit the full-weight pass of a clean result. ``available`` is
    the explicit engine-availability flag from the thermo report; ``None``
    means the caller predates that contract and only ``value`` is inspected.
    ``structure_found is None`` means the evidence was not determined.
    """
    if available is False or value is None:
        return 0.5, "unknown"
    if structure_found is False:
        return 1.0, "pass"
    value = abs(float(value))
    if value > QUALITY_THRESHOLDS["end_stability_max_kcal_per_mol"]:
        return 0.0, "high"
    if value > QUALITY_THRESHOLDS["end_stability_warning_kcal_per_mol"]:
        return 0.5, "warning"
    return 1.0, "good"


def _range_check(value: float, preferred: tuple[float, float], acceptable: tuple[float, float]) -> tuple[float, str]:
    if preferred[0] <= value <= preferred[1]:
        return 1.0, "ideal"
    if acceptable[0] <= value <= acceptable[1]:
        return 0.7, "acceptable"
    if acceptable[0] * 0.8 <= value <= acceptable[1] * 1.2:
        return 0.35, "borderline"
    return 0.0, "poor"


def _optional_float(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _optional_bool(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "y", "pass", "clean", "single"}:
            return True
        if lowered in {"false", "0", "no", "n", "fail", "dirty", "multiple"}:
            return False
    return bool(value)


def _validation_check(value: Any, score: float, label: str, *, unit: str | None = None) -> dict[str, Any]:
    return {"value": value, "score": round(score, 3), "label": label, "unit": unit}


def _assay_validation(
    product_size: Any,
    assay_type: str,
    efficiency_percent: Any,
    standard_curve_r2: Any,
    ntc_clean: Any,
    melt_curve_single_peak: Any,
    no_rt_control: Any,
) -> dict[str, Any]:
    assay = str(assay_type or "qpcr").lower()
    if assay not in {"qpcr", "standard_pcr"}:
        assay = "qpcr"
    checks: dict[str, dict[str, Any]] = {}
    size = _optional_float(product_size)
    if size is not None:
        preferred = (70.0, 220.0) if assay == "qpcr" else (100.0, 500.0)
        acceptable = (50.0, 300.0) if assay == "qpcr" else (80.0, 1000.0)
        score, label = _range_check(size, preferred, acceptable)
        checks["amplicon_size"] = _validation_check(round(size, 1), score, label, unit="bp")
    efficiency = _optional_float(efficiency_percent)
    if efficiency is not None:
        score, label = _range_check(efficiency, (90.0, 110.0), (85.0, 115.0))
        checks["efficiency"] = _validation_check(round(efficiency, 2), score, label, unit="%")
    r2 = _optional_float(standard_curve_r2)
    if r2 is not None:
        if r2 >= 0.98:
            score, label = 1.0, "good"
        elif r2 >= 0.95:
            score, label = 0.7, "acceptable"
        elif r2 >= 0.9:
            score, label = 0.35, "borderline"
        else:
            score, label = 0.0, "poor"
        checks["standard_curve_r2"] = _validation_check(round(r2, 4), score, label)
    for key, raw in (("ntc_clean", ntc_clean), ("melt_curve_single_peak", melt_curve_single_peak), ("no_rt_control", no_rt_control)):
        value = _optional_bool(raw)
        if value is not None:
            checks[key] = _validation_check(value, 1.0 if value else 0.0, "pass" if value else "fail")

    provided = len(checks)
    score = round(sum(item["score"] for item in checks.values()) / provided * 100, 1) if provided else None
    if not checks:
        status = "not_provided"
    elif score is not None and score >= 85:
        status = "pass"
    elif score is not None and score >= 60:
        status = "warning"
    else:
        status = "fail"
    return {
        "assay_type": assay,
        "status": status,
        "score": score,
        "checks": checks,
        "provided_count": provided,
        "scope": "optional assay validation; computational primer checks do not replace wet-lab controls",
    }


class QualityService:
    """Detailed, auditable primer-pair and optional qPCR quality analysis."""

    def __init__(self, thermo_service=None):
        self._thermo = thermo_service or get_thermo_service()

    def analyze_pair_quality(
        self,
        left_seq: str,
        right_seq: str,
        left_tm: float | None = None,
        right_tm: float | None = None,
        left_gc: float | None = None,
        right_gc: float | None = None,
        mismatch_rate: float = 0.0,
        product_size: float | None = None,
        product_sequence: str | None = None,
        assay_type: str = "qpcr",
        efficiency_percent: float | None = None,
        standard_curve_r2: float | None = None,
        ntc_clean: bool | None = None,
        melt_curve_single_peak: bool | None = None,
        no_rt_control: bool | None = None,
        **thermo_params,
    ) -> dict[str, Any]:
        """Run sequence, thermodynamic, and optional assay-validation checks."""
        # Accept concise aliases from API clients without passing them to Primer3.
        if efficiency_percent is None:
            efficiency_percent = thermo_params.pop("efficiency", None)
        if standard_curve_r2 is None:
            standard_curve_r2 = thermo_params.pop("r2", None)
        for key in ("product_size", "assay_type", "ntc_clean", "melt_curve_single_peak", "no_rt_control"):
            thermo_params.pop(key, None)

        left = "".join(str(left_seq or "").split()).upper()
        right = "".join(str(right_seq or "").split()).upper()
        if len(left) < 10 or len(right) < 10:
            raise ValidationError("Primer sequences must be at least 10 bases long")
        invalid_left = sorted(set(left) - VALID_BASES)
        invalid_right = sorted(set(right) - VALID_BASES)
        if invalid_left or invalid_right:
            invalid = ", ".join(sorted(set(invalid_left + invalid_right)))
            raise ValidationError(
                f"Thermodynamic quality review requires unambiguous A/C/G/T bases; unsupported base(s): {invalid}"
            )

        thermo = self._thermo.analyze_pair(left, right, product_sequence=product_sequence, **thermo_params)
        l_tm = _optional_float(left_tm) if left_tm is not None else _optional_float(thermo.get("left", {}).get("tm"))
        r_tm = _optional_float(right_tm) if right_tm is not None else _optional_float(thermo.get("right", {}).get("tm"))
        l_gc = _optional_float(left_gc) if left_gc is not None else _gc_pct(left)
        r_gc = _optional_float(right_gc) if right_gc is not None else _gc_pct(right)
        tm_diff = thermo.get("tm_diff")
        if tm_diff is None and l_tm is not None and r_tm is not None:
            tm_diff = round(abs(l_tm - r_tm), 3)
        else:
            tm_diff = _optional_float(tm_diff)

        try:
            mismatch_rate = float(mismatch_rate)
        except (TypeError, ValueError) as exc:
            raise ValidationError("Mismatch rate must be a number between 0 and 1") from exc
        if not 0.0 <= mismatch_rate <= 1.0:
            raise ValidationError("Mismatch rate must be between 0 and 1")

        tm_score, tm_label = _tm_match_score(tm_diff)
        l_gc_score, l_gc_label = _gc_content_score(l_gc or 0.0)
        r_gc_score, r_gc_label = _gc_content_score(r_gc or 0.0)
        l_clamp_score, l_clamp_label, l_clamp_info = _gc_clamp_score(left)
        r_clamp_score, r_clamp_label, r_clamp_info = _gc_clamp_score(right)
        l_poly_score, l_poly_info = _poly_x_score(left)
        r_poly_score, r_poly_info = _poly_x_score(right)
        l_len_score, l_len_label = _length_score(len(left))
        r_len_score, r_len_label = _length_score(len(right))

        left_thermo = thermo.get("left", {})
        right_thermo = thermo.get("right", {})
        l_hp_dg = left_thermo.get("hairpin_dg")
        r_hp_dg = right_thermo.get("hairpin_dg")
        l_hd_dg = left_thermo.get("homodimer_dg")
        r_hd_dg = right_thermo.get("homodimer_dg")
        l_hp_score, l_hp_label = _risk_score(left_thermo.get("hairpin"), l_hp_dg)
        r_hp_score, r_hp_label = _risk_score(right_thermo.get("hairpin"), r_hp_dg)
        l_hd_score, l_hd_label = _risk_score(left_thermo.get("homodimer"), l_hd_dg)
        r_hd_score, r_hd_label = _risk_score(right_thermo.get("homodimer"), r_hd_dg)
        if left_thermo.get("hairpin") is None:
            l_hp_score, l_hp_label = _risk_score({"risk": left_thermo.get("hairpin_risk")}, l_hp_dg)
        if right_thermo.get("hairpin") is None:
            r_hp_score, r_hp_label = _risk_score({"risk": right_thermo.get("hairpin_risk")}, r_hp_dg)
        if left_thermo.get("homodimer") is None:
            l_hd_score, l_hd_label = _risk_score({"risk": left_thermo.get("homodimer_risk")}, l_hd_dg)
        if right_thermo.get("homodimer") is None:
            r_hd_score, r_hd_label = _risk_score({"risk": right_thermo.get("homodimer_risk")}, r_hd_dg)

        het_dg = thermo.get("heterodimer_dg")
        het_report = thermo.get("heterodimer") or {"risk": thermo.get("heterodimer_risk")}
        het_score, het_label = _risk_score(het_report, het_dg)
        end_left_value = _optional_float(thermo.get("end_stability_left_kcal_per_mol"))
        end_right_value = _optional_float(thermo.get("end_stability_right_kcal_per_mol"))
        end_value = _optional_float(thermo.get("end_stability_kcal_per_mol"))
        if end_left_value is None:
            raw_end = _optional_float(thermo.get("end_stability_left"))
            end_left_value = abs(raw_end) if raw_end is not None else None
        if end_right_value is None:
            raw_end = _optional_float(thermo.get("end_stability_right"))
            end_right_value = abs(raw_end) if raw_end is not None else None
        if end_value is None:
            side_values = [value for value in (end_left_value, end_right_value) if value is not None]
            end_value = max(side_values) if side_values else None
        left_found = thermo.get("end_stability_left_structure_found")
        right_found = thermo.get("end_stability_right_structure_found")
        end_found = thermo.get("end_stability_structure_found")
        if left_found is not None or right_found is not None:
            # Keep "not determined" tri-state: one unavailable side must not be
            # folded into the measured False ("no structure found").
            if any(found is True for found in (left_found, right_found)):
                end_found = True
            elif any(found is None for found in (left_found, right_found)):
                end_found = None
            else:
                end_found = False
        # A mixed outcome (one side unavailable) is incomplete evidence, not a
        # clean pass, so it is scored through the same unknown convention.
        left_status = thermo.get("end_stability_left_status")
        right_status = thermo.get("end_stability_right_status")
        end_available: bool | None = None
        if left_status is not None or right_status is not None:
            end_available = all(status == "available" for status in (left_status, right_status))
        end_score, end_label = _end_stability_score(end_value, end_found, end_available)

        metrics = {
            "mismatch_rate": {"score": 1.0 - mismatch_rate, "label": f"{mismatch_rate * 100:.1f}%", "weight": SCORE_WEIGHTS["mismatch_rate"], "value": mismatch_rate},
            "tm_match": {"score": tm_score, "label": tm_label, "weight": SCORE_WEIGHTS["tm_match"], "value": tm_diff},
            "gc_content": {"score": (l_gc_score + r_gc_score) / 2, "label": f"L:{l_gc_label}/R:{r_gc_label}", "weight": SCORE_WEIGHTS["gc_content"], "left_gc": round(l_gc or 0.0, 1), "right_gc": round(r_gc or 0.0, 1)},
            "gc_clamp": {"score": (l_clamp_score + r_clamp_score) / 2, "label": f"L:{l_clamp_label}/R:{r_clamp_label}", "weight": SCORE_WEIGHTS["gc_clamp"], "left": l_clamp_label, "right": r_clamp_label, "left_details": l_clamp_info, "right_details": r_clamp_info},
            "poly_x": {"score": (l_poly_score + r_poly_score) / 2, "label": f"L:{l_poly_info['status']}/R:{r_poly_info['status']}", "weight": SCORE_WEIGHTS["poly_x"], "left": l_poly_info, "right": r_poly_info},
            "length": {"score": (l_len_score + r_len_score) / 2, "label": f"L:{l_len_label}/R:{r_len_label}", "weight": SCORE_WEIGHTS["length"], "left_len": len(left), "right_len": len(right)},
            "hairpin": {"score": (l_hp_score + r_hp_score) / 2, "label": f"L:{l_hp_label}/R:{r_hp_label}", "weight": SCORE_WEIGHTS["hairpin"], "left_dg": l_hp_dg, "right_dg": r_hp_dg, "left_tm": left_thermo.get("hairpin_tm"), "right_tm": right_thermo.get("hairpin_tm")},
            "homodimer": {"score": (l_hd_score + r_hd_score) / 2, "label": f"L:{l_hd_label}/R:{r_hd_label}", "weight": SCORE_WEIGHTS["homodimer"], "left_dg": l_hd_dg, "right_dg": r_hd_dg, "left_tm": left_thermo.get("homodimer_tm"), "right_tm": right_thermo.get("homodimer_tm")},
            "heterodimer": {"score": het_score, "label": het_label, "weight": SCORE_WEIGHTS["heterodimer"], "dg": het_dg, "tm": thermo.get("heterodimer_tm")},
            "end_stability": {"score": end_score, "label": end_label, "weight": SCORE_WEIGHTS["end_stability"], "dg": thermo.get("end_stability_left"), "value": end_value, "left_value": end_left_value, "right_value": end_right_value, "left_risk": thermo.get("end_stability_left_risk"), "right_risk": thermo.get("end_stability_right_risk"), "available": end_available},
        }

        primer_weight = sum(metric["weight"] for metric in metrics.values())
        primer_score = round(sum(metric["score"] * metric["weight"] for metric in metrics.values()) / primer_weight * 100, 1) if primer_weight else 0.0
        validation = _assay_validation(product_size, assay_type, efficiency_percent, standard_curve_r2, ntc_clean, melt_curve_single_peak, no_rt_control)
        if validation["score"] is not None:
            overall_score = round(primer_score * 0.8 + validation["score"] * 0.2, 1)
            score_scope = "primer_plus_assay_validation"
        else:
            overall_score = primer_score
            score_scope = "primer_computational_only"
        if overall_score >= 90:
            tier = "excellent"
        elif overall_score >= 75:
            tier = "good"
        elif overall_score >= 60:
            tier = "acceptable"
        else:
            tier = "poor"

        sequence_features = {"left": _sequence_features(left), "right": _sequence_features(right)}
        recommendations = self._generate_recommendations(metrics, sequence_features, validation)
        return {
            "quality_version": "2.0",
            "overall_score": overall_score,
            "primer_score": primer_score,
            "quality_tier": tier,
            "score_scope": score_scope,
            "metrics": metrics,
            "sequence_features": sequence_features,
            "thermodynamics": thermo,
            "assay_validation": validation,
            "criteria": QUALITY_THRESHOLDS,
            "sequences": {
                "left": left,
                "right": right,
                "left_length": len(left),
                "right_length": len(right),
                "left_tm": l_tm,
                "right_tm": r_tm,
                "left_tm_source": "provided" if left_tm is not None else "primer3",
                "right_tm_source": "provided" if right_tm is not None else "primer3",
                "left_gc": round(l_gc or 0.0, 1),
                "right_gc": round(r_gc or 0.0, 1),
                "tm_diff": tm_diff,
            },
            "recommendations": recommendations,
        }

    def _generate_recommendations(self, metrics: dict[str, Any], features: dict[str, Any], validation: dict[str, Any]) -> list[str]:
        recs: list[str] = []
        tm_match = metrics["tm_match"]
        if tm_match["label"] == "unknown":
            # Tm unavailable: do not assert that the difference exceeds the
            # 2°C range when no difference could be computed at all.
            recs.append(
                "Primer Tm difference could not be computed (Tm was unavailable); "
                "verify both primer Tm values before judging the 2°C window."
            )
        elif tm_match["score"] < 0.5:
            recs.append("Primer Tm difference is above 3°C; redesign one primer or use a validated annealing strategy.")
        elif tm_match["score"] < 0.85:
            recs.append("Primer Tm difference is above the preferred 2°C range; a small redesign may improve co-annealing.")
        gc = metrics["gc_content"]
        if gc["score"] < 0.5:
            if gc["left_gc"] < 35 or gc["right_gc"] < 35:
                recs.append("One or both primers have low GC content (<35%); consider shifting the binding site.")
            if gc["left_gc"] > 65 or gc["right_gc"] > 65:
                recs.append("One or both primers have high GC content (>65%); consider shifting away from GC-rich sequence.")
        clamp = metrics["gc_clamp"]
        if clamp["score"] < 0.5:
            recs.append("The 3′ context is weak or over-clamped; treat this as a screening flag, not a guarantee of specificity.")
        poly = metrics["poly_x"]
        for label, info in (("Forward", poly["left"]), ("Reverse", poly["right"])):
            if info["status"] != "pass":
                recs.append(f"{label} primer has a poly-{info['base']} run of {info['max_run']} bases; Primer3 default MAX_POLY_X is 5.")
            repeat = info["max_dinucleotide_repeat"]
            if repeat["copies"] >= 4:
                recs.append(f"{label} primer contains a {repeat['unit']} tandem repeat ({repeat['copies']} copies); inspect low-complexity binding risk.")
        for label, info in (("Forward", features["left"]), ("Reverse", features["right"])):
            if info["normalised_entropy"] < 0.65:
                recs.append(f"{label} primer has low sequence complexity; verify uniqueness with a reference-based check.")
            if abs(info["gc_gradient_3p_minus_5p"]) > 30:
                recs.append(f"{label} primer has a strong 5′/3′ GC gradient; check local secondary structure and specificity.")
        for key, label in (("hairpin", "Hairpin"), ("homodimer", "Homodimer"), ("heterodimer", "Heterodimer")):
            if metrics[key]["score"] < 0.5:
                recs.append(f"{label} thermodynamic risk is high; redesign to reduce stable complementary structure.")
        if metrics["end_stability"]["score"] < 0.5:
            recs.append("3′ end interaction exceeds the Primer3Plus screening threshold; check primer-dimer formation before ordering.")
        if metrics["mismatch_rate"]["value"] > 0:
            recs.append(f"Reference mismatch rate is {metrics['mismatch_rate']['value'] * 100:.1f}%; confirm the reference allele and 3′ seed separately.")
        if validation["status"] == "fail":
            recs.append("Optional assay validation contains failing checks; do not rely on the computational primer score alone.")
        elif validation["status"] == "warning":
            recs.append("Optional assay validation is incomplete or borderline; repeat with controls and report the raw evidence.")
        if not recs:
            recs.append("No computational risk flags were detected; confirm specificity and wet-lab validation before final use.")
        return recs


_service: QualityService | None = None


def get_quality_service() -> QualityService:
    global _service
    if _service is None:
        _service = QualityService()
    return _service
