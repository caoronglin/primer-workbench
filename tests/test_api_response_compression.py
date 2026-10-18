"""Large JSON responses are gzip-compressed; small ones and opt-outs are not."""


def test_large_genome_list_response_is_gzip_compressed(client):
    response = client.get("/api/v1/genomes", headers={"accept-encoding": "gzip"})
    assert response.status_code == 200
    assert response.headers.get("content-encoding") == "gzip"
    assert "vary" in {key.lower() for key in response.headers}
    body = response.json()
    assert body["total"] == len(body["genomes"]) > 0


def test_summary_view_is_compressed_too(client):
    response = client.get("/api/v1/genomes", params={"view": "summary"}, headers={"accept-encoding": "gzip"})
    assert response.status_code == 200
    assert response.headers.get("content-encoding") == "gzip"
    body = response.json()
    assert body["total"] == len(body["genomes"]) > 0


def test_caller_without_accept_encoding_gets_plain_json(client):
    response = client.get("/api/v1/genomes", headers={"accept-encoding": "identity"})
    assert response.status_code == 200
    assert response.headers.get("content-encoding") is None
    assert response.json()["total"] == len(response.json()["genomes"])


def test_small_error_response_still_decodes_correctly(client):
    # Exception-handler bodies have no Content-Length, so the middleware may
    # compress even tiny error JSON; either way the caller must see valid JSON.
    response = client.get("/api/v1/genomes/does-not-exist", headers={"accept-encoding": "gzip"})
    assert response.status_code == 404
    assert response.headers.get("content-encoding") in (None, "gzip")
    assert response.json()["error"]["code"]


def test_loopback_callers_are_not_compressed():
    """Local-first path must not pay gzip CPU for zero transfer savings."""
    from fastapi.testclient import TestClient

    from primer3.web.app import create_app

    with TestClient(create_app(), client=("127.0.0.1", 50000)) as loopback:
        response = loopback.get("/api/v1/genomes", headers={"accept-encoding": "gzip"})
    assert response.status_code == 200
    assert response.headers.get("content-encoding") is None
    assert response.json()["total"] == len(response.json()["genomes"]) > 0
