"""Typed region fields must serialize to Boulder-IO values the Primer3 bindings accept.

primer3-py treats ``SEQUENCE_EXCLUDED_REGION`` as an *appendable* tag: a flat
``[start, length]`` list is re-emitted as two single-value tags and rejected by
libprimer3, so any excluded region used to break design with an opaque
"No primers found" result. ``SEQUENCE_TARGET`` and repeated ``SEQUENCE_INCLUDED_REGION``
entries have their own serialization rules; this module pins the contract that
the design service only sends values the engine accepts.
"""
from __future__ import annotations

import pytest

from primer3.web.errors import ValidationError
from primer3.web.services.design_service import DesignService

# Balanced (~50% GC) template that reliably yields pairs with default params.
TEMPLATE = (
    "GCATCTTAGAGAGCCTAACGTGCCCTTTAAAGTCGCTTGCTTGTAAACAAGGCTGAGATCTCTTGTCCGGACGTAACTCC"
    "CTATCAGGAATCGACCCCTACCCATAAGATGGGCTTCAAGTAATTGATTAGGCAGACGTTGTACCATTACTTATAGCTT"
    "AGTTATGCAGGAGCCTGTAGATCCCGACTTAGGGACGTGACAGCAAATGGACATTTCCAAGCTAAGGACAGATAACGAC"
    "TATTAAGAAAAATCTTGGGCGACACTATACTGTAAAGCGCCGAGAATTCCGAGACGTGCATCAGCCGTAAGCAAGTCGC"
    "TTGGCCCTCGGAACCAGTAACTTGCTACCGAGAATCGCAGGAAGTTACTCCCGCCCATTAGACAGCGGGTTTAAAGTCC"
    "GGAACACTCCGGCATGTTTATGTTCGCCAAGCCAGCGTGAAAGTTTGAGTCCATGGAGTTTCGTTCTCTTTCCCAACAT"
    "CTGTTCTGAGCATCCCAACGGATGCAGGTCAATAGTACACACTATGCACCGACGGTGTGGTTAGACGCCTGCCGCCTTCC"
    "CTATCGAGGAGTTCTAACCGTGACATCCTGTAAAACCACTTGTAAGCAAGGGCCGGTAAGTTTCTGATCCAGCGCCCTT"
    "CAAAATTGACACGTATGCGGCGAGACTTCGTGGTATTGTTTGTATCCACCCCGGCGTTCCGGATCG"
)
assert len(TEMPLATE) == 700

EXCLUDED = {"start": 250, "length": 200}  # [250, 450) 0-based half-open


def _design(**overrides):
    payload = {"sequence": TEMPLATE, "num_return": 5, **overrides}
    return DesignService().design(payload)


def _spans(pair) -> list[tuple[int, int]]:
    spans = []
    if pair.get("left_length"):
        spans.append((pair["left_start"], pair["left_end"]))
    if pair.get("right_length"):
        spans.append((pair["right_binding_start"], pair["right_end"]))
    return spans


def _primers_overlap(pair, start: int, end: int) -> bool:
    """True when a primer binding site intersects [start, end)."""
    return any(s < end and e > start for s, e in _spans(pair))


def _product(pair) -> tuple[int, int]:
    return pair.get("template_start"), pair.get("template_end")


def test_single_excluded_region_is_honored():
    result = _design(excluded_regions=[EXCLUDED])
    assert result["status"] == "ok"
    assert result["pairs"], "an excluded region must not abort primer design"
    assert not result.get("raw", {}).get("error")
    assert all(not _primers_overlap(p, 250, 450) for p in result["pairs"]), (
        "no primer may bind inside the excluded interval [250,450)"
    )


def test_excluded_region_accepts_legacy_pair_lists():
    result = _design(excluded_regions=[[250, 200]])
    assert result["status"] == "ok"
    assert result["pairs"]
    assert all(not _primers_overlap(p, 250, 450) for p in result["pairs"])


def test_multiple_excluded_regions_are_honored():
    result = _design(excluded_regions=[EXCLUDED, {"start": 500, "length": 100}])
    assert result["status"] == "ok"
    assert result["pairs"], "multiple excluded regions must not abort design"
    assert all(not _primers_overlap(p, 250, 450) and not _primers_overlap(p, 500, 600)
               for p in result["pairs"])


def test_single_target_region_is_honored():
    result = _design(target_regions=[{"start": 300, "length": 100}])
    assert result["status"] == "ok"
    assert result["pairs"]
    assert all(_product(p)[0] <= 300 and _product(p)[1] >= 400 for p in result["pairs"]), (
        "every product must span the target interval [300,400)"
    )


def test_multiple_target_regions_are_honored():
    result = _design(target_regions=[{"start": 300, "length": 100}, {"start": 100, "length": 80}])
    assert result["status"] == "ok"
    assert result["pairs"], "multiple target regions must not abort design"


def test_single_included_region_is_honored():
    result = _design(included_regions=[{"start": 0, "length": 400}])
    assert result["status"] == "ok"
    assert result["pairs"]
    assert all(p["left_start"] >= 0 and p["right_end"] <= 400 for p in result["pairs"]), (
        "pairs must stay inside the included region"
    )


def test_multiple_included_regions_fail_fast_instead_of_masking():
    # libprimer3 accepts exactly one SEQUENCE_INCLUDED_REGION; the service must
    # surface that instead of letting the engine error masquerade as an empty
    # design result.
    with pytest.raises(ValidationError):
        _design(included_regions=[{"start": 0, "length": 400}, {"start": 500, "length": 100}])
