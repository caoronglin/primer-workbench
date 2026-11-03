"""Ensure the hand-maintained API contract names real v1 routes and defaults."""
from pathlib import Path

from primer3.web.api.v1 import batch, design, genome, health, jobs, specificity
from primer3.web.schemas.design import PrimerDesignRequest

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "docs" / "api" / "runtime-contract.md"


def test_documented_v1_route_families_exist():
    # Inspect each source router, not the mutable aggregate application router:
    # some full-suite tests replace/clear the latter while testing app lifecycle.
    routes = {
        (method, "/api/v1" + route.path)
        for module in (batch, design, genome, health, jobs, specificity)
        for route in module.router.routes
        for method in getattr(route, "methods", ())
    }
    for method, path in [
        ("POST", "/api/v1/design"),
        ("POST", "/api/v1/specificity/blast"),
        ("POST", "/api/v1/specificity/local"),
        ("GET", "/api/v1/specificity/blast/status"),
        ("POST", "/api/v1/batch/design"),
        ("GET", "/api/v1/jobs/{job_id}/events"),
        ("GET", "/api/v1/jobs/queue"),
        ("POST", "/api/v1/genomes"),
        ("GET", "/api/v1/health"),
        ("GET", "/api/v1/ready"),
    ]:
        assert (method, path) in routes, (method, path)
        assert path.removeprefix("/api/v1") in CONTRACT.read_text(encoding="utf-8")


def test_documented_design_defaults_match_live_schema():
    fields = PrimerDesignRequest.model_fields
    assert fields["screen_specificity"].default is False
    assert fields["specificity_max_mismatches"].default == 2
    assert fields["bowtie_enabled"].default is False
    assert fields["num_return"].default == 3


def test_api_contract_records_the_closed_screening_gap():
    """The S0/P0 gap is implemented, so the contract must state the new rule."""
    text = CONTRACT.read_text(encoding="utf-8")
    assert "未用该字段控制任务排队" not in text
    assert "唯一开关" in text
    assert "≠ 完整 BLAST 成功" in text
