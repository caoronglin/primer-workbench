from pathlib import Path

import pytest

from primer3 import argdefaults, bindings
from tests import _simulatedbindings as simulatedbindings


PUBLIC_DATASET_CASES = [
    "primer1_input",
    "primer_gc_end_input",
    "primer_internal_input",
]


def _first_boulder_record(filename):
    raw = Path("tests/input_files", filename).read_text(encoding="utf-8")
    record = argdefaults.parse_multirecord_boulder_io(raw)[0]
    items = list(record.items())
    global_args = {key: value for key, value in items if key.startswith("PRIMER_")}
    seq_args = {key: value for key, value in items if key.startswith("SEQUENCE_")}
    return global_args, seq_args


@pytest.mark.parametrize("filename", PUBLIC_DATASET_CASES)
def test_public_primer3_inputs_match_core_wrapper(filename):
    global_args, seq_args = _first_boulder_record(filename)

    expected = simulatedbindings.design_primers(seq_args, global_args)
    actual = bindings.design_primers(seq_args, global_args=global_args)

    assert actual["PRIMER_PAIR_NUM_RETURNED"] == expected["PRIMER_PAIR_NUM_RETURNED"]
    if expected["PRIMER_PAIR_NUM_RETURNED"]:
        for key in (
                "PRIMER_LEFT_0_SEQUENCE",
                "PRIMER_RIGHT_0_SEQUENCE",
                "PRIMER_PAIR_0_PRODUCT_SIZE",
        ):
            assert actual[key] == expected[key]
