"""Fast smoke and ablation contracts: deterministic, no reference download required.

This gate does NOT replace real BLAST/Bowtie scientific benchmarks or browser E2E.
"""
from __future__ import annotations

from primer3.web.services.design_service import _multi_factor_validation


def _candidate(**evidence):
    candidate = {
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
    candidate.update(evidence)
    return _multi_factor_validation(candidate)


def test_smoke_health_and_ready(client):
    for route in ("/api/v1/health", "/api/v1/ready", "/api/v1/engine"):
        response = client.get(route)
        assert response.status_code == 200, (route, response.text)
        assert isinstance(response.json(), dict)


def test_smoke_rejects_empty_sequence(client):
    response = client.post("/api/v1/design", json={"sequence": ""})
    assert 400 <= response.status_code < 500, response.text


def test_ablation_bowtie_removal_cannot_change_authoritative_blast_result():
    blast = {"status": "pass", "left_match_count": 1, "right_match_count": 1, "product_count": 1}
    without_bowtie = _candidate(specificity=blast)
    with_bowtie = _candidate(specificity=blast, bowtie={"pair_score": 0, "target_status": "off_target_only"})
    assert without_bowtie["validation_status"] == "pass"
    assert with_bowtie["validation_status"] == "pass"
    assert without_bowtie["validation_score"] == with_bowtie["validation_score"]
    assert with_bowtie["validation"]["components"]["specificity"] == 100.0


def test_ablation_blast_removal_must_not_promote_bowtie_only():
    bowtie = {"pair_score": 100, "target_status": "on_target"}
    without_blast = _candidate(bowtie=bowtie)
    with_explicit_missing_blast = _candidate(bowtie=bowtie, specificity={"status": "not_screened"})
    for candidate in (without_blast, with_explicit_missing_blast):
        assert candidate["validation_status"] == "not_screened"
        assert candidate["validation"]["components"]["specificity"] is None


def test_ablation_failed_blast_never_turns_bowtie_evidence_into_pass():
    candidate = _candidate(
        bowtie={"pair_score": 100, "target_status": "on_target"},
        specificity={"status": "not_screened"},
    )
    assert candidate["validation_status"] != "pass"
    assert candidate["validation"]["checks"]["specificity_evidence"]["bowtie_score"] is None
