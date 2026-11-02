"""P1 regression tests for client-controlled 500s on ``POST /api/v1/batch/design``.

Three independently confirmed defects, all of the same class — the endpoint
trusted the *structure* of client input and then used it as a mapping / object:

* **Defect A** (multipart) ``params_json`` was only guarded against
  ``json.JSONDecodeError``.  ``json.loads`` happily returns any JSON value, so
  ``null`` / ``[]`` / ``5`` / ``true`` / ``"str"`` produced a non-dict
  ``params`` and crashed at ``params["sequence_column"] = ...`` with a
  ``TypeError`` → HTTP 500 ``internal_error``.  It must be 422.
* **Defect B** (JSON) ``designs`` was only checked to be a ``list``; the
  elements were used directly with ``.get(...)``.  A string / int / null
  element raised ``AttributeError`` → HTTP 500.  It must be 422 and name the
  offending index.
* **Defect C** (JSON, same class, found during the audit) ``text`` was used as
  a string without a type check, so a non-string truthy ``text`` crashed in
  ``_parse_text_input`` (``.splitlines``) → HTTP 500.  It must be 422.

The core assertion of this module is that no request below ever yields
``500`` / ``internal_error``.
"""
from __future__ import annotations

import pytest

BATCH_URL = "/api/v1/batch/design"


def _error_code(response) -> str | None:
    """Read the error code from the repository's ``{"error": {"code": ...}}`` body."""
    try:
        body = response.json()
    except Exception:  # pragma: no cover - defensive: non-JSON body means no contract
        return None
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict) and error.get("code"):
            return str(error["code"])
        if body.get("error_code"):
            return str(body["error_code"])
    return None


def _assert_no_server_error(response) -> None:
    """The regression this module guards: never 500 / ``internal_error``."""
    assert response.status_code != 500, f"got 500: {response.text[:400]}"
    assert "internal_error" not in response.text, response.text[:400]


def _assert_client_error(response) -> None:
    _assert_no_server_error(response)
    assert 400 <= response.status_code < 500, f"expected 4xx, got {response.status_code}: {response.text[:400]}"
    assert _error_code(response), f"missing error code in body: {response.text[:400]}"


def _multipart_files() -> dict:
    csv = "name,sequence\nseq1,ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT\n"
    return {"file": ("batch.csv", csv.encode(), "text/csv")}


class TestMultipartParamsJson:
    """Defect A — ``params_json`` must be a JSON object or a 422."""

    @pytest.mark.parametrize(
        "params_json",
        ["null", "[]", "5", "true", '"str"'],
    )
    def test_non_object_params_json_is_rejected(self, client, params_json):
        r = client.post(
            BATCH_URL,
            files=_multipart_files(),
            data={"params_json": params_json},
        )
        _assert_client_error(r)
        assert _error_code(r) == "validation_error", r.text[:400]
        body = r.json()
        details = body["error"].get("details") or {}
        assert details.get("field") == "params_json", body
        assert details.get("expected") == "object", body
        assert details.get("actual"), body

    def test_valid_object_params_json_is_accepted(self, client):
        r = client.post(
            BATCH_URL,
            files=_multipart_files(),
            data={"params_json": '{"num_return": 1, "preset_id": "qpcr"}'},
        )
        _assert_no_server_error(r)
        assert r.status_code in (200, 202), r.text[:400]
        assert "job_id" in r.json()

    def test_empty_params_json_keeps_default(self, client):
        """Unchanged behaviour: an absent/empty field still defaults to ``{}``."""
        r = client.post(BATCH_URL, files=_multipart_files(), data={"params_json": ""})
        _assert_no_server_error(r)
        assert r.status_code in (200, 202), r.text[:400]


class TestDesignsElementTypes:
    """Defect B — every ``designs[i]`` must be an object, with the index named."""

    @pytest.mark.parametrize(
        "designs",
        [
            ["ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT"],
            [5],
            [None],
        ],
    )
    def test_non_object_design_element_is_rejected(self, client, designs):
        r = client.post(BATCH_URL, json={"designs": designs})
        _assert_client_error(r)
        assert _error_code(r) == "validation_error", r.text[:400]
        body = r.json()
        details = body["error"].get("details") or {}
        assert details.get("index") == 0, body
        assert details.get("field") == "designs[0]", body
        assert details.get("expected") == "object", body
        assert details.get("actual"), body
        assert "designs[0]" in body["error"]["message"], body

    def test_bad_element_index_is_reported(self, client):
        """The reported index must locate the offending row, not always ``0``."""
        r = client.post(
            BATCH_URL,
            json={
                "designs": [
                    {"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT"},
                    {"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT"},
                    {"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT"},
                    5,
                ]
            },
        )
        _assert_client_error(r)
        details = r.json()["error"].get("details") or {}
        assert details.get("index") == 3, r.text[:400]
        assert details.get("field") == "designs[3]", r.text[:400]

    def test_valid_designs_object_is_accepted(self, client):
        r = client.post(
            BATCH_URL,
            json={"designs": [{"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT"}]},
        )
        _assert_no_server_error(r)
        assert r.status_code in (200, 202), r.text[:400]
        assert "job_id" in r.json()


class TestDesignsValueTypes:
    """Defect D (same class, value-type dimension) — ``designs[i]`` members.

    The element-level guard only proved the *container* was an object; the
    values inside it were copied into a DataFrame column untouched.  A list
    ``name`` then reached ``pd.notna`` in ``batch_service.process_batch`` on a
    line outside the per-row ``try``, raised ``ValueError: The truth value of
    an array with more than one element is ambiguous``, and took the *whole*
    batch down — two valid sequences alongside it never ran and
    ``batch_summary`` came back ``null``.  It must be a 422 naming the row.
    """

    _BAD_ROWS = [
        (1, "name", ["x", "y"]),
        (1, "name", {"a": 1}),
        (1, "preset_id", ["p", "q"]),
        (1, "product_min", [100, 200]),
        (1, "product_max", [400]),
    ]

    @pytest.mark.parametrize(("index", "field", "value"), _BAD_ROWS)
    def test_container_valued_member_is_rejected(self, client, index, field, value):
        row = {"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT"}
        if field.startswith("product_"):
            # Both bounds are required together, so supply a valid counterpart.
            other = "product_max" if field == "product_min" else "product_min"
            row[other] = 400 if field == "product_min" else 80
        row[field] = value
        r = client.post(
            BATCH_URL,
            json={"designs": [{"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT"}, row]},
        )
        _assert_client_error(r)
        assert _error_code(r) == "validation_error", r.text[:400]
        details = r.json()["error"].get("details") or {}
        assert details.get("index") == index, r.text[:400]
        assert details.get("field") == f"designs[{index}].{field}", r.text[:400]
        assert "designs[1]" in r.json()["error"]["message"], r.text[:400]

    def test_product_bounds_must_be_ordered(self, client):
        r = client.post(
            BATCH_URL,
            json={
                "designs": [
                    {
                        "sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT",
                        "product_min": 500,
                        "product_max": 100,
                    }
                ]
            },
        )
        _assert_client_error(r)
        assert _error_code(r) == "validation_error", r.text[:400]
        assert "product_min" in r.json()["error"]["message"], r.text[:400]

    def test_non_numeric_product_bounds_are_rejected(self, client):
        r = client.post(
            BATCH_URL,
            json={
                "designs": [
                    {
                        "sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT",
                        "product_min": "80",
                        "product_max": 400,
                    }
                ]
            },
        )
        _assert_client_error(r)
        assert _error_code(r) == "validation_error", r.text[:400]

    @pytest.mark.parametrize(
        "row",
        [
            {"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT", "name": "run-a", "preset_id": "qpcr"},
            {"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT", "name": "run-b", "product_min": 80, "product_max": 400},
            {"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT", "product_min": 80.0, "product_max": 400.0},
            {"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT", "name": ""},
            {"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT", "name": None},
        ],
    )
    def test_scalar_rows_are_still_accepted(self, client, row):
        r = client.post(BATCH_URL, json={"designs": [row]})
        _assert_no_server_error(r)
        assert r.status_code in (200, 202), r.text[:400]
        assert "job_id" in r.json()

    def test_a_rejected_row_never_queues_a_job(self, client):
        """No half-built batch may be left behind for the worker to crash on."""
        r = client.post(
            BATCH_URL,
            json={
                "designs": [
                    {"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT", "name": "ok"},
                    {"sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT", "name": ["x", "y"]},
                ]
            },
        )
        _assert_client_error(r)
        assert "job_id" not in r.json()


class TestBatchCellGuardSurvivesContainerCells:
    """The service-side half of Defect D: one unusable cell must not sink the job.

    ``process_batch`` is also reached from the CSV/TSV/XLSX upload path, which
    never passes through the JSON guard, so the worker itself has to survive a
    container cell.  ``pd.notna`` raises on one from a line outside the
    per-row ``try``, which turned a single bad cell into a lost batch.
    """

    def test_container_name_cell_does_not_abort_the_batch(self, tmp_path, monkeypatch):
        import pandas as pd

        from primer3.web.services.batch_service import BatchService

        monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
        service = BatchService()
        table = pd.DataFrame(
            [
                {"name": ["not", "a", "label"], "sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT"},
                {"name": "fine", "sequence": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT"},
            ]
        )

        result = service.process_batch(table, params={"sequence_column": "sequence", "name_column": "name"})

        assert result["total_rows"] == 2
        # The row next to the bad one is still processed; before the guard the
        # job raised out of process_batch and neither row produced a result.
        assert len(result["rows"]) == 2
        assert result["rows"][1]["row_id"] == "fine" or result["rows"][1]["name"] == "fine"

    @pytest.mark.parametrize(
        ("value", "present"),
        [
            (["a"], False),
            ({"a": 1}, False),
            ({"a", "b"}, False),
            (("a", "b"), False),
            (float("nan"), False),
            (None, False),
            ("label", True),
            (7, True),
            (0, True),
            (False, True),
        ],
    )
    def test_cell_presence_contract(self, value, present):
        from primer3.web.services.batch_service import _cell_is_present

        assert _cell_is_present(value) is present


class TestTextType:
    """Defect C (same class) — a non-string ``text`` must be a 422."""

    @pytest.mark.parametrize("text", [5, ["ATGCGTACGT"], {"a": 1}, True])
    def test_non_string_text_is_rejected(self, client, text):
        r = client.post(BATCH_URL, json={"text": text})
        _assert_client_error(r)
        assert _error_code(r) == "validation_error", r.text[:400]
        details = r.json()["error"].get("details") or {}
        assert details.get("field") == "text", r.text[:400]
        assert details.get("expected") == "string", r.text[:400]

    def test_string_text_still_works(self, client):
        r = client.post(BATCH_URL, json={"text": "ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT"})
        _assert_no_server_error(r)
        assert r.status_code in (200, 202), r.text[:400]
        assert "job_id" in r.json()


class TestNoServerErrorsAcrossReportedPayloads:
    """Single sweep restating the core contract: these inputs must never 500."""

    @pytest.mark.parametrize(
        ("json_body", "form_data"),
        [
            ({"designs": ["ATGCGTACGATCGATCGTAGCTAGCTAGCATCGATCGAT"]}, None),
            ({"designs": [5]}, None),
            ({"designs": [None]}, None),
            ({"text": 5}, None),
            (None, {"params_json": "null"}),
            (None, {"params_json": "[]"}),
            (None, {"params_json": "5"}),
            (None, {"params_json": "true"}),
            (None, {"params_json": '"str"'}),
        ],
    )
    def test_never_internal_error(self, client, json_body, form_data):
        if json_body is not None:
            r = client.post(BATCH_URL, json=json_body)
        else:
            r = client.post(BATCH_URL, files=_multipart_files(), data=form_data)
        _assert_no_server_error(r)
        assert r.status_code in (200, 202, 400, 422), r.text[:400]
