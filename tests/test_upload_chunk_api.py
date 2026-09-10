from __future__ import annotations

from primer3.web.settings import get_settings


def test_chunk_endpoint_accepts_a_bounded_raw_body(client):
    init = client.post("/api/v1/uploads", data={"filename": "reference.fa", "file_size": 8})
    assert init.status_code == 200
    init_data = init.json()
    upload_id = init_data["upload_id"]
    assert init_data["chunk_size"] == get_settings().chunk_size

    response = client.post(
        f"/api/v1/uploads/{upload_id}/chunks?chunk_index=0",
        content=b">chr1\nA",
        headers={"x-chunk-sha256": "afd38ef74f15c9984de8d1816f12c3ed4a466e0203220b881bb4e5883c21278d"},
    )

    assert response.status_code == 200
    assert response.json()["chunks"] == [0]


def test_chunk_endpoint_rejects_oversized_raw_body_before_storage(client):
    chunk_size = get_settings().chunk_size
    init = client.post("/api/v1/uploads", data={"filename": "reference.fa", "file_size": chunk_size + 1})
    assert init.status_code == 200
    upload_id = init.json()["upload_id"]

    response = client.post(
        f"/api/v1/uploads/{upload_id}/chunks?chunk_index=0",
        content=b"A" * (chunk_size + 1),
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"
