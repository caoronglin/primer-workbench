"""End-to-end smoke tests for the Primer3 Web API.

Tests the main workflows:
  analyze sequence -> design primers -> thermo check -> specificity -> export

Uses FastAPI TestClient by default. If TEST_SERVER_URL env var is set, uses httpx
against that URL instead (for testing a running server).
"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PRIMER_DATA_DIR", str(ROOT / "primer-data-test"))


def _get_client():
    """Return either a TestClient (default) or httpx client for remote testing."""
    server_url = os.environ.get("TEST_SERVER_URL")
    if server_url:
        import httpx
        return httpx.Client(base_url=server_url.rstrip("/")), False
    from fastapi.testclient import TestClient

    from primer3.web import create_app
    return TestClient(create_app()), True


@pytest.fixture(scope="module")
def client():
    c, is_test_client = _get_client()
    yield c
    if is_test_client:
        c.close()


# A short but valid test sequence (portion of GAPDH)
TEST_SEQ = (
    "GGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGCGTCTTC"
    "ACCACCATGGAGAAGGCTGGGGCTCATTTGCAGGGGGGAGCCAAAAGGGTCATCATCTCTGCCCCCTCTGCTGA"
    "TGCCCCCATGTTCCCGTATGACAACGAATTTGGCTACAGCAACAGGGTGGTGGACCTCATGGCCTACATGGCCT"
)


class TestE2ESmoke:
    """Full workflow smoke tests."""

    def test_health(self, client):
        r = client.get("/api/v1/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_engine_info(self, client):
        r = client.get("/api/v1/engine")
        assert r.status_code == 200
        assert r.json()["bindings_available"] is True

    def test_analyze_sequence(self, client):
        r = client.post("/api/v1/sequence/analyze", json={"sequence": TEST_SEQ})
        assert r.status_code == 200
        data = r.json()
        assert data["length"] == len(TEST_SEQ)
        assert 0 <= data["gc_percent"] <= 100
        assert data["gc_count"] > 0

    def test_design_primers(self, client):
        r = client.post("/api/v1/design", json={
            "sequence": TEST_SEQ,
            "preset_id": "qpcr",
            "num_return": 2,
            "product_size_ranges": [[80, 250]],
        })
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "ok"
        assert data["pair_count"] >= 1
        assert len(data["pairs"]) >= 1
        pair = data["pairs"][0]
        assert "left_seq" in pair and "right_seq" in pair
        assert len(pair["left_seq"]) >= 15
        assert pair["quality"] in ("excellent", "good", "acceptable", "poor")

    def test_thermo_on_designed_primers(self, client):
        """Check thermo for a primer returned by design."""
        # First design
        d = client.post("/api/v1/design", json={
            "sequence": TEST_SEQ,
            "preset_id": "qpcr",
            "num_return": 1,
            "product_size_ranges": [[80, 250]],
        })
        assert d.status_code == 200
        design_data = d.json()
        pairs = design_data.get("pairs", [])
        assert pairs, f"Deterministic TEST_SEQ design returned no primers: {design_data}"
        left = pairs[0]["left_seq"]
        r = client.post("/api/v1/thermo", json={"sequence": left})
        assert r.status_code == 200
        assert "tm" in r.json()

    def test_specificity_check(self, client):
        """Check that designed primers are specific within the template."""
        d = client.post("/api/v1/design", json={
            "sequence": TEST_SEQ,
            "preset_id": "qpcr",
            "num_return": 1,
            "product_size_ranges": [[80, 250]],
        })
        design_data = d.json()
        pairs = design_data.get("pairs", [])
        assert pairs, f"Deterministic TEST_SEQ design returned no primers: {design_data}"
        p = pairs[0]
        r = client.post("/api/v1/specificity/local", json={
            "sequence": TEST_SEQ,
            "pairs": [{
                "left_sequence": p["left_seq"],
                "right_sequence": p["right_seq"],
            }],
        })
        assert r.status_code == 200
        # Should return some specificity report
        assert r.json()

    def test_export_csv_of_design(self, client):
        """Export design results via service (in-process)."""
        import csv
        import io

        from primer3.web.services.export_service import get_export_service
        svc = get_export_service()
        d = client.post("/api/v1/design", json={
            "sequence": TEST_SEQ,
            "preset_id": "qpcr",
            "num_return": 2,
            "product_size_ranges": [[80, 250]],
        })
        result = d.json()
        content, media_type, filename = svc.export(result, "csv", "smoke_test")
        assert media_type == "text/csv"
        reader = csv.DictReader(io.StringIO(content.decode()))
        rows = list(reader)
        assert len(rows) >= 1
        assert "left_seq" in rows[0]

    def test_full_workflow_in_order(self, client):
        """End-to-end: analyze -> design -> thermo -> specificity -> export."""
        # Step 1: Analyze
        r = client.post("/api/v1/sequence/analyze", json={"sequence": TEST_SEQ})
        assert r.status_code == 200
        analysis = r.json()
        assert analysis["length"] == len(TEST_SEQ)

        # Step 2: Design
        r = client.post("/api/v1/design", json={
            "sequence": TEST_SEQ,
            "preset_id": "qpcr",
            "num_return": 2,
            "product_size_ranges": [[80, 250]],
        })
        assert r.status_code == 200
        design = r.json()
        assert design["status"] == "ok"
        pairs = design["pairs"]
        assert len(pairs) >= 1
        p = pairs[0]

        # Step 3: Thermo on left primer
        r = client.post("/api/v1/thermo", json={"sequence": p["left_seq"]})
        assert r.status_code == 200

        # Step 4: Specificity
        r = client.post("/api/v1/specificity/local", json={
            "sequence": TEST_SEQ,
            "pairs": [{"left_sequence": p["left_seq"], "right_sequence": p["right_seq"]}],
        })
        assert r.status_code == 200

        # Step 5: Export (using service directly for synchronous result)
        from primer3.web.services.export_service import get_export_service
        svc = get_export_service()
        for fmt in ("csv", "tsv", "json"):
            content, media_type, filename = svc.export(design, fmt, "e2e")
            assert len(content) > 0
            assert filename.endswith("." + fmt)

        # Step 6: Verify jobs endpoint works
        r = client.get("/api/v1/jobs")
        assert r.status_code == 200

        # Step 7: Presets list
        r = client.get("/api/v1/presets")
        assert r.status_code == 200
        assert r.json()["count"] >= 5
