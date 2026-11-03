from types import SimpleNamespace

import pytest

from primer3.web.api.v1 import design as design_api
from primer3.web.schemas.design import PrimerDesignRequest
from primer3.web.services.design_service import (
    _bowtie_target_score,
    _multi_factor_validation,
    _specificity_evidence_score,
)


class _FakeDesignService:
    def design(self, request_data):
        return {
            "status": "ok",
            "pair_count": 1,
            "pairs": [{"pair_id": 0, "left_seq": "ACGTACGT", "right_seq": "TGCATGCA"}],
            "screening_candidates": [{"pair_id": 0, "left_seq": "ACGTACGT", "right_seq": "TGCATGCA"}],
            "screening_prefilter": {"input_count": 10, "selected_count": 1},
            "screening_candidate_count": 1,
            "bowtie_status": "completed",
            "bowtie_scope": "10kb_window",
            "bowtie_summary": {"pair_count": 1, "scored_pairs": 1},
        }


class _FakeExecutor:
    def record_terminal(self, *args, **kwargs):
        return SimpleNamespace(job_id="design-job-test")


def test_design_queues_combined_whole_genome_specificity_after_legacy_window_result(client, monkeypatch):
    monkeypatch.setattr(design_api, "get_design_service", lambda: _FakeDesignService())
    monkeypatch.setattr(design_api, "get_executor", lambda: _FakeExecutor())
    queued = {}

    def queue_whole_genome(**kwargs):
        queued.update(kwargs)
        return {
            "specificity_job_id": "bowtie-job-test",
            "specificity_engine": "Bowtie 1 + NCBI BLAST+",
            "specificity_status": "pending",
            "bowtie_status": "pending",
            "bowtie_scope": "whole_genome",
            "blast_status": "pending",
            "blast_scope": "whole_genome",
        }

    def unexpected_blast(*args, **kwargs):
        raise AssertionError("BLAST fallback is not expected")

    monkeypatch.setattr(design_api, "queue_automatic_specificity", queue_whole_genome)
    monkeypatch.setattr(design_api, "queue_automatic_blast", unexpected_blast)

    response = client.post(
        "/api/v1/design",
        json={"sequence": "ACGT" * 100, "screen_specificity": True, "bowtie_enabled": True},
    )

    assert response.status_code == 200
    body = response.json()
    assert queued["design_job_id"] == "design-job-test"
    assert queued["pairs"][0]["pair_id"] == 0
    assert queued["prefilter_metadata"] == {"input_count": 10, "selected_count": 1}
    assert body["specificity_engine"] == "Bowtie 1 + NCBI BLAST+"
    assert body["bowtie_status"] == "pending"
    assert body["blast_status"] == "pending"
    assert body["specificity_status"] == "pending"
    assert body["bowtie_scope"] == "whole_genome"
    assert body["blast_scope"] == "whole_genome"
    assert body["specificity_job_id"] == "bowtie-job-test"


@pytest.mark.parametrize(
    "payload, expected_queue",
    [
        ({}, None),
        ({"screen_specificity": False}, None),
        ({"bowtie_enabled": True}, None),
        ({"screen_specificity": False, "bowtie_enabled": True}, None),
        ({"screen_specificity": True}, "blast"),
        ({"screen_specificity": True, "bowtie_enabled": True}, "both"),
    ],
)
def test_whole_genome_screening_requires_explicit_opt_in(client, monkeypatch, payload, expected_queue):
    """`screen_specificity` is the single opt-in for whole-genome verification.

    `bowtie_enabled` only adds Bowtie evidence to a screening the caller asked
    for; it must never start a screening the caller did not.
    """
    monkeypatch.setattr(design_api, "get_design_service", lambda: _FakeDesignService())
    monkeypatch.setattr(design_api, "get_executor", lambda: _FakeExecutor())
    queued = {}

    def queue_blast(**kwargs):
        queued["engine"] = "blast"
        queued.update(kwargs)
        return {
            "specificity_job_id": "blast-job-test",
            "specificity_engine": "NCBI BLAST+",
            "specificity_status": "pending",
            "blast_status": "pending",
            "blast_scope": "whole_genome",
        }

    def queue_both(**kwargs):
        queued["engine"] = "both"
        queued.update(kwargs)
        return {
            "specificity_job_id": "bowtie-job-test",
            "specificity_engine": "Bowtie 1 + NCBI BLAST+",
            "specificity_status": "pending",
            "bowtie_status": "pending",
            "bowtie_scope": "whole_genome",
            "blast_status": "pending",
            "blast_scope": "whole_genome",
        }

    monkeypatch.setattr(design_api, "queue_automatic_blast", queue_blast)
    monkeypatch.setattr(design_api, "queue_automatic_specificity", queue_both)

    response = client.post("/api/v1/design", json={"sequence": "ACGT" * 100, **payload})

    assert response.status_code == 200
    body = response.json()
    if expected_queue is None:
        # Nothing was queued, so the response must not claim screening evidence.
        assert queued == {}
        assert body["specificity_status"] == "not_requested"
        assert body.get("specificity_job_id") is None
        assert body["blast_status"] == "not_requested"
        assert body["bowtie_status"] == "not_requested"
        return
    assert queued["engine"] == expected_queue
    assert queued["design_job_id"] == "design-job-test"
    assert body["specificity_job_id"] == (
        "blast-job-test" if expected_queue == "blast" else "bowtie-job-test"
    )
    assert body["blast_status"] == "pending"


def test_design_queues_only_blast_when_screening_is_opted_in(client, monkeypatch):
    monkeypatch.setattr(design_api, "get_design_service", lambda: _FakeDesignService())
    monkeypatch.setattr(design_api, "get_executor", lambda: _FakeExecutor())
    queued = {}

    def queue_blast(**kwargs):
        queued.update(kwargs)
        return {
            "specificity_job_id": "blast-job-test",
            "specificity_engine": "NCBI BLAST+",
            "specificity_status": "pending",
            "blast_status": "pending",
            "blast_scope": "whole_genome",
        }

    monkeypatch.setattr(design_api, "queue_automatic_blast", queue_blast)
    monkeypatch.setattr(design_api, "queue_automatic_specificity", lambda **_kwargs: pytest.fail("Bowtie was queued by default"))

    response = client.post("/api/v1/design", json={"sequence": "ACGT" * 100, "screen_specificity": True})

    assert response.status_code == 200
    body = response.json()
    assert queued["design_job_id"] == "design-job-test"
    assert body["specificity_engine"] == "NCBI BLAST+"
    assert body["specificity_job_id"] == "blast-job-test"
    assert body["blast_status"] == "pending"


def test_opted_in_screening_without_a_reference_genome_queues_nothing(client, monkeypatch):
    """Opting in without an indexed reference must not fabricate a screening."""
    monkeypatch.setattr(design_api, "get_design_service", lambda: _FakeDesignService())
    monkeypatch.setattr(design_api, "get_executor", lambda: _FakeExecutor())

    response = client.post("/api/v1/design", json={"sequence": "ACGT" * 100, "screen_specificity": True})

    assert response.status_code == 200
    body = response.json()
    assert body["specificity_status"] == "not_requested"
    assert body.get("specificity_job_id") is None
    assert body["blast_status"] == "not_requested"


def test_opted_in_screening_reports_unavailable_engine_instead_of_a_pass(client, monkeypatch):
    """An unavailable BLAST engine must stay 'unavailable', never a verdict."""
    from primer3.web.services import design_specificity_workflow as workflow

    class _UnavailableBlast:
        def availability(self):
            return {"available": False, "error": "NCBI BLAST+ executable missing"}

    monkeypatch.setattr(design_api, "get_design_service", lambda: _FakeDesignService())
    monkeypatch.setattr(design_api, "get_executor", lambda: _FakeExecutor())
    monkeypatch.setattr(workflow, "get_blast_service", lambda: _UnavailableBlast())
    monkeypatch.setattr(
        design_api,
        "get_genome_service",
        lambda: SimpleNamespace(
            get_genome_info=lambda genome_id: {"genome_id": genome_id, "name": "demo", "indexed": True}
        ),
    )

    response = client.post(
        "/api/v1/design",
        json={"sequence": "ACGT" * 100, "screen_specificity": True, "genome_id": "a" * 64},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["specificity_status"] == "unavailable"
    assert body["blast_status"] == "unavailable"
    assert body.get("specificity_job_id") is None
    assert "pass" not in {str(body.get("specificity_status")).lower(), str(body.get("blast_status")).lower()}


def test_design_preserves_explicit_coordinate_interval_metadata(client, monkeypatch):
    monkeypatch.setattr(design_api, "get_design_service", lambda: _FakeDesignService())
    monkeypatch.setattr(design_api, "get_executor", lambda: _FakeExecutor())

    response = client.post(
        "/api/v1/design",
        json={
            "sequence": "ACGT" * 100,
            "coordinate_seqid": "chr1",
            "coordinate_position": 50,
            "coordinate_start": 40,
            "coordinate_end": 60,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["coordinate_seqid"] == "chr1"
    assert body["coordinate_position"] == 50
    assert body["coordinate_start"] == 40
    assert body["coordinate_end"] == 60


def test_coordinate_interval_schema_requires_ordered_bounds_and_target_containment():
    request = PrimerDesignRequest(
        sequence="ACGT" * 100,
        coordinate_seqid="chr1",
        coordinate_position=50,
        coordinate_start=40,
        coordinate_end=60,
    )
    assert (request.coordinate_start, request.coordinate_end) == (40, 60)

    with pytest.raises(ValueError, match="coordinate_start and coordinate_end"):
        PrimerDesignRequest(sequence="ACGT" * 100, coordinate_start=40)
    with pytest.raises(ValueError, match="start <= end"):
        PrimerDesignRequest(sequence="ACGT" * 100, coordinate_start=60, coordinate_end=40)
    with pytest.raises(ValueError, match="cap must be >= num_return"):
        PrimerDesignRequest(sequence="ACGT" * 100, num_return=3, specificity_candidate_cap=2)

    with pytest.raises(ValueError, match="fall inside"):
        PrimerDesignRequest(sequence="ACGT" * 100, coordinate_position=70, coordinate_start=40, coordinate_end=60)


def test_design_service_skips_synchronous_window_scoring_by_default():
    from primer3.web.services.design_service import DesignService

    result = DesignService()._score_with_bowtie(
        [{"left_seq": "ACGTACGT", "right_seq": "TGCATGCA"}],
        {
            "bowtie_enabled": True,
            "genome_id": "genome-1",
            "coordinate_seqid": "chr1",
            "context_window_start": 0,
            "context_window_end": 10_000,
        },
    )

    assert result["status"] == "skipped"
    assert result["scope"] is None
    assert "genome-wide" in result["message"]


def test_bowtie_target_status_is_a_secondary_validation_component():
    assert _bowtie_target_score({"target_status": "on_target"}) == 100.0
    assert _bowtie_target_score({"target_status": "on_target_with_off_targets"}) == 45.0
    assert _bowtie_target_score({"target_status": "off_target_only"}) == 20.0
    assert _bowtie_target_score({"target_status": "unclassified"}) is None


def test_specificity_score_requires_a_complete_amplicon():
    assert _specificity_evidence_score({"status": "pass", "left_match_count": 1, "right_match_count": 1, "product_count": 1}) == 100.0
    assert _specificity_evidence_score({"status": "warning", "left_match_count": 1, "right_match_count": 1, "product_count": 0}) == 0.0
    assert _specificity_evidence_score({"status": "completed", "left_match_count": 1, "right_match_count": 1}) is None


def test_bowtie_target_evidence_does_not_change_multi_factor_score():
    base = {
        "primer3_score": 100, "left_seq": "ACGTACGTACGT", "right_seq": "TGCATGCATGCA",
        "left_tm": 60, "right_tm": 60, "left_gc": 50, "right_gc": 50, "product_size": 200,
        "left_thermo": {}, "right_thermo": {}, "pair_thermo": {},
        "bowtie": {"pair_score": 100, "target_status": "on_target"},
    }
    on_target = _multi_factor_validation(dict(base))
    off_target = _multi_factor_validation({**base, "bowtie": {"pair_score": 100, "target_status": "off_target_only"}})

    assert on_target["validation"]["components"]["specificity"] is None
    assert off_target["validation"]["components"]["specificity"] is None
    assert on_target["validation_score"] == off_target["validation_score"]
    assert on_target["validation_status"] == off_target["validation_status"] == "not_screened"
    assert on_target["validation"]["checks"]["specificity_evidence"]["bowtie_score"] is None
    assert off_target["validation"]["checks"]["specificity_evidence"]["bowtie_score"] is None


def test_blast_specificity_is_not_lowered_by_bowtie_evidence():
    pair = {
        "primer3_score": 100, "left_seq": "ACGTACGTACGT", "right_seq": "TGCATGCATGCA",
        "left_tm": 60, "right_tm": 60, "left_gc": 50, "right_gc": 50, "product_size": 200,
        "left_thermo": {}, "right_thermo": {}, "pair_thermo": {},
        "specificity": {"status": "pass", "left_match_count": 1, "right_match_count": 1, "product_count": 1},
        "bowtie": {"pair_score": 100, "target_status": "on_target_with_off_targets"},
    }
    result = _multi_factor_validation(pair)
    evidence = result["validation"]["checks"]["specificity_evidence"]
    assert result["validation"]["components"]["specificity"] == 100.0
    assert result["validation_status"] == "pass"
    assert result["specificity_conflict"] is False
    assert evidence["blast_score"] == 100.0
    assert evidence["bowtie_score"] is None
    assert evidence["conflict"] is False


def test_explicitly_unscreened_specificity_cannot_pass():
    pair = {
        "primer3_score": 100, "left_seq": "ACGTACGTACGT", "right_seq": "TGCATGCATGCA",
        "left_tm": 60, "right_tm": 60, "left_gc": 50, "right_gc": 50, "product_size": 200,
        "left_thermo": {}, "right_thermo": {}, "pair_thermo": {},
        "specificity": {"status": "not_screened"},
    }
    result = _multi_factor_validation(pair)
    assert result["validation"]["components"]["specificity"] is None
    assert result["validation_status"] == "not_screened"
