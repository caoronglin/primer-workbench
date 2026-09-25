"""Regression tests for the experimental bisulfite methylation primer design.

The methylation workflow (MethPrimer-inspired BSP/MSP) shipped without any
backend test. These tests pin its documented behaviour: bisulfite conversion,
CpG island prediction, the BSP no-CpG rule, the MSP M/U pairing rule, the
relaxed-fallback contract, and the API contract (experimental flag, citation,
honest status).

Templates are generated deterministically: repetitive templates make Primer3
either reject every candidate or crawl, so the fixtures use seeded random
sequence instead of tandem repeats.
"""
from __future__ import annotations

import random

import pytest
from fastapi.testclient import TestClient

from primer3.web.services.methylation_service import (
    MethylationDesignService,
    _annotate_pair,
    _bsp_allowed,
    _msp_allowed,
    _pair_match,
    _primer_context,
    _region_stats,
    _target_plans,
    bisulfite_convert,
    predict_cpg_islands,
)


def _cpg_free(length: int, seed: int) -> str:
    """Deterministic ~45-55% GC sequence with no CG dinucleotide."""
    rng = random.Random(seed)
    out: list[str] = []
    while len(out) < length:
        base = rng.choice("ACGT")
        if out and out[-1] == "C" and base == "G":
            continue
        out.append(base)
    return "".join(out)


def _cpg_rich(length: int, seed: int, cpg_rate: float = 0.15) -> str:
    """Deterministic CpG-dense sequence (methylation island material)."""
    rng = random.Random(seed)
    out: list[str] = []
    while len("".join(out)) < length:
        out.append("CG" if rng.random() < cpg_rate else rng.choice("ACGT"))
    return "".join(out)[:length]


CPG_FREE = _cpg_free(400, 7)                    # strict-BSP designable template
assert "CG" not in CPG_FREE
FLANK = _cpg_free(200, 7)
ISLAND_TEMPLATE = FLANK + "CG" * 100 + FLANK     # classic dense CpG island
RANDOM_ISLAND_TEMPLATE = _cpg_free(200, 7) + _cpg_rich(400, 11) + _cpg_free(200, 8)


def _design(sequence: str, **overrides):
    payload = {"sequence": sequence, "num_return": 3}
    payload.update(overrides)
    return MethylationDesignService().design(payload)


# ---------------------------------------------------------------------------
# Bisulfite conversion
# ---------------------------------------------------------------------------


def test_bisulfite_conversion_preserves_only_methylated_cpg_c():
    # C at index 0 is followed by A (converted); C at index 3 is part of a CpG
    # (preserved in the methylated template, converted in the unmethylated one).
    sequence = "CATCGAT"
    assert bisulfite_convert(sequence, methylated=False) == "TATTGAT"
    assert bisulfite_convert(sequence, methylated=True) == "TATCGAT"


def test_bisulfite_conversion_is_idempotent_on_converted_templates():
    once = bisulfite_convert(ISLAND_TEMPLATE, methylated=True)
    assert bisulfite_convert(once, methylated=False) == bisulfite_convert(ISLAND_TEMPLATE, methylated=False)


def test_conversion_summary_reports_counts_and_template_digests():
    result = _design(CPG_FREE, auto_cpg_island=False)
    summary = result["conversion"]
    assert summary["unmethylated_c_to_t"] == CPG_FREE.count("C")
    # nothing to preserve in a CpG-free template
    assert summary["methylated_cpg_preserved"] == 0
    assert len(summary["methylated_template_sha256"]) == 64
    assert len(summary["unmethylated_template_sha256"]) == 64


# ---------------------------------------------------------------------------
# CpG island prediction
# ---------------------------------------------------------------------------


def test_predict_cpg_islands_finds_the_dense_region_and_merges_windows():
    islands = predict_cpg_islands(ISLAND_TEMPLATE)
    assert len(islands) == 1
    island = islands[0]
    # Windows overlapping the dense region merge into one island that covers it.
    assert island["start"] <= 200
    assert island["start"] + island["length"] >= 400
    assert island["cpg_count"] == 100
    assert island["gc_percent"] > 50.0


def test_predict_cpg_islands_returns_empty_for_cpg_free_sequence():
    assert predict_cpg_islands(CPG_FREE) == []


def test_region_stats_counts_cpgs_and_obs_exp():
    stats = _region_stats("CG" * 100, 0, 200)
    assert stats["gc_percent"] == pytest.approx(100.0)
    assert stats["cpg_count"] == 100  # one per even offset in a pure CG repeat


# ---------------------------------------------------------------------------
# Target planning over islands
# ---------------------------------------------------------------------------


def test_target_plans_cover_intermediate_islands_and_warn_without_any():
    islands = predict_cpg_islands(ISLAND_TEMPLATE)
    plans, warnings = _target_plans(ISLAND_TEMPLATE, islands, None, (80, 400), True, 5)
    assert len(plans) == 1
    # The merged island is longer than the product maximum, so it becomes the
    # included region with a midpoint anchor instead of the whole-island target.
    assert plans[0]["included"]["start"] <= 200
    assert plans[0]["included"]["length"] >= 400

    empty_plans, empty_warnings = _target_plans(CPG_FREE, [], None, (80, 400), True, 5)
    assert empty_plans and empty_plans[0]["target"] is None
    assert any("No CpG island" in message for message in empty_warnings)


def test_explicit_target_beats_island_detection():
    plans, warnings = _target_plans(ISLAND_TEMPLATE, predict_cpg_islands(ISLAND_TEMPLATE),
                                    {"start": 10, "length": 50}, (80, 400), True, 5)
    assert warnings == []
    assert plans[0]["target"] == {"start": 10, "length": 50}


# ---------------------------------------------------------------------------
# Primer context rules
# ---------------------------------------------------------------------------


def test_primer_context_annotates_cpg_sites_and_non_cpg_c():
    context = _primer_context("ATATAT" + "CG" + "ATATAT", 0, 16, "left")
    assert context["cpg_count"] == 1
    assert context["cpg_sites"] == [6]
    assert context["non_cpg_c_count"] == 0
    assert context["three_prime_cpg"] is False

    right = _primer_context("ATATAT" + "CG" + "ATATAT", 0, 16, "right")
    assert right["cpg_count"] == 1


def test_primer_context_flags_three_prime_cpg_only_near_the_end():
    near = _primer_context("ATATATAT" + "CG", 0, 10, "left", max_3prime_distance=3)
    far = _primer_context("CG" + "ATATATAT", 0, 10, "left", max_3prime_distance=3)
    assert near["three_prime_cpg"] is True
    assert far["three_prime_cpg"] is False


# ---------------------------------------------------------------------------
# BSP / MSP filters and M/U pair matching
# ---------------------------------------------------------------------------


def _context_pair(sequence: str, start: int, length: int):
    pair = {"left_start": start, "left_length": length,
            "right_start": 0, "right_length": 0, "left_tm": 60.0, "right_tm": 60.0}
    return _annotate_pair(sequence, pair, max_3prime_distance=3)


def test_bsp_requires_no_cpg_in_either_primer():
    clean = _context_pair(CPG_FREE, 0, 20)
    dirty = _context_pair("CG" * 20, 0, 20)
    assert _bsp_allowed(clean) is True
    assert _bsp_allowed(dirty) is False


def test_msp_requires_cpg_near_the_three_prime_end_of_both_primers():
    # Left primer: CG at the last two bases. Right primer: the oriented (3'-
    # facing) end corresponds to the segment start, so the original segment
    # must begin with CG.
    annotated = _annotate_pair("AT" * 9 + "CG", {
        "left_start": 0, "left_length": 20, "right_start": 0, "right_length": 0,
        "left_tm": 60.0, "right_tm": 60.0,
    }, max_3prime_distance=3)
    annotated["methylation_context"]["right"] = _primer_context("CG" + "AT" * 18, 0, 20, "right")
    assert _msp_allowed(annotated) is True

    missing = _annotate_pair("AT" * 10, {
        "left_start": 0, "left_length": 20, "right_start": 0, "right_length": 0,
        "left_tm": 60.0, "right_tm": 60.0,
    }, max_3prime_distance=3)
    missing["methylation_context"]["left"] = {**missing["methylation_context"]["left"],
                                              "cpg_sites": [0], "cpg_count": 1, "three_prime_cpg": False}
    missing["methylation_context"]["right"] = {**missing["methylation_context"]["right"],
                                               "cpg_sites": [0], "cpg_count": 1, "three_prime_cpg": True}
    assert _msp_allowed(missing) is False


def test_pair_match_reports_shared_sites_and_tm_difference():
    m_pair = {"left_tm": 60.0, "right_tm": 62.0,
              "methylation_context": {"left": {"cpg_sites": [10, 20]}, "right": {"cpg_sites": [30]}}}
    u_pair = {"left_tm": 60.0, "right_tm": 64.0,
              "methylation_context": {"left": {"cpg_sites": [10]}, "right": {"cpg_sites": [30]}}}
    match = _pair_match(m_pair, u_pair, tm_limit=5.0)
    assert match["matched_exactly"] is False
    assert match["left_shared_cpg_sites"] == [10]
    assert match["right_shared_cpg_sites"] == [30]
    assert match["shared_site_count"] == 2
    assert match["within_product_tm_limit"] is True
    assert match["product_tm_difference"] == 1.0


# ---------------------------------------------------------------------------
# End-to-end service behaviour
# ---------------------------------------------------------------------------


def test_bsp_returns_strict_cpg_free_pairs_and_ranks_by_conversion_c():
    result = _design(CPG_FREE, mode="bsp", auto_cpg_island=False)
    assert result["status"] == "ok"
    assert result["experimental"] is True
    assert result["source"].startswith("Li LC, Dahiya R. MethPrimer")
    assert result["warnings"] == []
    assert len(result["pairs"]) == 3
    for pair in result["pairs"]:
        assert _bsp_allowed(pair)
        assert pair["methylation_mode"] == "bsp"
        assert "CG" not in pair["left_seq"] and "CG" not in pair["right_seq"]
    scores = [pair["cpg_preference_score"] for pair in result["pairs"]]
    assert scores == sorted(scores, reverse=True)
    assert [pair["pair_id"] for pair in result["pairs"]] == [0, 1, 2]


def test_bsp_island_template_uses_the_flagged_relaxed_fallback():
    # Strict BSP pairs rank far behind CpG-containing candidates for this
    # template, so the documented fallback must be flagged, never silent.
    result = _design(ISLAND_TEMPLATE, mode="bsp")
    assert result["status"] == "ok"
    assert any("relaxed candidates" in message for message in result["warnings"])
    assert result["pairs"], "the flagged fallback must still show candidates"
    assert len(result["islands"]) == 1
    assert result["cpg_count"] == 100


def test_msp_contract_is_honest_when_no_strict_pair_matches():
    # Current implementation: M and U candidates are designed independently, so
    # a strict coordinate+Tm match is not guaranteed. The response must then say
    # so instead of inventing a pair set.
    result = _design(RANDOM_ISLAND_TEMPLATE, mode="msp",
                     target_region={"start": 380, "length": 60},
                     product_size_range=(80, 200), primer_tm_min=45, primer_tm_max=72)
    assert result["mode"] == "msp"
    if result["msp_pair_sets"]:
        for item in result["msp_pair_sets"]:
            assert item["matched_exactly"] is True
            assert item["within_product_tm_limit"] is True
            assert item["shared_site_count"] >= 2
            assert item["m_pair"]["methylation_mode"] == "msp_methylated"
            assert item["u_pair"]["methylation_mode"] == "msp_unmethylated"
    else:
        assert result["status"] == "no_primers"
        assert any("No strict MSP M/U pair" in message for message in result["warnings"])
        assert result["message"] == "No methylation primer candidates satisfied the experimental constraints."


def test_invalid_characters_are_reported_as_warnings():
    result = _design(CPG_FREE + "XYZ", auto_cpg_island=False)
    assert any("Invalid input characters" in message for message in result["warnings"])


def test_sequence_without_valid_bases_is_rejected():
    from primer3.web.errors import InvalidSequenceError

    with pytest.raises(InvalidSequenceError):
        _design("!!!", auto_cpg_island=False)


# ---------------------------------------------------------------------------
# API contract
# ---------------------------------------------------------------------------


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    from primer3.web.app import create_app

    with TestClient(create_app()) as c:
        yield c


def test_api_rejects_empty_sequence(client):
    response = client.post("/api/v1/methylation/design", json={"sequence": ""})
    assert response.status_code in (400, 422)


def test_api_rejects_unknown_mode(client):
    response = client.post("/api/v1/methylation/design",
                           json={"sequence": CPG_FREE, "mode": "nope"})
    assert response.status_code == 422


def test_api_returns_experimental_strict_bsp_result(client):
    response = client.post("/api/v1/methylation/design",
                           json={"sequence": CPG_FREE, "mode": "bsp",
                                 "num_return": 3, "auto_cpg_island": False})
    assert response.status_code == 200
    body = response.json()
    assert body["experimental"] is True
    assert body["status"] == "ok"
    assert len(body["pairs"]) == 3
    for pair in body["pairs"]:
        assert pair["methylation_context"]["left"]["cpg_count"] == 0
        assert pair["methylation_context"]["right"]["cpg_count"] == 0
    assert body["source"].startswith("Li LC, Dahiya R. MethPrimer")


def test_api_msp_response_shape_is_stable(client):
    response = client.post("/api/v1/methylation/design",
                           json={"sequence": RANDOM_ISLAND_TEMPLATE, "mode": "msp", "num_return": 2,
                                 "target_region": {"start": 380, "length": 60},
                                 "product_size_range": [80, 200],
                                 "primer_tm_min": 45, "primer_tm_max": 72})
    assert response.status_code == 200
    body = response.json()
    assert body["experimental"] is True
    assert body["mode"] == "msp"
    assert isinstance(body["msp_pair_sets"], list)
    assert isinstance(body["warnings"], list)
    assert len(body["conversion"]["methylated_template_sha256"]) == 64
