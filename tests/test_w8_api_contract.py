"""Deterministic W8 API smoke contracts using the existing in-process client."""

def test_w8_core_health_engine_presets_openapi(client):
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json().get("status") == "ok"

    engine = client.get("/api/v1/engine")
    assert engine.status_code == 200
    assert isinstance(engine.json(), dict)
    assert "bindings_available" in engine.json()

    presets = client.get("/api/v1/presets")
    assert presets.status_code == 200
    payload = presets.json()
    assert isinstance(payload.get("presets"), list)
    assert payload.get("count") == len(payload["presets"])

    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    spec = openapi.json()
    assert spec.get("openapi")
    assert "/api/v1/health" in spec.get("paths", {})
    assert "/api/v1/engine" in spec["paths"]
    assert "/api/v1/presets" in spec["paths"]
    assert "/api/v1/design" in spec["paths"]
