"""Thermodynamic analysis service."""
from __future__ import annotations

import logging
import math
import threading
from functools import lru_cache
from typing import Any

from ..primer3_adapter import get_runner
from ..settings import get_settings

logger = logging.getLogger(__name__)

THERMO_THRESHOLDS = {
    "max_tm_difference_c": 2.0,
    "warning_dg_kcal_per_mol": -3.0,
    "fail_dg_kcal_per_mol": -6.0,
}


def _finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _dg_kcal(dg: Any) -> float | None:
    number = _finite_number(dg)
    return round(number / 1000.0, 3) if number is not None else None


def _dg_risk(dg_kcal: float | None) -> str:
    if dg_kcal is None:
        return "unknown"
    if dg_kcal < THERMO_THRESHOLDS["fail_dg_kcal_per_mol"]:
        return "high"
    if dg_kcal < THERMO_THRESHOLDS["warning_dg_kcal_per_mol"]:
        return "warning"
    return "pass"


def _thermo_to_dict(result: Any) -> dict[str, Any]:
    """Convert a Primer3 ThermoResult to JSON-ready dict."""
    dg = getattr(result, "dg", None)
    dg_kcal = _dg_kcal(dg)
    return {
        "structure_found": bool(getattr(result, "structure_found", False)),
        "tm": _finite_number(getattr(result, "tm", None)),
        "dg": _finite_number(dg),
        "dg_kcal_per_mol": dg_kcal,
        "dh": _finite_number(getattr(result, "dh", None)),
        "ds": _finite_number(getattr(result, "ds", None)),
        "risk": _dg_risk(dg_kcal),
    }


def _clean_sequence(seq: str) -> str:
    """Lightweight sequence cleaning (uppercase, strip whitespace)."""
    return "".join(seq.split()).upper()


class ThermoService:
    """Thermodynamic calculations for single primers and primer pairs.

    Uses an LRU cache keyed by (sequence, params_tuple) for repeated lookups.
    """

    def __init__(self, cache_size: int | None = None):
        settings = get_settings()
        self._cache_size = cache_size or settings.thermo_cache_size
        # We use a module-level cache function that can be cleared
        self._cache_hits = 0
        self._cache_misses = 0

    def _params_key(self, **kwargs) -> tuple:
        """Build a hashable key from thermo parameters.

        Explicit None values fall back to defaults (same as missing keys).
        """
        def _num(val, default):
            v = kwargs.get(val, default)
            return default if v is None else v
        return (
            round(float(_num("mv_conc", 50.0)), 2),
            round(float(_num("dv_conc", 0.0)), 2),
            round(float(_num("dntp_conc", 0.0)), 2),
            round(float(_num("dna_conc", 50.0)), 2),
            round(float(_num("temp_c", 37.0)), 2),
            int(_num("max_loop", 30)),
        )

    def analyze_single(self, sequence: str, **params) -> dict[str, Any]:
        """Analyze a single primer sequence: Tm, hairpin, homodimer.

        Returns dict matching ThermoResponse schema.
        """
        seq = _clean_sequence(sequence)
        if len(seq) < 4:
            return {
                "tm": None,
                "hairpin_dg": None,
                "hairpin_tm": None,
                "homodimer_dg": None,
                "homodimer_tm": None,
                "hairpin_risk": "unknown",
                "homodimer_risk": "unknown",
                "warnings": ["Sequence too short for thermodynamics."],
            }

        key = (seq, self._params_key(**params))
        cached = self._get_cached(key)
        if cached is not None:
            self._cache_hits += 1
            return cached
        self._cache_misses += 1

        runner = get_runner()
        warnings: list[str] = []

        try:
            tm = _finite_number(runner.calc_tm(seq, **params))
        except Exception as e:
            logger.warning("calc_tm failed for %s: %s", seq[:20], e)
            tm = None

        try:
            hairpin_res = runner.calc_hairpin(seq, **params)
            hairpin = _thermo_to_dict(hairpin_res)
        except Exception as e:
            logger.warning("calc_hairpin failed: %s", e)
            hairpin = {"dg_kcal_per_mol": None, "tm": None, "risk": "unknown"}

        try:
            homodimer_res = runner.calc_homodimer(seq, **params)
            homodimer = _thermo_to_dict(homodimer_res)
        except Exception as e:
            logger.warning("calc_homodimer failed: %s", e)
            homodimer = {"dg_kcal_per_mol": None, "tm": None, "risk": "unknown"}

        hairpin_risk = hairpin.get("risk", "unknown")
        homodimer_risk = homodimer.get("risk", "unknown")

        if hairpin_risk == "high":
            warnings.append(f"Hairpin ΔG {hairpin.get('dg_kcal_per_mol'):.2f} kcal/mol is below -6 kcal/mol.")
        if homodimer_risk == "high":
            warnings.append(f"Homodimer ΔG {homodimer.get('dg_kcal_per_mol'):.2f} kcal/mol is below -6 kcal/mol.")

        result = {
            "tm": tm,
            "hairpin_dg": hairpin.get("dg_kcal_per_mol"),
            "hairpin_tm": hairpin.get("tm"),
            "homodimer_dg": homodimer.get("dg_kcal_per_mol"),
            "homodimer_tm": homodimer.get("tm"),
            "hairpin_risk": hairpin_risk,
            "homodimer_risk": homodimer_risk,
            "warnings": warnings,
        }
        self._put_cached(key, result)
        return result

    def analyze_pair(self, left_seq: str, right_seq: str, **params) -> dict[str, Any]:
        """Analyze a primer pair: individual thermo + heterodimer + Tm difference.

        Returns dict with left, right, heterodimer, tm_diff, etc.
        """
        left = self.analyze_single(left_seq, **params)
        right = self.analyze_single(right_seq, **params)

        lseq = _clean_sequence(left_seq)
        rseq = _clean_sequence(right_seq)

        heterodimer_dg = None
        heterodimer_tm = None
        heterodimer_risk = "unknown"
        warnings = list(left.get("warnings", [])) + list(right.get("warnings", []))

        if len(lseq) >= 4 and len(rseq) >= 4:
            key = (lseq, rseq, self._params_key(**params))
            cached = self._get_pair_cached(key)
            if cached is not None:
                self._cache_hits += 1
                heterodimer_dg, heterodimer_tm, heterodimer_risk = cached
            else:
                self._cache_misses += 1
                try:
                    runner = get_runner()
                    het_res = runner.calc_heterodimer(lseq, rseq, **params)
                    het = _thermo_to_dict(het_res)
                    heterodimer_dg = het.get("dg_kcal_per_mol")
                    heterodimer_tm = het.get("tm")
                    heterodimer_risk = het.get("risk", "unknown")
                except Exception as e:
                    logger.warning("calc_heterodimer failed: %s", e)
                self._put_pair_cached(key, (heterodimer_dg, heterodimer_tm, heterodimer_risk))

        if heterodimer_risk == "high":
            warnings.append(f"Heterodimer ΔG {heterodimer_dg:.2f} kcal/mol is below -6 kcal/mol.")

        # Tm difference
        tm_diff = None
        tm_diff_risk = "unknown"
        if left.get("tm") is not None and right.get("tm") is not None:
            tm_diff = round(abs(float(left["tm"]) - float(right["tm"])), 3)
            if tm_diff <= THERMO_THRESHOLDS["max_tm_difference_c"]:
                tm_diff_risk = "pass"
            elif tm_diff <= THERMO_THRESHOLDS["max_tm_difference_c"] + 3.0:
                tm_diff_risk = "warning"
                warnings.append(f"Tm difference {tm_diff:.2f}°C exceeds 2°C.")
            else:
                tm_diff_risk = "high"
                warnings.append(f"Tm difference {tm_diff:.2f}°C is very large.")

        # End stability
        end_stability_left = None
        end_stability_right = None
        if len(lseq) >= 4 and len(rseq) >= 4:
            try:
                runner = get_runner()
                es = runner.calc_end_stability(lseq, rseq, **params)
                es_dg = getattr(es, "dg", None)
                end_stability_left = _dg_kcal(es_dg)
                # Right end stability is symmetric; use same value for the duplex end
                end_stability_right = end_stability_left
            except Exception:
                pass

        return {
            "left": left,
            "right": right,
            "heterodimer_dg": heterodimer_dg,
            "heterodimer_tm": heterodimer_tm,
            "heterodimer_risk": heterodimer_risk,
            "tm_diff": tm_diff,
            "tm_diff_risk": tm_diff_risk,
            "end_stability_left": end_stability_left,
            "end_stability_right": end_stability_right,
            "warnings": warnings,
        }

    # Simple in-memory LRU caches using dict + insertion order (Python 3.7+)
    _single_cache: dict[Any, dict[str, Any]] = {}
    _pair_cache: dict[Any, tuple] = {}
    _cache_lock = threading.Lock()

    def _get_cached(self, key):
        with self._cache_lock:
            if key in self._single_cache:
                val = self._single_cache.pop(key)
                self._single_cache[key] = val  # mark as recently used
                return val
        return None

    def _put_cached(self, key, value):
        with self._cache_lock:
            self._single_cache[key] = value
            while len(self._single_cache) > self._cache_size:
                # Pop oldest (first inserted)
                self._single_cache.pop(next(iter(self._single_cache)))

    def _get_pair_cached(self, key):
        with self._cache_lock:
            if key in self._pair_cache:
                val = self._pair_cache.pop(key)
                self._pair_cache[key] = val
                return val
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


# Singleton
_service: ThermoService | None = None


def get_thermo_service() -> ThermoService:
    global _service
    if _service is None:
        _service = ThermoService()
    return _service
