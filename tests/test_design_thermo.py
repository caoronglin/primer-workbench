"""Regression tests for backend thermo capability and pair reports."""
from types import SimpleNamespace

import pytest

from primer3.web.errors import Primer3Error
from primer3.web.primer3_adapter import SubprocessRunner
from primer3.web.services.design_service import _pair_thermo_report


class DirectionalRunner:
    def __init__(self):
        self.end_stability_calls = []

    def calc_heterodimer(self, seq1, seq2):
        return SimpleNamespace(
            structure_found=False,
            tm=50.0,
            dg=-3000.0,
            dh=None,
            ds=None,
        )

    def calc_end_stability(self, seq1, seq2):
        self.end_stability_calls.append((seq1, seq2))
        dg = -1250.0 if seq1 == "LEFT" else -2500.0
        return SimpleNamespace(dg=dg)


def test_pair_thermo_reports_both_directional_end_stabilities():
    runner = DirectionalRunner()

    report = _pair_thermo_report(runner, "LEFT", "RIGHT", 60.0, 61.0)

    assert runner.end_stability_calls == [("LEFT", "RIGHT"), ("RIGHT", "LEFT")]
    assert report["end_stability_left"] == -1.25
    assert report["end_stability_right"] == -2.5
    assert report["end_stability_left_status"] == "available"
    assert report["end_stability_right_status"] == "available"
    assert report["end_stability_left_error"] is None
    assert report["end_stability_right_error"] is None


class CapabilityUnavailableRunner(DirectionalRunner):
    def calc_end_stability(self, seq1, seq2):
        raise Primer3Error(
            "Thermo unavailable",
            details={
                "capability": "thermodynamics",
                "reason": "subprocess_thermo_not_supported",
            },
        )


def test_pair_thermo_exposes_capability_unavailable_errors():
    report = _pair_thermo_report(
        CapabilityUnavailableRunner(), "LEFT", "RIGHT", 60.0, 61.0
    )

    assert report["end_stability_left"] is None
    assert report["end_stability_right"] is None
    assert report["end_stability_left_status"] == "unavailable"
    assert report["end_stability_right_status"] == "unavailable"
    assert (
        report["end_stability_left_error"]["code"]
        == "subprocess_thermo_not_supported"
    )
    assert (
        report["end_stability_right_error"]["code"]
        == "subprocess_thermo_not_supported"
    )


class PartialFailureRunner(DirectionalRunner):
    def calc_end_stability(self, seq1, seq2):
        self.end_stability_calls.append((seq1, seq2))
        if seq1 == "RIGHT":
            raise RuntimeError("simulated native failure")
        return SimpleNamespace(dg=-1250.0)


def test_pair_thermo_exposes_unexpected_end_stability_errors():
    report = _pair_thermo_report(
        PartialFailureRunner(), "LEFT", "RIGHT", 60.0, 61.0
    )

    assert report["end_stability_left"] == -1.25
    assert report["end_stability_left_status"] == "available"
    assert report["end_stability_right"] is None
    assert report["end_stability_right_status"] == "error"
    assert (
        report["end_stability_right_error"]["code"]
        == "end_stability_right_calculation_failed"
    )


@pytest.mark.parametrize(
    ("method_name", "args"),
    [
        ("calc_tm", ("LEFT",)),
        ("calc_hairpin", ("LEFT",)),
        ("calc_homodimer", ("LEFT",)),
        ("calc_heterodimer", ("LEFT", "RIGHT")),
        ("calc_end_stability", ("LEFT", "RIGHT")),
    ],
)
def test_subprocess_runner_reports_thermo_capability_without_bindings(
    monkeypatch, method_name, args
):
    import primer3.web.primer3_adapter as adapter

    monkeypatch.setattr(adapter, "_bindings_available", False)
    runner = SubprocessRunner(core_path="/does/not/exist")

    capabilities = runner.capabilities()
    assert capabilities["backend"] == "subprocess"
    assert capabilities["thermodynamics"] is False
    assert (
        capabilities["thermodynamics_reason"]
        == "subprocess_thermo_not_supported"
    )

    with pytest.raises(Primer3Error) as raised:
        getattr(runner, method_name)(*args)

    error = raised.value
    assert error.details["capability"] == "thermodynamics"
    assert error.details["operation"] == method_name
    assert error.details["runner"] == "subprocess"
    assert error.details["reason"] == "subprocess_thermo_not_supported"
