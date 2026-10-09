"""Ensure the hand-maintained API contract names real v1 routes and defaults."""
from pathlib import Path

from primer3.web.api.v1.router import api_router
from primer3.web.schemas.design import PrimerDesignRequest

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "docs" / "api" / "runtime-contract.md"


def test_documented_v1_route_families_exist():
    routes = {
        (method, route.path)
        for route in api_router.routes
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


def test_api_contract_preserves_known_gap_as_open():
    text = CONTRACT.read_text(encoding="utf-8")
    assert "S0/P0" in text
    assert "未用该字段控制任务排队" in text
    assert "不等于完整 BLAST 成功" in text
