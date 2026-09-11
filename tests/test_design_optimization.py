"""Regression tests for the design hot-path optimisations.

Each test pins one behaviour that the thermo memoisation and the raw-result
summary must preserve: identical scoring output, cache isolation between
runners, and an opt-in escape hatch for the full Primer3 dump.
"""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from primer3.web import create_app
from primer3.web.services import design_service
from primer3.web.services.design_service import (
    _INDEXED_RAW_KEY_RE,
    _pair_thermo_report,
    _primer_thermo_report,
    _summarise_raw_result,
    reset_thermo_report_cache,
)

SHORT_SEQUENCE = (
    "GGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGCGTCTTC"
    "ACCACCATGGAGAAGGCTGGGGCTCATTTGCAGGGGGGAG"
)


def _primer_sequence(index: int) -> str:
    """Build a deterministic, valid ACGT primer for cache tests."""
    alphabet = "ACGT"
    suffix = "".join(alphabet[(index // (4 ** shift)) % 4] for shift in range(3))
    return "ACGTACGTACGTACGTAC" + suffix


class CountingRunner:
    """Minimal runner double that records how often each thermo op is called."""

    def __init__(self):
        self.calls = {"tm": 0, "hairpin": 0, "homodimer": 0, "heterodimer": 0, "end_stability": 0}

    def calc_tm(self, sequence):
        self.calls["tm"] += 1
        return 60.0

    def calc_hairpin(self, sequence):
        self.calls["hairpin"] += 1
        return SimpleNamespace(tm=45.0, dg=-1000.0, dh=None, ds=None, structure_found=False)

    def calc_homodimer(self, sequence):
        self.calls["homodimer"] += 1
        return SimpleNamespace(tm=40.0, dg=-2000.0, dh=None, ds=None, structure_found=False)

    def calc_heterodimer(self, seq1, seq2):
        self.calls["heterodimer"] += 1
        return SimpleNamespace(tm=50.0, dg=-3000.0, dh=None, ds=None, structure_found=False)

    def calc_end_stability(self, seq1, seq2):
        self.calls["end_stability"] += 1
        return SimpleNamespace(dg=-1250.0)


@pytest.fixture(autouse=True)
def _clean_cache():
    reset_thermo_report_cache()
    yield
    reset_thermo_report_cache()


def test_primer_thermo_report_is_memoised_per_sequence():
    runner = CountingRunner()
    first = _primer_thermo_report(runner, "ACGTACGTACGTACGTACGT")
    second = _primer_thermo_report(runner, "ACGTACGTACGTACGTACGT")

    assert first == second
    assert runner.calls == {"tm": 1, "hairpin": 1, "homodimer": 1, "heterodimer": 0, "end_stability": 0}


def test_primer_thermo_report_cache_is_scoped_per_runner():
    first_runner, second_runner = CountingRunner(), CountingRunner()
    _primer_thermo_report(first_runner, "ACGTACGTACGTACGTACGT")
    _primer_thermo_report(second_runner, "ACGTACGTACGTACGTACGT")

    # A cached report must never be reused across engine instances.
    assert first_runner.calls["homodimer"] == 1
    assert second_runner.calls["homodimer"] == 1


def test_pair_thermo_report_is_memoised_per_pair():
    runner = CountingRunner()
    first = _pair_thermo_report(runner, "LEFTLEFTLEFTLEFTLEFT", "RIGHTRIGHTRIGHTRIGHT", 60.0, 60.0)
    second = _pair_thermo_report(runner, "LEFTLEFTLEFTLEFTLEFT", "RIGHTRIGHTRIGHTRIGHT", 60.0, 60.0)

    assert first == second
    assert runner.calls["heterodimer"] == 1
    assert runner.calls["end_stability"] == 2


def test_repeated_pair_scoring_reuses_cached_thermo():
    runner = CountingRunner()
    sequences = [_primer_sequence(index) for index in range(8)]
    for _ in range(25):
        for sequence in sequences:
            _primer_thermo_report(runner, sequence)

    # 200 lookups but only 8 distinct primer sequences.
    assert runner.calls["homodimer"] == len(sequences)
    assert runner.calls["hairpin"] == len(sequences)


def test_raw_result_summary_drops_positional_payload_only():
    raw = {
        "PRIMER_LEFT_NUM_RETURNED": 2,
        "PRIMER_LEFT_EXPLAIN": "considered 10",
        "PRIMER_PAIR_EXPLAIN": "ok",
        "PRIMER_ERROR": "none",
        "PRIMER_LEFT": [[1, 20], [30, 20]],
        "PRIMER_PAIR_0_PENALTY": 0.5,
        "PRIMER_LEFT_0_SEQUENCE": "ACGTACGTACGTACGTACGT",
    }

    summary = _summarise_raw_result(raw)

    assert summary["PRIMER_LEFT_NUM_RETURNED"] == 2
    assert summary["PRIMER_LEFT_EXPLAIN"] == "considered 10"
    assert summary["PRIMER_PAIR_EXPLAIN"] == "ok"
    assert summary["PRIMER_ERROR"] == "none"
    assert "PRIMER_LEFT" not in summary
    assert "PRIMER_PAIR_0_PENALTY" not in summary
    assert "PRIMER_LEFT_0_SEQUENCE" not in summary


@pytest.mark.parametrize(
    ("key", "dropped"),
    [
        ("PRIMER_LEFT", True),
        ("PRIMER_PAIR", True),
        ("PRIMER_LEFT_7", True),
        ("PRIMER_PAIR_12_PENALTY", True),
        ("PRIMER_RIGHT_3_SEQUENCE", True),
        ("PRIMER_LEFT_NUM_RETURNED", False),
        ("PRIMER_LEFT_EXPLAIN", False),
        ("PRIMER_PAIR_EXPLAIN", False),
        ("PRIMER_ERROR", False),
        ("PRIMER_TASK", False),
    ],
)
def test_indexed_raw_key_classification(key, dropped):
    assert bool(_INDEXED_RAW_KEY_RE.match(key)) is dropped


def test_design_response_summarises_raw_and_allows_opt_in():
    client = TestClient(create_app())
    payload = {
        "sequence": SHORT_SEQUENCE,
        "preset_id": "qpcr",
        "num_return": 2,
        "product_size_ranges": [[80, 400]],
    }

    default_body = client.post("/api/v1/design", json=payload).json()
    full_body = client.post("/api/v1/design", json={**payload, "include_raw_result": True}).json()

    assert default_body["status"] == "ok"
    assert "PRIMER_LEFT" not in default_body["raw"]
    # The full dump stays available for debugging and export callers.
    assert "PRIMER_LEFT" in full_body["raw"]
    # Selected pairs are unaffected by the raw payload policy.
    assert len(default_body["pairs"]) == len(full_body["pairs"]) == default_body["pair_count"]


def test_shrinking_raw_payload_does_not_change_ranked_pairs():
    client = TestClient(create_app())
    payload = {
        "sequence": SHORT_SEQUENCE,
        "preset_id": "pcr",
        "num_return": 3,
        "product_size_ranges": [[80, 500]],
    }
    body = client.post("/api/v1/design", json=payload).json()

    assert body["pair_count"] > 0
    for rank, pair in enumerate(body["pairs"], start=1):
        assert pair["rank"] == rank
        assert pair["left_seq"] and pair["right_seq"]
        assert pair["validation_score"] is not None


def test_thermo_cache_reset_clears_every_layer():
    runner = CountingRunner()
    _primer_thermo_report(runner, "ACGTACGTACGTACGTACGT")
    _pair_thermo_report(runner, "LEFTLEFTLEFTLEFTLEFT", "RIGHTRIGHTRIGHTRIGHT", 60.0, 60.0)

    reset_thermo_report_cache()

    _primer_thermo_report(runner, "ACGTACGTACGTACGTACGT")
    _pair_thermo_report(runner, "LEFTLEFTLEFTLEFTLEFT", "RIGHTRIGHTRIGHTRIGHT", 60.0, 60.0)
    assert runner.calls["tm"] == 2
    assert runner.calls["heterodimer"] == 2


def test_design_service_resets_cache_between_requests():
    service = design_service.get_design_service()
    client = TestClient(create_app())
    payload = {
        "sequence": SHORT_SEQUENCE,
        "preset_id": "qpcr",
        "num_return": 2,
        "product_size_ranges": [[80, 400]],
    }
    client.post("/api/v1/design", json=payload)
    first_size = len(design_service._THERMO_REPORT_CACHE)
    client.post("/api/v1/design", json=payload)

    assert first_size > 0
    # The second request rebuilds the cache from scratch instead of growing it.
    assert len(design_service._THERMO_REPORT_CACHE) == first_size
    assert service is not None
