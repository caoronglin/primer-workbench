"""Thermodynamic analysis service using Primer3 nearest-neighbor calculations."""
from __future__ import annotations

import logging
import math
import os
import threading
from typing import Any

from ..primer3_adapter import get_runner
from ..settings import get_settings

logger = logging.getLogger(__name__)

# Primer3 2.x ThermoAnalysis defaults.  Keeping these in one place prevents the
# web form from silently overriding the library's validated defaults with the
# old (non-divalent, non-dNTP) values.
THERMO_DEFAULTS: dict[str, Any] = {
    "mv_conc": 50.0,
    "dv_conc": 1.5,
    "dntp_conc": 0.6 if os.getenv("PRIMER_LEGACY_DNTP") == "1" else 0.25,
    "dna_conc": 50.0,
    "temp_c": 37.0,
    "dmso_conc": 0.0,
    "dmso_fact": 0.6,
    "formamide_conc": 0.0,
    "annealing_temp_c": -10.0,
    "max_nn_length": 60,
    "max_loop": 30,
    "tm_method": "santalucia",
    "salt_corrections_method": "santalucia",
}

# The 47 C thermodynamic secondary-structure cutoff is the Primer3 default
# (10 C below its default 57 C minimum primer Tm).  The warning band is an
# explicit UI screening band; it is not presented as a probability of failure.
THERMO_THRESHOLDS = {
    "preferred_tm_difference_c": 2.0,
    "warning_tm_difference_c": 5.0,
    # A pair becomes high risk only above the literature-aligned 10 °C bound.
    "max_tm_difference_c": 10.0,
    "max_primer_product_tm_difference_c": 29.0,
    "warning_structure_tm_c": 42.0,
    "max_structure_tm_c": 47.0,
    "warning_end_stability_kcal_per_mol": 7.0,
    "max_end_stability_kcal_per_mol": 9.0,
    # Kept as supplementary dG thresholds for backwards-compatible exports.
    "warning_dg_kcal_per_mol": -3.0,
    "fail_dg_kcal_per_mol": -6.0,
    # Type-specific dG cutoffs used only for the explicit severity field.
    "hairpin_warning_dg_kcal_per_mol": -2.0,
    "homodimer_high_dg_kcal_per_mol": -5.0,
    "heterodimer_high_dg_kcal_per_mol": -10.0,
}

_VALID_THERMO_BASES = set("ACGT")


def _finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _result_value(result: Any, key: str, default: Any = None) -> Any:
    if isinstance(result, dict):
        return result.get(key, default)
    return getattr(result, key, default)


def _dg_kcal(dg: Any) -> float | None:
    number = _finite_number(dg)
    return round(number / 1000.0, 3) if number is not None else None


def _dg_risk(dg_kcal: float | None) -> str:
    """Return supplementary dG risk; Primer3's primary cutoff is structure Tm."""
    if dg_kcal is None:
        return "unknown"
    if dg_kcal < THERMO_THRESHOLDS["fail_dg_kcal_per_mol"]:
        return "high"
    if dg_kcal < THERMO_THRESHOLDS["warning_dg_kcal_per_mol"]:
        return "warning"
    return "pass"


def _structure_risk(structure_found: bool, tm: float | None) -> str:
    """Classify a structure with Primer3's thermodynamic Tm cutoff."""
    if not structure_found:
        return "pass"
    if tm is None:
        return "unknown"
    if tm > THERMO_THRESHOLDS["max_structure_tm_c"]:
        return "high"
    if tm >= THERMO_THRESHOLDS["warning_structure_tm_c"]:
        return "warning"
    return "pass"


def _thermo_to_dict(result: Any) -> dict[str, Any]:
    """Convert a Primer3 ThermoResult to a JSON-ready, auditable dict."""
    structure_found = bool(_result_value(result, "structure_found", False))
    tm = _finite_number(_result_value(result, "tm"))
    dg = _finite_number(_result_value(result, "dg"))
    dg_kcal = _dg_kcal(dg)
    return {
        "structure_found": structure_found,
        "tm": tm,
        "dg": dg,
        "dg_kcal_per_mol": dg_kcal,
        "dh": _finite_number(_result_value(result, "dh")),
        "ds": _finite_number(_result_value(result, "ds")),
        "risk": _structure_risk(structure_found, tm),
        "tm_risk": _structure_risk(structure_found, tm),
        "dg_risk": _dg_risk(dg_kcal),
        "threshold_tm_c": THERMO_THRESHOLDS["max_structure_tm_c"],
        # Explicit availability contract: a report that actually ran carries
        # status "available". See _thermo_unavailable_report for the other side.
        "status": "available",
        "error": None,
    }


def _thermo_unavailable_report(operation: str, exc: Exception | None = None) -> dict[str, Any]:
    """Return the explicit "evidence unavailable" thermodynamic report.

    Semantics (this is the whole point of the helper):
    * ``structure_found is None`` means "not determined"; ``False`` means
      "measured, and no structure was found".  The old failure fallback used
      ``structure_found=False``, which made a *failed* calculation
      indistinguishable from a *successful* clean one once downstream code
      re-derived ``risk``/``value`` from ``structure_found`` alone.
    * ``status`` is ``"available"``, ``"unavailable"`` (the engine reports the
      capability is missing) or ``"error"`` (an unexpected calculation
      failure).  ``error`` carries a machine-readable reason, so callers never
      have to infer the outcome from absent numbers.
    * ``risk``/``tm_risk``/``dg_risk`` are ``"unknown"`` and must not be
      consumed as ``"pass"``.
    """
    details = getattr(exc, "details", {}) or {}
    if exc is None:
        status = "unavailable"
        code = f"{operation}_not_screened"
        message = f"{operation.replace('_', ' ').capitalize()} was not evaluated."
    elif details.get("capability") == "thermodynamics":
        status = "unavailable"
        code = str(details.get("reason", "thermodynamics_unavailable"))
        message = getattr(exc, "message", str(exc))
    else:
        status = "error"
        code = f"{operation}_calculation_failed"
        message = f"{operation.replace('_', ' ').capitalize()} calculation failed."
    return {
        "structure_found": None,
        "tm": None,
        "dg": None,
        "dg_kcal_per_mol": None,
        "dh": None,
        "ds": None,
        "risk": "unknown",
        "tm_risk": "unknown",
        "dg_risk": "unknown",
        "threshold_tm_c": THERMO_THRESHOLDS["max_structure_tm_c"],
        "status": status,
        "error": {"code": code, "message": message},
    }


def _structure_severity(structure_type: str, report: dict[str, Any]) -> str:
    """Return the UI severity using type-specific dG and structural-Tm evidence."""
    risk = report.get("risk", "unknown")
    if risk == "high":
        return "high"
    if not report.get("structure_found"):
        return "ok" if risk == "pass" else "unknown"
    dg = _finite_number(report.get("dg_kcal_per_mol"))
    if structure_type == "hairpin" and dg is not None and dg <= THERMO_THRESHOLDS["hairpin_warning_dg_kcal_per_mol"]:
        return "warning"
    if structure_type == "homodimer" and dg is not None and dg <= THERMO_THRESHOLDS["homodimer_high_dg_kcal_per_mol"]:
        return "high"
    if structure_type == "heterodimer" and dg is not None and dg <= THERMO_THRESHOLDS["heterodimer_high_dg_kcal_per_mol"]:
        return "high"
    return "warning" if risk == "warning" else "ok"


def _clean_sequence(seq: str) -> str:
    """Normalize plain/FASTA-like input without deleting bases."""
    return "".join(str(seq or "").split()).upper()


def _normalise_params(params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Normalize conditions for both direct service callers and API callers."""
    raw = dict(params or {})
    result: dict[str, Any] = {}
    numeric = {
        "mv_conc": float,
        "dv_conc": float,
        "dntp_conc": float,
        "dna_conc": float,
        "temp_c": float,
        "dmso_conc": float,
        "dmso_fact": float,
        "formamide_conc": float,
        "annealing_temp_c": float,
        "max_nn_length": int,
        "max_loop": int,
    }
    for key, converter in numeric.items():
        value = raw.get(key, THERMO_DEFAULTS[key])
        try:
            value = converter(THERMO_DEFAULTS[key] if value is None else value)
        except (TypeError, ValueError):
            value = THERMO_DEFAULTS[key]
        result[key] = value
    result["tm_method"] = str(raw.get("tm_method") or THERMO_DEFAULTS["tm_method"]).lower()
    result["salt_corrections_method"] = str(
        raw.get("salt_corrections_method")
        or raw.get("salt_correction_method")
        or THERMO_DEFAULTS["salt_corrections_method"]
    ).lower()
    return result


def _metadata(params: dict[str, Any]) -> dict[str, Any]:
    return {
        "engine": "Primer3 ThermoAnalysis",
        "primer3_version": "2.3.0",
        "tm_model": params["tm_method"],
        "salt_correction_method": params["salt_corrections_method"],
        "conditions": {
            "mv_conc_mM": params["mv_conc"],
            "dv_conc_mM": params["dv_conc"],
            "dntp_conc_mM": params["dntp_conc"],
            "dna_conc_nM": params["dna_conc"],
            "temp_c": params["temp_c"],
            "dmso_conc_percent": params["dmso_conc"],
            "dmso_factor": params["dmso_fact"],
            "formamide_conc_molar": params["formamide_conc"],
            "annealing_temp_c": params["annealing_temp_c"],
        },
        "nearest_neighbor_max_length": params["max_nn_length"],
        "max_loop": params["max_loop"],
    }


def _empty_single(seq: str, params: dict[str, Any], warning: str, *, invalid: list[str] | None = None) -> dict[str, Any]:
    invalid = invalid or []
    return {
        "sequence": seq,
        "input_valid": not invalid and len(seq) >= 4,
        "invalid_characters": invalid,
        "ambiguous_bases": [base for base in seq if base not in _VALID_THERMO_BASES],
        "tm": None,
        "hairpin_dg": None,
        "hairpin_tm": None,
        "hairpin_structure_found": False,
        "homodimer_dg": None,
        "homodimer_tm": None,
        "homodimer_structure_found": False,
        "hairpin_risk": "unknown",
        "homodimer_risk": "unknown",
        "warnings": [warning],
        "thermo_parameters": _metadata(params),
        "thresholds": dict(THERMO_THRESHOLDS),
    }


def _end_stability_available(report: dict[str, Any]) -> bool:
    """Whether a 3' end-stability report carries usable engine evidence.

    Reports produced before the availability contract existed have no
    ``status`` key; they keep their previous meaning and count as available.
    """
    status = report.get("status")
    return status is None or status == "available"


def _aggregate_structure_found(*values: bool | None) -> bool | None:
    """Combine per-side "structure found" evidence without inventing a value.

    ``True`` dominates (one detected structure is enough to flag the pair),
    then ``None`` (incomplete evidence), then ``False`` (every side measured
    clean).  Folding ``None`` into ``False`` is exactly the dishonesty this
    module avoids.
    """
    if any(value is True for value in values):
        return True
    if any(value is None for value in values):
        return None
    return False


def _end_stability_value(report: dict[str, Any]) -> float | None:
    """Return the positive Primer3 end-disruption energy, or ``None``.

    ``None`` means "not determined" (the measurement is unavailable/failed);
    ``0.0`` is a *measured* result reporting no 3' end interaction.  A report
    whose ``structure_found`` is ``None`` is unavailable and must never be
    collapsed to the measured ``0.0``.
    """
    if not _end_stability_available(report):
        return None
    structure_found = report.get("structure_found")
    if structure_found is None:
        return None
    if structure_found is False:
        return 0.0
    # Primer3 reports duplex dG as a negative binding free energy. Its
    # PRIMER_MAX_END_STABILITY setting is the positive dG for disruption.
    dg = _finite_number(report.get("dg_kcal_per_mol"))
    return round(abs(dg), 3) if dg is not None else None


def _end_stability_risk(report: dict[str, Any]) -> str:
    """Classify 3' end stability; unavailable evidence is never ``pass``."""
    value = _end_stability_value(report)
    if value is None:
        return "unknown"
    if value > THERMO_THRESHOLDS["max_end_stability_kcal_per_mol"]:
        return "high"
    if value > THERMO_THRESHOLDS["warning_end_stability_kcal_per_mol"]:
        return "warning"
    return "pass"


class ThermoService:
    """Accurate Primer3 nearest-neighbor analysis for primers and pairs."""

    def __init__(self, cache_size: int | None = None):
        settings = get_settings()
        self._cache_size = cache_size or settings.thermo_cache_size
        self._cache_hits = 0
        self._cache_misses = 0

    def _params_key(self, **kwargs) -> tuple:
        params = _normalise_params(kwargs)
        return (
            round(params["mv_conc"], 4),
            round(params["dv_conc"], 4),
            round(params["dntp_conc"], 4),
            round(params["dna_conc"], 4),
            round(params["temp_c"], 4),
            round(params["dmso_conc"], 4),
            round(params["dmso_fact"], 4),
            round(params["formamide_conc"], 4),
            round(params["annealing_temp_c"], 4),
            params["max_nn_length"],
            params["max_loop"],
            params["tm_method"],
            params["salt_corrections_method"],
        )

    def analyze_single(self, sequence: str, **params) -> dict[str, Any]:
        """Analyze Tm, hairpin, and homodimer with explicit model metadata."""
        seq = _clean_sequence(sequence)
        conditions = _normalise_params(params)
        invalid = sorted(set(seq) - _VALID_THERMO_BASES)
        if len(seq) < 4:
            return _empty_single(seq, conditions, "Sequence too short for thermodynamics.")
        if invalid:
            return _empty_single(
                seq,
                conditions,
                "Primer3 thermodynamics requires unambiguous A/C/G/T bases; no value was silently inferred.",
                invalid=invalid,
            )

        key = (seq, self._params_key(**conditions))
        cached = self._get_cached(key)
        if cached is not None:
            self._cache_hits += 1
            return cached
        self._cache_misses += 1

        runner = get_runner()
        warnings: list[str] = []
        runner_params = dict(conditions)
        try:
            tm = _finite_number(runner.calc_tm(seq, **runner_params))
        except Exception as exc:
            logger.warning("calc_tm failed for %s: %s", seq[:20], exc)
            tm = None
            warnings.append("Tm calculation was unavailable for the selected conditions.")

        try:
            hairpin = _thermo_to_dict(runner.calc_hairpin(seq, **runner_params))
        except Exception as exc:
            logger.warning("calc_hairpin failed: %s", exc)
            hairpin = _thermo_unavailable_report("hairpin", exc)
            warnings.append("Hairpin calculation was unavailable.")

        try:
            homodimer = _thermo_to_dict(runner.calc_homodimer(seq, **runner_params))
        except Exception as exc:
            logger.warning("calc_homodimer failed: %s", exc)
            homodimer = _thermo_unavailable_report("homodimer", exc)
            warnings.append("Homodimer calculation was unavailable.")

        hairpin["severity"] = _structure_severity("hairpin", hairpin)
        homodimer["severity"] = _structure_severity("homodimer", homodimer)
        for label, report in (("Hairpin", hairpin), ("Homodimer", homodimer)):
            risk = report.get("risk", "unknown")
            if risk == "high":
                warnings.append(
                    f"{label} Tm {float(report.get('tm')):.1f}°C exceeds the Primer3 screening cutoff "
                    f"of {THERMO_THRESHOLDS['max_structure_tm_c']:.0f}°C."
                )
            elif risk == "warning":
                warnings.append(
                    f"{label} Tm {float(report.get('tm')):.1f}°C is close to the Primer3 screening cutoff."
                )

        result = {
            "sequence": seq,
            "input_valid": True,
            "invalid_characters": [],
            "ambiguous_bases": [],
            "tm": tm,
            "hairpin_dg": hairpin.get("dg_kcal_per_mol"),
            "hairpin_tm": hairpin.get("tm"),
            "hairpin_structure_found": hairpin.get("structure_found", False),
            "hairpin_dg_risk": hairpin.get("dg_risk", "unknown"),
            "homodimer_dg": homodimer.get("dg_kcal_per_mol"),
            "homodimer_tm": homodimer.get("tm"),
            "homodimer_structure_found": homodimer.get("structure_found", False),
            "homodimer_dg_risk": homodimer.get("dg_risk", "unknown"),
            "hairpin_risk": hairpin.get("risk", "unknown"),
            "hairpin_severity": hairpin.get("severity", "unknown"),
            "homodimer_risk": homodimer.get("risk", "unknown"),
            "homodimer_severity": homodimer.get("severity", "unknown"),
            "hairpin": hairpin,
            "homodimer": homodimer,
            "warnings": warnings,
            "thermo_parameters": _metadata(conditions),
            "thresholds": dict(THERMO_THRESHOLDS),
        }
        self._put_cached(key, result)
        return result

    def analyze_pair(self, left_seq: str, right_seq: str, product_sequence: str | None = None, **params) -> dict[str, Any]:
        """Analyze both primers, optional product Tm, and structural risks."""
        conditions = _normalise_params(params)
        left = self.analyze_single(left_seq, **conditions)
        right = self.analyze_single(right_seq, **conditions)
        lseq = _clean_sequence(left_seq)
        rseq = _clean_sequence(right_seq)
        warnings = list(left.get("warnings", [])) + list(right.get("warnings", []))

        valid_pair = bool(left.get("input_valid") and right.get("input_valid"))
        # A pair that was never screened must not carry a determined "no
        # structure" (False); the unavailable report keeps it tri-state.
        heterodimer: dict[str, Any] = _thermo_unavailable_report("heterodimer")
        if valid_pair:
            key = (lseq, rseq, self._params_key(**conditions))
            cached = self._get_pair_cached(key)
            if cached is not None:
                self._cache_hits += 1
                heterodimer = cached
            else:
                self._cache_misses += 1
                try:
                    runner = get_runner()
                    heterodimer = _thermo_to_dict(runner.calc_heterodimer(lseq, rseq, **conditions))
                except Exception as exc:
                    logger.warning("calc_heterodimer failed: %s", exc)
                    heterodimer = _thermo_unavailable_report("heterodimer", exc)
                    warnings.append("Heterodimer calculation was unavailable.")
                self._put_pair_cached(key, heterodimer)

        heterodimer["severity"] = _structure_severity("heterodimer", heterodimer)
        heterodimer_dg = heterodimer.get("dg_kcal_per_mol")
        heterodimer_tm = heterodimer.get("tm")
        heterodimer_risk = heterodimer.get("risk", "unknown")
        if heterodimer_risk == "high" and heterodimer_tm is not None:
            warnings.append(f"Heterodimer Tm {float(heterodimer_tm):.1f}°C exceeds the Primer3 screening cutoff.")
        elif heterodimer_risk == "warning" and heterodimer_tm is not None:
            warnings.append(f"Heterodimer Tm {float(heterodimer_tm):.1f}°C is close to the Primer3 screening cutoff.")

        tm_diff = None
        tm_diff_risk = "unknown"
        if left.get("tm") is not None and right.get("tm") is not None:
            tm_diff = round(abs(float(left["tm"]) - float(right["tm"])), 3)
            if tm_diff <= THERMO_THRESHOLDS["preferred_tm_difference_c"]:
                tm_diff_risk = "pass"
            elif tm_diff <= THERMO_THRESHOLDS["max_tm_difference_c"]:
                tm_diff_risk = "warning"
                warnings.append(f"Tm difference {tm_diff:.2f}°C exceeds the preferred 2°C range.")
            else:
                tm_diff_risk = "high"
                warnings.append(f"Tm difference {tm_diff:.2f}°C is large for a shared annealing program.")

        product_tm = None
        primer_product_tm_difference = None
        primer_product_tm_difference_risk = "not_provided"
        product = _clean_sequence(product_sequence or "")
        if product:
            if len(product) >= 4 and not (set(product) - _VALID_THERMO_BASES):
                try:
                    product_tm = _finite_number(get_runner().calc_tm(product, **conditions))
                except Exception as exc:
                    logger.warning("calc_tm failed for product: %s", exc)
                if product_tm is not None and left.get("tm") is not None and right.get("tm") is not None:
                    primer_product_tm_difference = round(max(abs(product_tm - float(left["tm"])), abs(product_tm - float(right["tm"]))), 3)
                    if primer_product_tm_difference > THERMO_THRESHOLDS["max_primer_product_tm_difference_c"]:
                        primer_product_tm_difference_risk = "warning"
                        warnings.append(f"Primer-product Tm difference {primer_product_tm_difference:.2f}°C exceeds 29°C; redesign is recommended.")
                    else:
                        primer_product_tm_difference_risk = "pass"
            else:
                primer_product_tm_difference_risk = "invalid_product"
                warnings.append("Product sequence must contain at least four unambiguous A/C/G/T bases for Tm comparison.")

        # Until a directional calculation succeeds, both reports explicitly
        # record that the evidence is unavailable (structure_found=None)
        # instead of claiming "no structure found". A failed calculation and a
        # successful clean one must never render as the same adjudication.
        end_left = _thermo_unavailable_report("end_stability_left")
        end_right = _thermo_unavailable_report("end_stability_right")
        if valid_pair:
            runner = get_runner()
            try:
                end_left = _thermo_to_dict(runner.calc_end_stability(lseq, rseq, **conditions))
            except Exception as exc:
                logger.warning("calc_end_stability left failed: %s", exc)
                end_left = _thermo_unavailable_report("end_stability_left", exc)
                warnings.append("Left 3′ end stability calculation was unavailable.")
            try:
                end_right = _thermo_to_dict(runner.calc_end_stability(rseq, lseq, **conditions))
            except Exception as exc:
                logger.warning("calc_end_stability right failed: %s", exc)
                end_right = _thermo_unavailable_report("end_stability_right", exc)
                warnings.append("Right 3′ end stability calculation was unavailable.")

        end_left_dg = end_left.get("dg_kcal_per_mol") if valid_pair else None
        end_right_dg = end_right.get("dg_kcal_per_mol") if valid_pair else None
        end_left_value = _end_stability_value(end_left) if valid_pair else None
        end_right_value = _end_stability_value(end_right) if valid_pair else None
        end_left_risk = _end_stability_risk(end_left) if valid_pair else "unknown"
        end_right_risk = _end_stability_risk(end_right) if valid_pair else "unknown"
        end_values = [value for value in (end_left_value, end_right_value) if value is not None]
        end_value = max(end_values) if end_values else None
        end_risks = [end_left_risk, end_right_risk]
        if "high" in end_risks:
            end_risk = "high"
        elif "warning" in end_risks:
            end_risk = "warning"
        elif end_risks and all(risk == "pass" for risk in end_risks):
            end_risk = "pass"
        else:
            end_risk = "unknown"
        for side, value, risk in (("Left", end_left_value, end_left_risk), ("Right", end_right_value, end_right_risk)):
            if risk == "high" and value is not None:
                warnings.append(f"{side} 3′ end stability {value:.2f} kcal/mol exceeds the Primer3Plus screening cutoff of 9 kcal/mol.")
            elif risk == "warning" and value is not None:
                warnings.append(f"{side} 3′ end stability {value:.2f} kcal/mol is close to the screening cutoff.")

        risks = [left.get("hairpin_risk"), left.get("homodimer_risk"), right.get("hairpin_risk"), right.get("homodimer_risk"), heterodimer_risk, tm_diff_risk, end_risk]
        if "high" in risks:
            risk_level = "high"
        elif "warning" in risks:
            risk_level = "warning"
        elif risks and all(risk == "pass" for risk in risks):
            risk_level = "pass"
        else:
            risk_level = "unknown"

        return {
            "left": left,
            "right": right,
            "heterodimer": heterodimer,
            "heterodimer_dg": heterodimer_dg,
            "heterodimer_tm": heterodimer_tm,
            "heterodimer_structure_found": heterodimer.get("structure_found", False),
            "heterodimer_risk": heterodimer_risk,
            "heterodimer_severity": heterodimer.get("severity", "unknown"),
            "tm_diff": tm_diff,
            "tm_diff_risk": tm_diff_risk,
            "product_tm": product_tm,
            "primer_product_tm_difference": primer_product_tm_difference,
            "primer_product_tm_difference_risk": primer_product_tm_difference_risk,
            # Existing negative dG fields are retained for compatibility.
            "end_stability_left": end_left_dg,
            "end_stability_right": end_right_dg,
            # New positive disruption-energy fields follow Primer3's
            # PRIMER_MAX_END_STABILITY definition.
            "end_stability_kcal_per_mol": end_value,
            "end_stability_left_kcal_per_mol": end_left_value,
            "end_stability_right_kcal_per_mol": end_right_value,
            "end_stability_left_structure_found": end_left.get("structure_found"),
            "end_stability_right_structure_found": end_right.get("structure_found"),
            "end_stability_left_risk": end_left_risk,
            "end_stability_right_risk": end_right_risk,
            "end_stability_structure_found": _aggregate_structure_found(
                end_left.get("structure_found"), end_right.get("structure_found")
            ) if valid_pair else None,
            "end_stability_risk": end_risk,
            # Explicit availability so consumers can tell "failed" apart from
            # "screened and clean" without inferring it from missing numbers.
            "end_stability_left_status": end_left.get("status"),
            "end_stability_right_status": end_right.get("status"),
            "end_stability_left_error": end_left.get("error"),
            "end_stability_right_error": end_right.get("error"),
            "end_stability": end_left,
            "end_stability_left_report": end_left,
            "end_stability_right_report": end_right,
            "risk_level": risk_level,
            "warnings": warnings,
            "thermo_parameters": _metadata(conditions),
            "thresholds": dict(THERMO_THRESHOLDS),
        }

    _single_cache: dict[Any, dict[str, Any]] = {}
    _pair_cache: dict[Any, dict[str, Any]] = {}
    _cache_lock = threading.Lock()

    def _get_cached(self, key):
        with self._cache_lock:
            if key in self._single_cache:
                value = self._single_cache.pop(key)
                self._single_cache[key] = value
                return value
        return None

    def _put_cached(self, key, value):
        with self._cache_lock:
            self._single_cache[key] = value
            while len(self._single_cache) > self._cache_size:
                self._single_cache.pop(next(iter(self._single_cache)))

    def _get_pair_cached(self, key):
        with self._cache_lock:
            if key in self._pair_cache:
                value = self._pair_cache.pop(key)
                self._pair_cache[key] = value
                return value
        return None

    def _put_pair_cached(self, key, value):
        with self._cache_lock:
            self._pair_cache[key] = value
            while len(self._pair_cache) > self._cache_size:
                self._pair_cache.pop(next(iter(self._pair_cache)))

    def clear_cache(self):
        with self._cache_lock:
            self._single_cache.clear()
            self._pair_cache.clear()

    @property
    def cache_stats(self) -> dict[str, int]:
        return {
            "hits": self._cache_hits,
            "misses": self._cache_misses,
            "single_cache_size": len(self._single_cache),
            "pair_cache_size": len(self._pair_cache),
        }


_service: ThermoService | None = None


def get_thermo_service() -> ThermoService:
    global _service
    if _service is None:
        _service = ThermoService()
    return _service
