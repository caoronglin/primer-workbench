"""Large JSON responses are gzip-compressed; small ones and opt-outs are not."""

import json

import pytest
from fastapi.testclient import TestClient

from primer3.web.app import create_app


@pytest.fixture
def genome_app(tmp_path, monkeypatch):
    """Exercise real list responses without relying on a developer's data directory."""
    data_dir = tmp_path / "data"
    for index in range(5):
        genome_id = f"{index + 1:064x}"
        genome_dir = data_dir / "uploads" / genome_id[:2] / genome_id
        genome_dir.mkdir(parents=True)
        metadata = {
            "genome_id": genome_id,
            "name": f"compression fixture {index} " + "reference sequence " * 8,
            "file_size": 1234,
            "sequence_count": 2,
            "indexed": False,
        }
        (genome_dir / "genome_meta.json").write_text(json.dumps(metadata), encoding="utf-8")
    monkeypatch.setenv("PRIMER_DATA_DIR", str(data_dir))
    return create_app()


@pytest.fixture
def client(genome_app):
    with TestClient(genome_app) as test_client:
        yield test_client


def test_large_genome_list_response_is_gzip_compressed(client):
    response = client.get("/api/v1/genomes", headers={"accept-encoding": "gzip"})
    assert response.status_code == 200
    assert response.headers.get("content-encoding") == "gzip"
    assert "vary" in {key.lower() for key in response.headers}
    body = response.json()
    assert len(response.content) >= 1024
    assert body["total"] == len(body["genomes"]) == 5


def test_summary_view_is_compressed_too(client):
    response = client.get("/api/v1/genomes", params={"view": "summary"}, headers={"accept-encoding": "gzip"})
    assert response.status_code == 200
    assert response.headers.get("content-encoding") == "gzip"
    body = response.json()
    assert len(response.content) >= 1024
    assert body["total"] == len(body["genomes"]) == 5


def test_caller_without_accept_encoding_gets_plain_json(client):
    response = client.get("/api/v1/genomes", headers={"accept-encoding": "identity"})
    assert response.status_code == 200
    assert response.headers.get("content-encoding") is None
    assert response.json()["total"] == len(response.json()["genomes"]) == 5


def test_small_error_response_still_decodes_correctly(client):
    # Exception-handler bodies have no Content-Length, so the middleware may
    # compress even tiny error JSON; either way the caller must see valid JSON.
    response = client.get("/api/v1/genomes/does-not-exist", headers={"accept-encoding": "gzip"})
    assert response.status_code == 404
    assert response.headers.get("content-encoding") in (None, "gzip")
    assert response.json()["error"]["code"]


def test_loopback_callers_are_not_compressed(genome_app):
    """Local-first path must not pay gzip CPU for zero transfer savings."""
    with TestClient(genome_app, client=("127.0.0.1", 50000)) as loopback:
        response = loopback.get("/api/v1/genomes", headers={"accept-encoding": "gzip"})
    assert response.status_code == 200
    assert response.headers.get("content-encoding") is None
    assert response.json()["total"] == len(response.json()["genomes"]) == 5
