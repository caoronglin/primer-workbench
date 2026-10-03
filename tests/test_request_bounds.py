"""Batch B regression tests: response CORS on rejection, export escaping, input caps.

See plan.md (2026-09-16) P2-1 / P2-2 / P2-3.
"""
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient

from primer3.web.schemas.common import MAX_REQUEST_SEQUENCE_LENGTH
from primer3.web.schemas.design import MAX_DESIGN_SEQUENCE_LENGTH


def _client(monkeypatch, tmp_path, **env):
    from primer3.web.app import create_app

    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return TestClient(create_app())


class TestRejectedOversizeRequestKeepsCors:
    """P2-1: a 413 must stay readable for cross-origin browser clients."""

    def test_413_carries_cors_and_request_id(self, monkeypatch, tmp_path):
        client = _client(
            monkeypatch,
            tmp_path,
            PRIMER_MAX_UPLOAD_SIZE="1024",
            PRIMER_MAX_PARSE_SIZE="1024",
        )
        response = client.post(
            "/api/v1/sequence/analyze",
            content=b"x" * 4096,
            headers={"Content-Type": "application/json", "Origin": "http://localhost:5173"},
        )
        assert response.status_code == 413
        assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
        assert response.headers["access-control-allow-credentials"] == "true"
        assert response.headers.get("x-request-id")

    def test_disallowed_origin_is_not_reflected_on_413(self, monkeypatch, tmp_path):
        client = _client(
            monkeypatch,
            tmp_path,
            PRIMER_MAX_UPLOAD_SIZE="1024",
            PRIMER_MAX_PARSE_SIZE="1024",
        )
        response = client.post(
            "/api/v1/sequence/analyze",
            content=b"x" * 4096,
            headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
        )
        assert response.status_code == 413
        assert "access-control-allow-origin" not in response.headers

    def test_preflight_still_works(self, monkeypatch, tmp_path):
        client = _client(monkeypatch, tmp_path)
        response = client.options(
            "/api/v1/sequence/analyze",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


class TestExportFormulaEscaping:
    """P2-2: user text must not reach spreadsheets as a formula."""

    @pytest.mark.parametrize("payload", ["=1+1", "@SUM(1+1)*cmd", "+1", "-2", "\t=1+1", "\r=1+1"])
    def test_csv_and_tsv_escape_leading_formula_characters(self, payload):
        from primer3.web.services.export_service import get_export_service

        service = get_export_service()
        data = {"pairs": [{"pair_id": 0, "left_seq": "ACGTACGTACGT"}], "pair_count": 1, "sequence_name": payload}
        for fmt in ("csv", "tsv"):
            content, _media, _name = service.export(data, fmt, "primer3-test")
            text = content.decode("utf-8")
            assert "'" + payload in text
            assert "ACGTACGTACGT" in text

    def test_xlsx_stores_escaped_text_not_a_formula(self):
        from openpyxl import load_workbook

        from primer3.web.services.export_service import get_export_service

        data = {"pairs": [{"pair_id": 0, "left_seq": "ACGTACGTACGT"}], "pair_count": 1, "sequence_name": "=1+1"}
        content, _media, _name = get_export_service().export(data, "xlsx", "primer3-test")
        sheet = load_workbook(io.BytesIO(content)).active
        headers = [cell.value for cell in sheet[1]]
        row = {header: cell for header, cell in zip(headers, sheet[2])}
        assert row["name"].data_type == "s"
        assert row["name"].value == "'=1+1"
        assert row["left_seq"].value == "ACGTACGTACGT"

    def test_plain_values_and_numbers_are_unchanged(self):
        import pandas as pd

        from primer3.web.services.export_service import get_export_service

        frame = pd.DataFrame([{"name": "sample-1", "left_tm": 58.5, "left_seq": "ACGTACGT"}])
        content = get_export_service().to_csv(frame).decode("utf-8")
        assert "sample-1" in content
        assert "58.5" in content
        assert "'sample-1" not in content

    def test_missing_and_empty_frames_still_export(self):
        from primer3.web.services.export_service import get_export_service

        service = get_export_service()
        empty = service.pairs_to_dataframe([])
        assert service.to_csv(empty).decode("utf-8").startswith("pair_id,name,")
        assert service.to_xlsx(empty)

    def test_boulder_io_is_not_escaped(self):
        from primer3.web.services.export_service import get_export_service

        content = get_export_service().to_boulder_io([{"left_seq": "ACGTACGT"}]).decode("utf-8")
        assert "PRIMER_LEFT_0_SEQUENCE=ACGTACGT" in content


class TestSequenceTextLimits:
    """P2-3: dict-body endpoints must bound in-memory text."""

    def test_declared_limit_matches_design_and_stays_bounded(self):
        assert MAX_REQUEST_SEQUENCE_LENGTH == MAX_DESIGN_SEQUENCE_LENGTH
        # Raised from 1,000,000 to a still finite, explicit 10,000,000 ceiling.
        assert MAX_REQUEST_SEQUENCE_LENGTH == 10_000_000

    def test_previous_one_mebibyte_limit_is_now_accepted(self, client):
        """Pin the behaviour change: text just over the old ceiling is accepted."""
        assert MAX_REQUEST_SEQUENCE_LENGTH >= 1_000_001
        response = client.post(
            "/api/v1/sequence/analyze",
            json={"sequence": "A" * 1_000_001, "window_size": 1000},
        )
        assert response.status_code == 200, response.text[:200]
        assert response.json()["length"] == 1_000_001

    @pytest.fixture
    def tiny_limit(self, monkeypatch):
        from primer3.web import input_limits

        monkeypatch.setattr(input_limits, "MAX_REQUEST_SEQUENCE_LENGTH", 32)

    @pytest.mark.parametrize(
        ("path", "body"),
        [
            ("/api/v1/sequence/analyze", {"sequence": "A" * 33}),
            ("/api/v1/sequence/reverse-complement", {"sequence": "A" * 33}),
            ("/api/v1/sequence/extract", {"sequence": "A" * 33, "start": 0, "end": 5}),
            ("/api/v1/sequence/filter", {"sequence": "A" * 33}),
            ("/api/v1/primer3/run", {"operation": "calc_tm", "args": {"sequence": "A" * 33}}),
            ("/api/v1/quality/analyze", {"left_sequence": "A" * 33, "right_sequence": "C" * 10}),
            ("/api/analyze", {"sequence": "A" * 33}),
            ("/api/sequence/reverse-complement", {"sequence": "A" * 33}),
            ("/api/sequence/extract", {"sequence": "A" * 33, "start": 0, "end": 5}),
            ("/api/sequence/filter", {"sequence": "A" * 33}),
        ],
    )
    def test_oversized_text_is_rejected(self, tiny_limit, client, path, body):
        response = client.post(path, json=body)
        assert response.status_code == 422, (path, response.text[:200])
        assert "33" in response.text or "32" in response.text

    def test_within_limit_still_succeeds(self, tiny_limit, client):
        response = client.post("/api/v1/sequence/analyze", json={"sequence": "A" * 32})
        assert response.status_code == 200
        assert response.json()["length"] == 32

    def test_non_string_payload_keeps_previous_behaviour(self, tiny_limit, client):
        response = client.post("/api/v1/sequence/analyze", json={"sequence": 12345})
        assert response.status_code == 200
        assert response.json()["sequence"] == "12345"

    def test_thermo_schema_bounds_sequence_length(self):
        from pydantic import ValidationError

        from primer3.web.schemas.thermo import PairThermoRequest, ThermoRequest

        with pytest.raises(ValidationError):
            ThermoRequest(sequence="A" * (MAX_REQUEST_SEQUENCE_LENGTH + 1))
        with pytest.raises(ValidationError):
            PairThermoRequest(
                left_sequence="A" * (MAX_REQUEST_SEQUENCE_LENGTH + 1),
                right_sequence="ACGT",
            )


class TestLocalSpecificityTemplateAliasIsBounded:
    """A dict-body alias must not route around the declared sequence cap.

    ``template_seq`` is bounded by ``LocalSpecificityRequest``, but the
    ``sequence`` alias was read straight out of the raw body *after* pydantic
    had dropped it, so one field name cost 0.1 s / 422 and the other 103.8 s /
    200 for the same 10 MB payload.  The service is stubbed here so the red
    state costs a millisecond instead of pinning an anyio thread for two
    minutes: what is under test is whether the service is reached at all.
    """

    @pytest.fixture
    def calls(self, monkeypatch):
        from primer3.web.services import specificity_service

        seen: list[tuple] = []

        def fake_check(self, *args, **kwargs):
            seen.append(args)
            return {"binding_sites": [], "total_sites": 0}

        monkeypatch.setattr(
            specificity_service.SpecificityService, "check_local_single", fake_check
        )
        return seen

    @pytest.mark.parametrize("field", ["template_seq", "sequence"])
    def test_oversized_template_is_rejected(self, calls, client, field):
        response = client.post(
            "/api/v1/specificity/local",
            json={"primer_seq": "ACGTACGTACGTACGT", field: "A" * (MAX_REQUEST_SEQUENCE_LENGTH + 1)},
        )
        assert response.status_code == 422, (field, response.text[:200])
        assert calls == []

    @pytest.mark.parametrize("field", ["template_seq", "sequence"])
    def test_bounded_template_still_reaches_the_service(self, calls, client, field):
        response = client.post(
            "/api/v1/specificity/local",
            json={"primer_seq": "ACGTACGTACGTACGT", field: "ACGT" * 8},
        )
        assert response.status_code == 200, response.text[:200]
        assert len(calls) == 1

    def test_canonical_name_still_wins_over_the_alias(self, calls, client):
        response = client.post(
            "/api/v1/specificity/local",
            json={
                "primer_seq": "ACGTACGTACGTACGT",
                "template_seq": "ACGTACGTACGTACGT",
                "sequence": "TTTTTTTTTTTTTTTT",
            },
        )
        assert response.status_code == 200, response.text[:200]
        assert calls[0][1] == "ACGTACGTACGTACGT"

    def test_non_string_alias_is_bounded_after_coercion(self, calls, client):
        # The service coerces through str(), so a list alias of a million
        # entries is a ten-megabyte scan.  The cap has to be applied to the
        # coerced text, not only to str payloads.
        response = client.post(
            "/api/v1/specificity/local",
            json={
                "primer_seq": "ACGTACGTACGTACGT",
                "sequence": ["A"] * (MAX_REQUEST_SEQUENCE_LENGTH + 1),
            },
        )
        assert response.status_code == 422, response.text[:200]
        assert calls == []
