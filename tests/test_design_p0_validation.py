from __future__ import annotations

import json

from primer3.web.services.design_service import (
    VALIDATION_STATUSES,
    _bowtie_target_score,
    _multi_factor_validation,
)
from primer3.web.workers.executor import JobExecutor


def _strong_pair(**overrides):
    pair = {
        "primer3_score": 100,
        "left_seq": "ACGTACGTACGT",
        "right_seq": "TGCATGCATGCA",
        "left_tm": 60,
        "right_tm": 60,
        "left_gc": 50,
        "right_gc": 50,
        "product_size": 200,
        "left_thermo": {},
        "right_thermo": {},
        "pair_thermo": {},
    }
    pair.update(overrides)
    return pair


def test_specificity_without_evidence_is_not_scored_or_passed():
    result = _multi_factor_validation(_strong_pair())
    assert _bowtie_target_score({"target_status": "unclassified"}) is None
    assert result["validation"]["components"]["specificity"] is None
    assert result["validation_status"] == "not_screened"
    assert result["validation"]["status"] == "not_screened"


def test_missing_component_weights_are_renormalized():
    result = _multi_factor_validation(_strong_pair())
    components = result["validation"]["components"]
    assert components["specificity"] is None
    # 85.33 is the remaining components renormalized; a legacy 50-point
    # fallback would incorrectly produce a materially different score.
    assert result["validation_score"] == 85.33


def test_specificity_hard_fail_reasons_are_enumerable():
    cases = (
        (
            _strong_pair(specificity={
                "status": "completed",
                "left_match_count": 2,
                "right_match_count": 2,
                "product_count": 2,
            }),
            "product_count_gt_one",
        ),
        (_strong_pair(left_thermo={"hairpin_risk": "high"}), "high_risk"),
    )

    for pair, expected_reason in cases:
        result = _multi_factor_validation(pair)
        assert result["validation_status"] == "fail"
        assert result["validation"]["checks"]["hard_fail"] is True
        assert expected_reason in result["validation"]["checks"]["hard_fail_reasons"]

    bowtie_only = _multi_factor_validation(_strong_pair(
        bowtie={"pair_score": 100, "target_status": "off_target_only"},
    ))
    assert bowtie_only["validation"]["components"]["specificity"] is None
    assert bowtie_only["validation_status"] == "not_screened"
    assert bowtie_only["validation"]["checks"]["hard_fail"] is False


def test_validation_statuses_include_not_screened():
    assert VALIDATION_STATUSES == ("pass", "warning", "fail", "not_screened")


def test_legacy_job_result_status_is_normalized_on_read(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    jobs_dir = tmp_path / "jobs"
    jobs_dir.mkdir()
    (jobs_dir / "legacy.json").write_text(json.dumps({
        "job_id": "legacy",
        "job_type": "design",
        "status": "completed",
        "created_at": "2024-01-01T00:00:00+00:00",
        "result": {"pairs": [
            {"pair_id": 1, "left_seq": "ACGT", "right_seq": "TGCA", "validation_status": None},
            {
                "pair_id": 2, "left_seq": "ACGT", "right_seq": "TGCA",
                "validation": {"status": "pass", "components": {"specificity": 50}},
            },
        ]},
    }))
    executor = JobExecutor(max_workers=1)
    try:
        result = executor.get("legacy").to_dict()["result"]["pairs"]
        assert [pair["validation_status"] for pair in result] == ["not_screened", "not_screened"]
        assert result[1]["validation"]["status"] == "not_screened"
    finally:
        executor.shutdown()
