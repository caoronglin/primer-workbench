from primer3.web.thermo.hybridization import binding_risk, dg_criterion_enabled, longest_three_prime_match


class Runner:
    def __init__(self, dg):
        self.dg = dg
        self.calls = []

    def calc_hybridization_dg(self, primer, target):
        self.calls.append((primer, target))
        return self.dg


def test_longest_three_prime_match_counts_from_terminal_base():
    assert longest_three_prime_match("ACGTT", "GGATT") == 2
    assert longest_three_prime_match("ACGTA", "GGGTT") == 0


def test_terminal_mismatch_is_not_extendable_and_skips_dg():
    runner = Runner(-12000)
    result = binding_risk("ACGTA", "GGGTT", runner=runner)
    assert result["extendable"] is False
    assert result["reason"] == "three_prime_terminal_mismatch"
    assert runner.calls == []
    assert result["risk_score"] == 0.0


def test_pentamer_dg_reports_heuristic_extendability():
    runner = Runner(-12000)
    result = binding_risk("AACGT", "GAACGT", runner=runner)
    assert result["extendable"] is True
    assert result["pentamer_dg_kcal_per_mol"] == -12.0
    assert result["calibrated"] is False
    assert result["risk_score"] == 100.0
    assert runner.calls == [("AACGT", "AACGT")]


def test_delta_g_criterion_can_be_disabled_for_compatibility(monkeypatch):
    monkeypatch.setenv("PRIMER_DG_CRITERION", "0")
    assert dg_criterion_enabled() is False
    monkeypatch.delenv("PRIMER_DG_CRITERION")
    assert dg_criterion_enabled() is True
