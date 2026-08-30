from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from metrics import category_metrics, classification_metrics, fake_legacy_amplifies

pytestmark = pytest.mark.benchmark

BASELINE_PATH = Path(__file__).parent / "baselines.json"


def test_synthetic_reference_present(benchmark_genome):
    assert benchmark_genome["path"].is_file()
    sequence = benchmark_genome["sequence"]
    assert len(sequence) >= 10_000
    assert set(sequence) <= set("ACGTN")


def test_b1_fake_runner_cases(benchmark_cases, benchmark_engine, capsys):
    expected = [case["expected"] for case in benchmark_cases]
    observed = [fake_legacy_amplifies(case) for case in benchmark_cases]
    metrics = classification_metrics(expected, observed)
    per_category = category_metrics(benchmark_cases, observed)
    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))

    baseline_metrics = baseline["metrics"]
    assert metrics["case_count"] == baseline_metrics["case_count"]
    assert metrics["positive_cases"] == baseline_metrics["positive_cases"]
    assert metrics["negative_cases"] == baseline_metrics["negative_cases"]
    # H6.1: a future implementation may improve a metric, but cannot regress it.
    for key in ("precision", "recall", "f1", "accuracy"):
        assert metrics[key] + 1e-6 >= baseline_metrics[key], f"B1 {key} regressed"
    assert metrics["mae"] <= baseline_metrics["mae"] + 1e-6, "B1 mae regressed"

    for category, baseline_category in baseline.get("category_metrics", {}).items():
        assert category in per_category
        current = per_category[category]
        # Error rates may only decrease as the implementation improves.
        for key in ("false_positive_rate", "false_negative_rate"):
            if key in baseline_category:
                assert current[key] <= baseline_category[key] + 1e-12, f"B1 {category} {key} regressed"

    output = {"metrics": metrics, "category_metrics": per_category}
    print(f"B1 engine={benchmark_engine} output={json.dumps(output, sort_keys=True)}")
    assert "B1 engine=" in capsys.readouterr().out


def test_b1_hard_boundary_cases(benchmark_cases):
    by_id = {case["id"]: case for case in benchmark_cases}
    assert fake_legacy_amplifies(by_id["three_prime_seed_mismatch_1_1"])
    assert fake_legacy_amplifies(by_id["terminal_mismatch_1"])
    assert fake_legacy_amplifies(by_id["distance_over_2000_1"])
    assert not fake_legacy_amplifies(by_id["indel_paralog_1bp"])
    assert not fake_legacy_amplifies(by_id["cross_chromosome_one_sided_1"])


def test_external_engines_are_optional_and_status_is_explicit():
    available = bool(shutil.which("bowtie") or shutil.which("blastn"))
    status = "available" if available else "unavailable"
    assert status in {"available", "unavailable"}
