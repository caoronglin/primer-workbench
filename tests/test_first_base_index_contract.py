"""Keep structured design coordinates independent of raw Primer3 numbering."""
from __future__ import annotations

import pytest
from pydantic import ValidationError as SchemaError

from primer3.web.errors import ValidationError as AppValidationError
from primer3.web.schemas.design import PrimerDesignRequest
from primer3.web.services.design_service import DesignService


def test_structured_design_rejects_one_based_primer3_positions(client):
    response = client.post("/api/v1/design", json={
        "sequence": "ATGC" * 80, "global_args": {"PRIMER_FIRST_BASE_INDEX": 1},
    })
    assert response.status_code == 422
    assert "PRIMER_FIRST_BASE_INDEX must be 0" in response.text


def test_structured_design_accepts_explicit_zero_based_positions():
    request = PrimerDesignRequest(
        sequence="ATGC" * 80, global_args={"PRIMER_FIRST_BASE_INDEX": 0},
    )
    assert request.global_args["PRIMER_FIRST_BASE_INDEX"] == 0


@pytest.mark.parametrize("value", [1, "1", -1, "invalid"])
def test_structured_schema_rejects_nonzero_index(value):
    with pytest.raises(SchemaError, match="PRIMER_FIRST_BASE_INDEX must be 0"):
        PrimerDesignRequest(sequence="ATGC" * 80, global_args={"PRIMER_FIRST_BASE_INDEX": value})


def test_preset_cannot_bypass_structured_zero_based_contract():
    class Presets:
        def get_preset(self, _name):
            return {"global_args": {"PRIMER_FIRST_BASE_INDEX": 1}}

    with pytest.raises(AppValidationError, match="PRIMER_FIRST_BASE_INDEX must be 0"):
        DesignService(preset_repo=Presets()).design({
            "sequence": "ATGC" * 80,
            "preset_id": "custom",
            "num_return": 3,
        })
