"""Primer pair quality analysis service.

Provides detailed quality assessment of primer pairs including:
- Tm delta classification
- GC clamp check
- Poly-X / poly-N runs
- 3' stability
- Dimer risk (self-dimer, cross-dimer)
- Hairpin risk
- Overall quality score 0-100 with breakdown
"""
from __future__ import annotations

import logging
import re
from typing import Any

from ..errors import ValidationError
from .thermo_service import get_thermo_service, THERMO_THRESHOLDS

logger = logging.getLogger(__name__)

# IUPAC valid bases
VALID_BASES = set("ACGT")

# Quality score weights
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
    if not seq:
        return 0.0
    return (seq.count("G") + seq.count("C")) / len(seq) * 100.0


def _has_gc_clamp(seq: str) -> bool:
    """Check if the last 1-2 bases of 3' end are G or C (GC clamp)."""
    if len(seq) < 2:
        return False
    # At least one of the last 2 bases should be G/C; ideal is both
    last2 = seq[-2:].upper()
    return any(b in "GC" for b in last2)


def _gc_clamp_score(seq: str) -> tuple[float, str]:
    """Return (score_0_1, label) for GC clamp."""
    if len(seq) < 2:
        return 0.0, "fail"
    last2 = seq[-2:].upper()
    gc_count = sum(1 for b in last2 if b in "GC")
    if gc_count == 2:
        return 1.0, "good"  # Strong clamp
    if gc_count == 1:
        return 0.7, "moderate"
    return 0.0, "missing"


def _max_poly_run(seq: str) -> tuple[int, str]:
    """Find the longest mononucleotide run and the base. Returns (length, base)."""
    if not seq:
        return 0, ""
    max_len = 1
    cur_len = 1
    max_base = seq[0]
    for i in range(1, len(seq)):
        if seq[i] == seq[i - 1]:
            cur_len += 1
            if cur_len > max_len:
                max_len = cur_len
                max_base = seq[i]
        else:
            cur_len = 1
    return max_len, max_base


def _poly_x_score(seq: str, max_run: int = 4) -> tuple[float, dict]:
    """Check for excessive mononucleotide runs.

    Returns (score_0_1, {max_run, base, status}).
    """
    run_len, base = _max_poly_run(seq.upper())
    if run_len <= max_run:
        return 1.0, {"max_run": run_len, "base": base, "status": "pass"}
    if run_len <= max_run + 1:
        return 0.5, {"max_run": run_len, "base": base, "status": "warning"}
    return 0.0, {"max_run": run_len, "base": base, "status": "fail"}


def _gc_content_score(gc: float) -> tuple[float, str]:
    """Score GC content (ideal 40-60%)."""
    if 40 <= gc <= 60:
        return 1.0, "ideal"
    if 35 <= gc < 40 or 60 < gc <= 65:
        return 0.7, "acceptable"
    if 30 <= gc < 35 or 65 < gc <= 70:
        return 0.4, "borderline"
    return 0.0, "poor"


def _tm_match_score(tm_diff: float | None) -> tuple[float, str]:
    """Score Tm matching between primers."""
    if tm_diff is None:
        return 0.5, "unknown"
    if tm_diff <= 1.0:
        return 1.0, "excellent"
    if tm_diff <= 2.0:
        return 0.85, "good"
    if tm_diff <= 3.0:
        return 0.5, "warning"
    if tm_diff <= 5.0:
        return 0.25, "poor"
    return 0.0, "fail"


def _length_score(length: int, opt_min: int = 18, opt_max: int = 25) -> tuple[float, str]:
    """Score primer length."""
    if opt_min <= length <= opt_max:
        return 1.0, "ideal"
    if 16 <= length < opt_min or opt_max < length <= 28:
        return 0.7, "acceptable"
    return 0.3, "borderline"


def _dg_score(dg: float | None, warning: float = -3.0, fail: float = -6.0) -> tuple[float, str]:
    """Score a ΔG value (less negative = better)."""
    if dg is None:
        return 0.5, "unknown"
    if dg >= warning:
        return 1.0, "pass"
    if dg >= fail:
        return 0.5, "warning"
    return 0.0, "high"


def _end_stability_score(dg: float | None) -> tuple[float, str]:
    """Score 3' end stability.

    For 3' end, moderate stability is ideal (-4 to -8 kcal/mol):
    - Too stable (more negative than -10): strong binding, may cause mispriming
    - Too weak (less negative than -2): poor anchoring
    """
    if dg is None:
        return 0.5, "unknown"
    if -10 <= dg <= -4:
        return 1.0, "good"
    if -4 < dg <= -2:
        return 0.7, "weak"
    if -12 <= dg < -10:
        return 0.5, "strong"
    return 0.2, "poor"


class QualityService:
    """Detailed primer pair quality analysis."""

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
        **thermo_params,
    ) -> dict[str, Any]:
        """Run full quality analysis on a primer pair.

        Returns dict with per-metric scores, overall score 0-100,
        risk flags, and recommendations.
        """
        # Clean sequences
        left = "".join(left_seq.split()).upper()
        right = "".join(right_seq.split()).upper()

        if len(left) < 10 or len(right) < 10:
            raise ValidationError("Primer sequences must be at least 10 bases long")

        # Compute thermodynamics
        thermo = self._thermo.analyze_pair(left, right, **thermo_params)

        # Use provided TM/GC if available, otherwise from thermo
        l_tm = left_tm if left_tm is not None else thermo["left"].get("tm")
        r_tm = right_tm if right_tm is not None else thermo["right"].get("tm")
        l_gc = left_gc if left_gc is not None else _gc_pct(left)
        r_gc = right_gc if right_gc is not None else _gc_pct(right)

        tm_diff = thermo.get("tm_diff")
        if tm_diff is None and l_tm is not None and r_tm is not None:
            tm_diff = round(abs(float(l_tm) - float(r_tm)), 2)

        try:
            mismatch_rate = float(mismatch_rate)
        except (TypeError, ValueError) as exc:
            raise ValidationError("Mismatch rate must be a number between 0 and 1") from exc
        if not 0.0 <= mismatch_rate <= 1.0:
            raise ValidationError("Mismatch rate must be between 0 and 1")
        mismatch_score = 1.0 - mismatch_rate

        # ---- Per-metric analysis ----
        # Tm match
        tm_score, tm_label = _tm_match_score(tm_diff)

        # GC content (average of left/right)
        l_gc_score, l_gc_label = _gc_content_score(l_gc)
        r_gc_score, r_gc_label = _gc_content_score(r_gc)
        gc_avg_score = (l_gc_score + r_gc_score) / 2

        # GC clamp
        l_clamp_score, l_clamp_label = _gc_clamp_score(left)
        r_clamp_score, r_clamp_label = _gc_clamp_score(right)
        clamp_avg = (l_clamp_score + r_clamp_score) / 2

        # Poly-X runs
        l_poly_score, l_poly_info = _poly_x_score(left)
        r_poly_score, r_poly_info = _poly_x_score(right)
        poly_avg = (l_poly_score + r_poly_score) / 2

        # Length
        l_len_score, l_len_label = _length_score(len(left))
        r_len_score, r_len_label = _length_score(len(right))
        len_avg = (l_len_score + r_len_score) / 2

        # Hairpin
        l_hp_dg = thermo["left"].get("hairpin_dg")
        r_hp_dg = thermo["right"].get("hairpin_dg")
        l_hp_score, l_hp_label = _dg_score(l_hp_dg)
        r_hp_score, r_hp_label = _dg_score(r_hp_dg)
        hp_avg = (l_hp_score + r_hp_score) / 2

        # Homodimer
        l_hd_dg = thermo["left"].get("homodimer_dg")
        r_hd_dg = thermo["right"].get("homodimer_dg")
        l_hd_score, l_hd_label = _dg_score(l_hd_dg)
        r_hd_score, r_hd_label = _dg_score(r_hd_dg)
        hd_avg = (l_hd_score + r_hd_score) / 2

        # Heterodimer
        het_dg = thermo.get("heterodimer_dg")
        het_score, het_label = _dg_score(het_dg)

        # End stability
        es_dg = thermo.get("end_stability_left")
        es_score, es_label = _end_stability_score(es_dg)

        # ---- Weighted overall score ----
        metrics = {
            "mismatch_rate": {
                "score": mismatch_score,
                "label": f"{mismatch_rate * 100:.1f}%",
                "weight": SCORE_WEIGHTS["mismatch_rate"],
                "value": mismatch_rate,
            },
            "tm_match": {"score": tm_score, "label": tm_label, "weight": SCORE_WEIGHTS["tm_match"], "value": tm_diff},
            "gc_content": {
                "score": gc_avg_score,
                "label": f"L:{l_gc_label}/R:{r_gc_label}",
                "weight": SCORE_WEIGHTS["gc_content"],
                "left_gc": round(l_gc, 1),
                "right_gc": round(r_gc, 1),
            },
            "gc_clamp": {
                "score": clamp_avg,
                "label": f"L:{l_clamp_label}/R:{r_clamp_label}",
                "weight": SCORE_WEIGHTS["gc_clamp"],
                "left": l_clamp_label,
                "right": r_clamp_label,
            },
            "poly_x": {
                "score": poly_avg,
                "label": f"L:{l_poly_info['status']}/R:{r_poly_info['status']}",
                "weight": SCORE_WEIGHTS["poly_x"],
                "left": l_poly_info,
                "right": r_poly_info,
            },
            "length": {
                "score": len_avg,
                "label": f"L:{l_len_label}/R:{r_len_label}",
                "weight": SCORE_WEIGHTS["length"],
                "left_len": len(left),
                "right_len": len(right),
            },
            "hairpin": {
                "score": hp_avg,
                "label": f"L:{l_hp_label}/R:{r_hp_label}",
                "weight": SCORE_WEIGHTS["hairpin"],
                "left_dg": l_hp_dg,
                "right_dg": r_hp_dg,
            },
            "homodimer": {
                "score": hd_avg,
                "label": f"L:{l_hd_label}/R:{r_hd_label}",
                "weight": SCORE_WEIGHTS["homodimer"],
                "left_dg": l_hd_dg,
                "right_dg": r_hd_dg,
            },
            "heterodimer": {
                "score": het_score,
                "label": het_label,
                "weight": SCORE_WEIGHTS["heterodimer"],
                "dg": het_dg,
            },
            "end_stability": {
                "score": es_score,
                "label": es_label,
                "weight": SCORE_WEIGHTS["end_stability"],
                "dg": es_dg,
            },
        }

        total_weight = sum(m["weight"] for m in metrics.values())
        weighted_sum = sum(m["score"] * m["weight"] for m in metrics.values())
        overall_score = round(weighted_sum / total_weight * 100, 1) if total_weight > 0 else 0

        # Quality tier
        if overall_score >= 90:
            tier = "excellent"
        elif overall_score >= 75:
            tier = "good"
        elif overall_score >= 60:
            tier = "acceptable"
        else:
            tier = "poor"

        # Generate recommendations
        recommendations = self._generate_recommendations(metrics, left, right)

        return {
            "overall_score": overall_score,
            "quality_tier": tier,
            "metrics": metrics,
            "thermodynamics": thermo,
            "sequences": {
                "left": left,
                "right": right,
                "left_length": len(left),
                "right_length": len(right),
                "left_tm": l_tm,
                "right_tm": r_tm,
                "left_gc": round(l_gc, 1),
                "right_gc": round(r_gc, 1),
                "tm_diff": tm_diff,
            },
            "recommendations": recommendations,
        }

    def _generate_recommendations(self, metrics: dict, left: str, right: str) -> list[str]:
        """Generate human-readable recommendations based on quality issues."""
        recs: list[str] = []

        if metrics["tm_match"]["score"] < 0.5:
            recs.append("Tm difference is large (>3°C). Consider redesigning one primer to bring Tm within 2°C of the other.")
        elif metrics["tm_match"]["score"] < 0.85:
            recs.append("Tm difference is slightly high (2-3°C). Minor adjustment may improve co-annealing.")

        gc = metrics["gc_content"]
        if gc["score"] < 0.5:
            if gc["left_gc"] < 35 or gc["right_gc"] < 35:
                recs.append("GC content is low (<35%) for one or both primers. Consider shifting position to increase GC.")
            if gc["left_gc"] > 65 or gc["right_gc"] > 65:
                recs.append("GC content is high (>65%) for one or both primers. Consider shifting position to reduce GC.")

        clamp = metrics["gc_clamp"]
        if clamp["score"] < 0.5:
            recs.append("One or both primers lack a 3' GC clamp. Adding a G/C at the 3' end improves binding specificity.")

        poly = metrics["poly_x"]
        if poly["score"] < 1.0:
            l_info = poly["left"]
            r_info = poly["right"]
            if l_info["status"] != "pass":
                recs.append(f"Forward primer has a poly-{l_info['base']} run of {l_info['max_run']} bases. Avoid runs > 4 bases.")
            if r_info["status"] != "pass":
                recs.append(f"Reverse primer has a poly-{r_info['base']} run of {r_info['max_run']} bases. Avoid runs > 4 bases.")

        hp = metrics["hairpin"]
        if hp["score"] < 0.5:
            recs.append("Significant hairpin formation detected. Try shifting primer position or avoiding self-complementary regions.")

        hd = metrics["homodimer"]
        if hd["score"] < 0.5:
            recs.append("Strong homodimer formation detected. Redesign primers to reduce self-complementarity at 3' ends.")

        het = metrics["heterodimer"]
        if het["score"] < 0.5:
            recs.append("Strong heterodimer (primer-dimer) risk detected. Redesign one or both primers.")

        mismatch = metrics.get("mismatch_rate")
        if mismatch and mismatch["value"] > 0:
            recs.append(f"Primer mismatch rate is {mismatch['value'] * 100:.1f}%. Lower mismatch rates generally improve target binding.")

        if not recs:
            recs.append("This primer pair passes all quality checks. It is suitable for use.")

        return recs


# Singleton
_service: QualityService | None = None


def get_quality_service() -> QualityService:
    global _service
    if _service is None:
        _service = QualityService()
    return _service
