"""Active job identity must include all validated synthesis inputs."""
import threading

import pytest
from fastapi.testclient import TestClient

from primer3.web import create_app
from primer3.web.api.v1 import synthesis

PROTEIN = "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ"
BASE = {"input_kind": "protein", "sequence": PROTEIN, "seed": 7}


@pytest.fixture
def blocked_client(monkeypatch, tmp_path):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    started = threading.Event()
    release = threading.Event()

    class BlockedService:
        def optimize(self, request, job, timeout_seconds=None):
            started.set()
            assert release.wait(15), "test never released synthesis job"
            return {"sequence": request.sequence}

    monkeypatch.setattr(synthesis, "get_synthesis_service", BlockedService)
    app = create_app()
    with TestClient(app) as client:
        try:
            yield client, started
        finally:
            release.set()
            app.state.executor.shutdown(wait=True)


def submit(client, payload):
    response = client.post("/api/v1/synthesis/optimize", json=payload)
    assert response.status_code == 200, response.text
    return response.json()["job_id"]


@pytest.mark.parametrize("change", [
    {"constraints": {"avoid_enzyme_sites": ["EcoRI"]}},
    {"constraints": {"avoid_patterns": ["ATG"]}},
    {"constraints": {"max_homopolymer": 4}},
    {"include_stop_codon": False},
    {"seed": 8},
    {"sequence": PROTEIN + "A"},
])
def test_different_validated_inputs_do_not_reuse_an_active_job(blocked_client, change):
    client, started = blocked_client
    first = submit(client, BASE)
    assert started.wait(5)
    assert client.cookies.get("primer_job_owner")
    assert client.get(f"/api/v1/jobs/{first}").json()["status"] == "running"
    second = submit(client, {**BASE, **change})
    assert second != first


def test_normalized_sequence_and_explicit_defaults_reuse_an_active_job(blocked_client):
    client, started = blocked_client
    first = submit(client, BASE)
    assert started.wait(5)
    equivalent = {
        **BASE,
        "sequence": " ".join(PROTEIN.lower()),
        "genetic_code": "standard",
        "include_stop_codon": True,
        "constraints": {"avoid_patterns": [], "avoid_enzyme_sites": [], "max_homopolymer": None},
    }
    assert submit(client, equivalent) == first


def test_maximum_length_request_still_fits_executor_identity_budget(blocked_client):
    client, _started = blocked_client
    job_id = submit(client, {**BASE, "sequence": "MKTAYIAKQR" * 3000})
    assert client.get(f"/api/v1/jobs/{job_id}").status_code == 200
