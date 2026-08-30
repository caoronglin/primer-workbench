"""Auditable 3-prime-end hybridization risk criteria."""
from __future__ import annotations

import os

THREE_PRIME_SEED_LEN = 9
PENTAMER_LEN = 5
DG_EXTEND_THRESHOLD = -9.0


def dg_criterion_enabled() -> bool:
    """Return whether the experimental Delta-G criterion is enabled."""
    return os.getenv("PRIMER_DG_CRITERION", "1") != "0"


def longest_three_prime_match(primer: str, target: str) -> int:
    """Count the longest contiguous match from the 3-prime end."""
    n = min(len(primer), len(target))
    count = 0
    for i in range(1, n + 1):
        if primer[-i].upper() != target[-i].upper():
            break
        count += 1
    return count


def _calc_dg(runner, primer: str, target: str) -> float:
    calculator = getattr(runner, "calc_hybridization_dg", None)
    if callable(calculator):
        value = calculator(primer, target)
    else:
        value = runner.calc_heterodimer(primer, target)
        value = value.get("dg") if isinstance(value, dict) else getattr(value, "dg", value)
    value = float(value)
    return value / 1000.0 if abs(value) > 100 else value


def binding_risk(primer: str, target: str, *, runner, threshold: float = DG_EXTEND_THRESHOLD) -> dict:
    """Evaluate whether a primer/target alignment is extendable."""
    primer = str(primer or "").upper()
    target = str(target or "").upper()
    match_len = longest_three_prime_match(primer, target)
    if match_len == 0:
        return {
            "extendable": False,
            "reason": "three_prime_terminal_mismatch",
            "three_prime_match_len": 0,
            "three_prime_seed_len": THREE_PRIME_SEED_LEN,
            "pentamer_dg_kcal_per_mol": None,
            "dg_threshold_kcal_per_mol": threshold,
            "calibrated": False,
            "risk_score": 0.0,
        }

    pentamer_dg = None
    if match_len >= PENTAMER_LEN:
        pentamer_dg = _calc_dg(runner, primer[-PENTAMER_LEN:], target[-PENTAMER_LEN:])

    extendable = pentamer_dg is not None and pentamer_dg <= threshold
    return {
        "extendable": extendable,
        "reason": None if extendable else "weak_three_prime_binding",
        "three_prime_match_len": match_len,
        "three_prime_seed_len": THREE_PRIME_SEED_LEN,
        "pentamer_dg_kcal_per_mol": pentamer_dg,
        "dg_threshold_kcal_per_mol": threshold,
        "calibrated": False,
        # This is a binary audit indicator, not a calibrated probability.
        "risk_score": 100.0 if extendable else 0.0,
    }
