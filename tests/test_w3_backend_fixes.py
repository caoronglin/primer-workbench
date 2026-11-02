"""Regression tests for the Wave 3 hardening (raw args, local limits, types)."""


class TestRawArgumentGuard:
    def test_preset_rejects_unsafe_global_args(self, client):
        r = client.post("/api/v1/presets", json={
            "name": "unsafe",
            "global_args": {"PRIMER_MISPRIMING_LIBRARY": "/tmp/evil-lib"},
        })
        assert 400 <= r.status_code < 500, r.status_code

    def test_batch_rejects_unsafe_global_args(self, client):
        r = client.post("/api/v1/batch/design", json={
            "designs": [{"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCG"}],
            "params": {"global_args": {"PRIMER_THERMODYNAMIC_PARAMETERS_PATH": "/tmp/evil"}},
        })
        assert 400 <= r.status_code < 500, r.status_code


class TestLocalSpecificityBounds:
    def test_rejects_oversized_primer(self, client):
        from primer3.web.schemas.common import MAX_REQUEST_SEQUENCE_LENGTH

        r = client.post("/api/v1/specificity/local", json={
            "primer_seq": "A" * (MAX_REQUEST_SEQUENCE_LENGTH + 1),
            "template_seq": "ACGTACGTACGT",
        })
        assert r.status_code == 422, r.status_code


class TestSequenceArgTypes:
    def test_analyze_rejects_string_window_size(self, client):
        r = client.post("/api/v1/sequence/analyze", json={"sequence": "ACGT" * 20, "window_size": "abc"})
        assert 400 <= r.status_code < 500, r.status_code

    def test_analyze_rejects_float_window_size(self, client):
        r = client.post("/api/v1/sequence/analyze", json={"sequence": "ACGT" * 20, "window_size": 60.5})
        assert 400 <= r.status_code < 500, r.status_code

    def test_extract_coerces_numeric_strings_without_500(self, client):
        # Previously start/end "0"/"4" compared str < int and returned 500.
        r = client.post("/api/v1/sequence/extract", json={"sequence": "ACGTACGTACGT", "start": "0", "end": "4"})
        assert r.status_code != 500, r.status_code
        if r.status_code == 200:
            assert r.json()["sequence"] == "ACGT"
