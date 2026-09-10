from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from metrics import category_metrics, classification_metrics, real_engine_amplifies

from primer3.web.services.bowtie_service import BowtieService

pytestmark = pytest.mark.benchmark

BASELINE_PATH = Path(__file__).parent / "baselines.json"


def _reports_by_id(result: dict) -> dict[str, dict]:
    reports = {str(report["pair_id"]): report for report in result["reports"]}
    if len(reports) != len(result["reports"]):
        raise AssertionError("B1 product reports must have unique stable pair_id values")
    return reports


def test_synthetic_reference_present(benchmark_genome):
    assert benchmark_genome["path"].is_file()
    assert len(benchmark_genome["sequence"]) >= 10_000
    assert set(benchmark_genome["sequence"]) <= set("ACGTN")
    assert len(benchmark_genome["sha256"]) == 64


def test_b1_real_bowtie_cases(benchmark_cases, benchmark_engine, benchmark_result):
    """Measure B1 from actual BowtieService reports, never fixture observations."""
    reports = _reports_by_id(benchmark_result)
    assert set(reports) == {case["id"] for case in benchmark_cases}
    assert benchmark_result["engine"] == "Bowtie 1"
    assert benchmark_result["bowtie_version"] == benchmark_engine["availability"]["version"]

    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    expected_outcomes = baseline["case_outcomes"]
    expected_capability_ids = baseline["not_screened_capability"]["case_ids"]
    case_reports = [(case, reports[case["id"]]) for case in benchmark_cases]

    # A frozen per-case baseline makes every product change visible. Aggregate
    # metrics remain useful summaries but cannot mask a critical case regression.
    assert set(expected_outcomes) == set(reports)
    for case_id, expected_outcome in expected_outcomes.items():
        assert reports[case_id].get("will_amplify") is expected_outcome

    not_screened = [case["id"] for case, report in case_reports if report.get("will_amplify") is None]
    indel_case_ids = [case["id"] for case in benchmark_cases if case.get("category") == "indel"]
    assert not_screened == expected_capability_ids
    assert indel_case_ids == expected_capability_ids
    assert len(not_screened) == 3
    screened_cases = [case for case, report in case_reports if report.get("will_amplify") is not None]
    assert len(screened_cases) == 19
    assert all(isinstance(reports[case["id"]].get("will_amplify"), bool) for case in screened_cases)
    expected = [case["expected"] for case in screened_cases]
    observed = [real_engine_amplifies(reports[case["id"]]) for case in screened_cases]
    metrics = classification_metrics(expected, observed)
    per_category = category_metrics(screened_cases, observed)

    print(
        "B1 real-engine metrics: "
        + json.dumps({"engine": benchmark_engine["engine"], "metrics": metrics, "categories": per_category, "not_screened": not_screened}, sort_keys=True)
    )

    assert baseline["engine"]["name"] == benchmark_engine["engine"]
    assert benchmark_result["bowtie_version"] == baseline["engine"]["version"]
    if os.getenv("PRIMER_REQUIRE_B1_ENGINE") == "1":
        assert benchmark_result["source"] == baseline["engine"]["required_ci_source"]
    assert baseline["fixture"]["sha256"] == benchmark_engine["fixture_sha256"]
    baseline_metrics = baseline["metrics"]
    assert metrics["case_count"] == baseline_metrics["case_count"]
    assert metrics["positive_cases"] == baseline_metrics["positive_cases"]
    assert metrics["negative_cases"] == baseline_metrics["negative_cases"]
    # H6.1: real product behavior may improve, but must not regress below the
    # recorded real-engine baseline without an intentional rebaseline.
    for field in ("precision", "recall", "f1", "accuracy"):
        assert metrics[field] >= baseline_metrics[field]
    assert metrics["mae"] <= baseline_metrics["mae"]
    for category, baseline_values in baseline["category_metrics"].items():
        current = per_category[category]
        if "false_positive_rate" in baseline_values:
            assert current["false_positive_rate"] <= baseline_values["false_positive_rate"]
        if "false_negative_rate" in baseline_values:
            assert current["false_negative_rate"] <= baseline_values["false_negative_rate"]


def test_b1_fixture_provenance_is_consistent(benchmark_cases, benchmark_genome):
    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    assert benchmark_genome["path"].relative_to(Path.cwd()).as_posix() == baseline["fixture"]["path"]
    assert benchmark_genome["sha256"] == baseline["fixture"]["sha256"]
    for case in benchmark_cases:
        fixture = case["engine_input"]
        assert fixture["reference"] == "synthetic_10kb.fa"
        assert case["chromosome"] == fixture["left_contig"]
        assert case["left_genomic_start"] == fixture["left_start"] + 1
        assert case["right_genomic_end"] == fixture["right_start"] + len(case["right_sequence"])
        assert case["product_size"] == case["right_genomic_end"] - fixture["left_start"] + 1
        assert fixture["max_amplicon_length"] == 2000


def test_b1_hard_boundary_cases_use_real_product_evidence(benchmark_result):
    reports = _reports_by_id(benchmark_result)

    at_cap = reports["exact_on_target"]
    assert at_cap["will_amplify"] is True
    assert at_cap["target_status"] == "on_target"
    assert len(at_cap["amplicons"]) == 1
    assert at_cap["amplicons"][0]["on_target"] is True
    assert at_cap["amplicons"][0]["length"] == 2000

    seed = reports["three_prime_seed_mismatch_1_1"]
    seed_hit = next(hit for hit in seed["left_hits"] if hit["seqid"] == "b1_three_prime_seed_mismatch_1_1")
    assert seed["will_amplify"] is True
    assert seed_hit["mismatches"] == 1
    assert seed_hit["three_prime_mismatch"] is False
    assert seed_hit["binding_risk"]["extendable"] is True

    terminal = reports["terminal_mismatch_1"]
    terminal_hit = next(hit for hit in terminal["right_hits"] if hit["seqid"] == "b1_terminal_mismatch_1")
    assert terminal["will_amplify"] is False
    assert terminal["target_status"] == "on_target"
    assert len(terminal["amplicons"]) == 1
    assert terminal["amplicons"][0]["will_amplify"] is False
    assert terminal_hit["three_prime_mismatch"] is True
    assert terminal_hit["binding_risk"]["reason"] == "three_prime_terminal_mismatch"
    assert terminal_hit["binding_risk"]["extendable"] is False

    over_cap = reports["distance_over_2000_1"]
    assert over_cap["will_amplify"] is False
    assert over_cap["amplicons"] == []
    assert over_cap["left_hits"][0]["strand"] == "+"
    assert over_cap["right_hits"][0]["strand"] == "-"

    tandem = reports["tandem_repeat_1"]
    assert tandem["will_amplify"] is True
    assert tandem["amplicon_count"] >= 2
    assert all(amplicon["seqid"] == "b1_tandem_repeat_1" for amplicon in tandem["amplicons"])

    cross_contig = reports["cross_chromosome_one_sided_1"]
    assert cross_contig["will_amplify"] is False
    assert cross_contig["amplicons"] == []
    assert {hit["seqid"] for hit in cross_contig["left_hits"]} == {"b1_cross_chromosome_one_sided_1_left"}
    assert {hit["seqid"] for hit in cross_contig["right_hits"]} == {"b1_cross_chromosome_one_sided_1_right"}

    assert BowtieService()._normalise_params({"max_mismatches": 3})["max_mismatches"] == 3
    assert BowtieService()._normalise_params({"max_mismatches": 4})["max_mismatches"] == 3
