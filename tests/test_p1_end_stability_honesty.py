"""Evidence-honesty regression tests for 3' end stability and Tm availability.

A failed ``calc_end_stability`` used to leave a fallback whose *adjudication*
fields (``value``/``risk``/``score``) were shaped exactly like a successful
"no structure found" result, so an unavailable measurement was reported as a
full-weight ``pass``.  These tests run the real ``ThermoService`` +
``QualityService`` pipeline against the real Primer3 engine; the stand-in
runner only replaces the targeted method and delegates everything else, so
Tm/hairpin/homodimer/heterodimer and the scoring path stay real.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from primer3.web.primer3_adapter import get_runner
from primer3.web.services.quality_service import QualityService, _end_stability_score
from primer3.web.services.thermo_service import ThermoService

LEFT = "GTAAAACGACGGCCAGT"
RIGHT = "CAGGAAACAGCTATGAC"

# Pre-fix score measured with the real engine for this pair (all evidence
# available).  Pinned so the success path cannot be changed silently.
PRE_FIX_SUCCESS_SCORE = 87.0


class TargetedStandInRunner:
    """Delegate every thermo operation to the real engine except the targets.

    ``fail`` names methods that raise (simulating an engine failure);
    ``replace`` maps a method name to a stand-in callable returning a
    real-shaped result.  Nothing else is faked, so the surrounding pipeline is
    the production one.
    """

    def __init__(self, inner, *, fail=(), replace=None):
        self._inner = inner
        self._fail = frozenset(fail)
        self._replace = dict(replace or {})

    def __getattr__(self, name):
        if name in self._fail:
            def _failed(*args, **kwargs):
                raise RuntimeError(f"simulated {name} failure")
            return _failed
        if name in self._replace:
            return self._replace[name]
        return getattr(self._inner, name)


@pytest.fixture
def real_runner():
    return get_runner()


def _analyze_pair(monkeypatch, runner):
    import primer3.web.services.thermo_service as thermo_service

    monkeypatch.setattr(thermo_service, "get_runner", lambda: runner)
    service = ThermoService(cache_size=8)
    service.clear_cache()
    return QualityService(thermo_service=service).analyze_pair_quality(LEFT, RIGHT)


def _clean_end_stability(*args, **kwargs):
    """A real-shaped Primer3 result: succeeded, and found no 3' interaction."""
    return SimpleNamespace(structure_found=False, tm=0.0, dg=0.0, dh=0.0, ds=0.0)


def test_end_stability_failure_is_unknown_not_a_full_weight_pass(monkeypatch, real_runner):
    baseline = _analyze_pair(monkeypatch, real_runner)
    failed = _analyze_pair(
        monkeypatch, TargetedStandInRunner(real_runner, fail=("calc_end_stability",))
    )

    thermo = failed["thermodynamics"]
    # The failed measurement is explicitly marked unavailable, not "no structure".
    assert thermo["end_stability_left_status"] == "error"
    assert thermo["end_stability_right_status"] == "error"
    assert thermo["end_stability_left_error"]["code"] == "end_stability_left_calculation_failed"
    assert thermo["end_stability_right_error"]["code"] == "end_stability_right_calculation_failed"
    assert thermo["end_stability_left_structure_found"] is None
    assert thermo["end_stability_right_structure_found"] is None
    assert thermo["end_stability_structure_found"] is None
    assert thermo["end_stability_left_kcal_per_mol"] is None
    assert thermo["end_stability_right_kcal_per_mol"] is None
    assert thermo["end_stability_kcal_per_mol"] is None
    assert thermo["end_stability_left_risk"] == "unknown"
    assert thermo["end_stability_right_risk"] == "unknown"
    assert thermo["end_stability_risk"] == "unknown"
    assert thermo["risk_level"] != "pass"
    assert any("unavailable" in warning.lower() for warning in thermo["warnings"])

    metric = failed["metrics"]["end_stability"]
    assert metric["value"] is None
    assert metric["label"] == "unknown"
    assert metric["score"] == 0.5
    assert metric["available"] is False

    assert failed["overall_score"] < baseline["overall_score"]


def test_clean_end_stability_measurement_may_still_pass(monkeypatch, real_runner):
    measured_clean = _analyze_pair(
        monkeypatch,
        TargetedStandInRunner(real_runner, replace={"calc_end_stability": _clean_end_stability}),
    )

    thermo = measured_clean["thermodynamics"]
    assert thermo["end_stability_left_status"] == "available"
    assert thermo["end_stability_right_status"] == "available"
    assert thermo["end_stability_left_structure_found"] is False
    assert thermo["end_stability_structure_found"] is False
    assert thermo["end_stability_left_kcal_per_mol"] == 0.0
    assert thermo["end_stability_risk"] == "pass"
    metric = measured_clean["metrics"]["end_stability"]
    assert metric["label"] == "pass"
    assert metric["score"] == 1.0


def test_end_stability_and_hairpin_failures_share_unknown_semantics(monkeypatch, real_runner):
    end_failed = _analyze_pair(
        monkeypatch, TargetedStandInRunner(real_runner, fail=("calc_end_stability",))
    )
    hairpin_failed = _analyze_pair(
        monkeypatch, TargetedStandInRunner(real_runner, fail=("calc_hairpin",))
    )

    end_metric = end_failed["metrics"]["end_stability"]
    hairpin_metric = hairpin_failed["metrics"]["hairpin"]
    assert end_metric["score"] == hairpin_metric["score"] == 0.5
    assert "unknown" in end_metric["label"]
    assert "unknown" in hairpin_metric["label"]
    assert end_failed["thermodynamics"]["end_stability_risk"] == "unknown"
    assert hairpin_failed["thermodynamics"]["left"]["hairpin_risk"] == "unknown"
    assert "pass" not in end_metric["label"]


def test_hairpin_failure_marks_structure_found_unknown(monkeypatch, real_runner):
    hairpin_failed = _analyze_pair(
        monkeypatch, TargetedStandInRunner(real_runner, fail=("calc_hairpin",))
    )

    left = hairpin_failed["thermodynamics"]["left"]
    assert left["hairpin_structure_found"] is None
    assert left["hairpin"]["structure_found"] is None
    assert left["hairpin"]["status"] == "error"
    assert left["hairpin_risk"] == "unknown"


def test_heterodimer_failure_marks_structure_found_unknown(monkeypatch, real_runner):
    het_failed = _analyze_pair(
        monkeypatch, TargetedStandInRunner(real_runner, fail=("calc_heterodimer",))
    )

    thermo = het_failed["thermodynamics"]
    assert thermo["heterodimer_structure_found"] is None
    assert thermo["heterodimer"]["structure_found"] is None
    assert thermo["heterodimer"]["status"] == "error"
    assert thermo["heterodimer_risk"] == "unknown"
    assert het_failed["metrics"]["heterodimer"]["score"] == 0.5


def test_unavailable_tm_does_not_assert_an_exceeded_range(monkeypatch, real_runner):
    tm_failed = _analyze_pair(
        monkeypatch, TargetedStandInRunner(real_runner, fail=("calc_tm",))
    )

    assert tm_failed["metrics"]["tm_match"]["label"] == "unknown"
    assert tm_failed["metrics"]["tm_match"]["value"] is None
    recommendations = " ".join(tm_failed["recommendations"])
    assert "could not be computed" in recommendations
    # It must not claim a difference it never measured.
    assert "above the preferred 2°C range" not in recommendations
    assert "above 3°C" not in recommendations


def test_end_stability_score_treats_missing_value_as_unknown():
    """The value-is-None branch must be reachable before the no-structure pass."""
    assert _end_stability_score(None, False) == (0.5, "unknown")
    assert _end_stability_score(None, None) == (0.5, "unknown")
    assert _end_stability_score(None, False, False) == (0.5, "unknown")
    # A measured "no structure" result is still a legitimate pass.
    assert _end_stability_score(0.0, False) == (1.0, "pass")
    assert _end_stability_score(0.0, False, True) == (1.0, "pass")
    # Engine-reported unavailability always wins over a zero value.
    assert _end_stability_score(0.0, False, False) == (0.5, "unknown")


def test_fully_available_evidence_keeps_the_pre_fix_score(monkeypatch, real_runner):
    first = _analyze_pair(monkeypatch, real_runner)
    second = _analyze_pair(monkeypatch, real_runner)

    assert first["overall_score"] == second["overall_score"] == PRE_FIX_SUCCESS_SCORE
    assert first["metrics"]["end_stability"]["score"] == 1.0
    assert first["metrics"]["end_stability"]["label"] == "good"
