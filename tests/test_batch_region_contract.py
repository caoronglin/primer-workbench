"""Batch constraints must survive validation without changing Primer3 semantics."""
from __future__ import annotations

import pandas as pd
import pytest

from primer3.web.errors import ValidationError
from primer3.web.services import batch_service


@pytest.fixture
def run_batch(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    service = batch_service.BatchService()
    seen = {}

    class Runner:
        def design_primers(self, seq_args, global_args):
            seen.update(seq_args)
            return {"PRIMER_PAIR_NUM_RETURNED": 0}

    monkeypatch.setattr(batch_service, "get_runner", Runner)

    def run(**params):
        table = pd.DataFrame([{"sequence": "ACGT" * 100, "region": "10-300", "size": "80-200"}])
        result = service.process_batch(table, params=params)
        assert result["successful_rows"] == 1, result
        return seen

    return run


@pytest.mark.parametrize("value", [[10, 300], (10, 300), [[10, 300]]])
def test_single_included_region(run_batch, value):
    assert run_batch(included_region=value)["SEQUENCE_INCLUDED_REGION"] == [10, 300]


@pytest.mark.parametrize("value", [[10, 20], [[10, 20]], [[10, 20], [80, 30]]])
def test_target_regions(run_batch, value):
    expected = [value] if isinstance(value[0], int) else value
    assert run_batch(target_region=value)["SEQUENCE_TARGET"] == expected


def test_excluded_regions_remain_nested(run_batch):
    regions = [[5, 10], [300, 10]]
    assert run_batch(excluded_regions=regions)["SEQUENCE_EXCLUDED_REGION"] == regions


@pytest.mark.parametrize("field", ["included_region", "target_region", "excluded_regions"])
@pytest.mark.parametrize("value", [
    [[100]], [[]], [[100, 0]], [[100, -5]], [["100", 150]],
    [[100, 150, 200]], [100], "100-250", {"start": 100},
    [[100, 150], [200]], [[True, 20]], [[1.5, 20]],
])
def test_invalid_shared_regions_raise_before_processing(run_batch, field, value):
    with pytest.raises(ValidationError, match=field):
        run_batch(**{field: value})


def test_multiple_included_regions_are_not_silently_dropped(run_batch):
    with pytest.raises(ValidationError, match="included_region"):
        run_batch(included_region=[[10, 100], [200, 100]])


def test_column_parsers_remain_methods(run_batch):
    args = run_batch(included_region_column="region", product_size_range_column="size")
    assert args["SEQUENCE_INCLUDED_REGION"] == [10, 290]
