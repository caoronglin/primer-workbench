"""P1 regression tests for the primer design service.

Covers three independently confirmed defects:

* P1-A  ``boundary_protection`` must treat an explicit ``False`` (and
  ``{"enabled": false}``) as disabled, so the UI toggle actually works and a
  target flush against the template edge no longer aborts the design.
* P1-B  primer/genomic coordinates must live in the *original* (display)
  template coordinate system, i.e. the same sequence reported as
  ``template_sequence`` and measured by ``metrics.sequence_length`` — even when
  ``strict_bases_only`` removes degenerate characters before Primer3 runs.
* P1-C  absent primer components (no right primer, no F/R for a probe-only run)
  must report ``None`` coordinates instead of the fabricated ``(0, 0)`` that
  produced inverted genomic intervals.

These are service/pure-function tests; no HTTP server is started.
"""
from __future__ import annotations

import pytest

from primer3.web.errors import ValidationError
from primer3.web.services.design_service import (
    DesignService,
    _apply_boundary_protection,
    _attach_reference_interval,
    clean_sequence_strict,
)

# 300 bp of real-ish GAPDH sequence; Primer3 reliably designs from it.
TEMPLATE = (
    "ATGGTGAAGGTCGGTGTGAACGGATTTGGCCGTATTGGGCGCCTGGTCACCAGGGCTGCC"
    "TTCGCGGTCGGAGTCGACGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGA"
    "AGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAA"
    "AGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGA"
    "AGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAAAGGAAGAA"
)


def _design(**overrides):
    payload = {
        "sequence": TEMPLATE,
        "preset_id": "generic",
        "num_return": 2,
        "primer_opt_size": 20,
        "primer_min_size": 18,
        "primer_max_size": 22,
        "product_size_ranges": [[100, 250]],
        "coordinate_seqid": "chr1",
        "coordinate_offset": 1000,
    }
    payload.update(overrides)
    data = DesignService().design(payload)
    assert data["status"] == "ok", data.get("message")
    assert data["pairs"]
    return data


# ---------------------------------------------------------------------------
# P1-A: boundary protection toggle
# ---------------------------------------------------------------------------


def _targeted_args():
    return {"SEQUENCE_TARGET": [[100, 20]]}


def test_p1a_explicit_false_disables():
    summary = _apply_boundary_protection(_targeted_args(), False, 1000)
    assert summary["enabled"] is False
    assert summary["pair_ok_regions"] == []


def test_p1a_dict_enabled_false_disables():
    summary = _apply_boundary_protection(_targeted_args(), {"enabled": False}, 1000)
    assert summary["enabled"] is False
    assert summary["pair_ok_regions"] == []


def test_p1a_dict_enabled_true_enables():
    seq_args = _targeted_args()
    summary = _apply_boundary_protection(seq_args, {"enabled": True}, 1000)
    assert summary["enabled"] is True
    assert seq_args["SEQUENCE_PRIMER_PAIR_OK_REGION_LIST"]


def test_p1a_true_enables():
    summary = _apply_boundary_protection(_targeted_args(), True, 1000)
    assert summary["enabled"] is True


def test_p1a_none_means_not_provided_and_stays_enabled():
    """Documented compatibility semantic: ``None`` == client omitted the field."""
    summary = _apply_boundary_protection(_targeted_args(), None, 1000)
    assert summary["enabled"] is True


def test_p1a_disabled_edge_target_does_not_raise():
    """A target flush against the left edge aborts an enabled run; disabling must not."""
    edge_args = {"SEQUENCE_TARGET": [[0, 5]]}
    disabled = _apply_boundary_protection(edge_args, False, 1000)
    assert disabled["enabled"] is False
    with pytest.raises(ValidationError):
        _apply_boundary_protection({"SEQUENCE_TARGET": [[0, 5]]}, {"enabled": True}, 1000)


# ---------------------------------------------------------------------------
# P1-B: display-coordinate contract
# ---------------------------------------------------------------------------


def test_p1b_degenerate_base_keeps_display_coordinates():
    """Insert a stripped degenerate base; coordinates must index the original template."""
    display = TEMPLATE[:2] + "R" + TEMPLATE[2:]
    strict, _removed = clean_sequence_strict(display)
    assert len(strict) == len(display) - 1  # R really is removed from Primer3's template

    data = _design(sequence=display)

    assert data["metrics"]["sequence_length"] == len(display)
    assert len(data["template_sequence"]) == len(display) == data["metrics"]["sequence_length"]

    for pair in data["pairs"]:
        # left_start indexes template_sequence (the original/display system)...
        assert (
            data["template_sequence"][pair["left_start"]: pair["left_start"] + pair["left_length"]]
            == pair["left_seq"]
        )
        # ...and the strict index (off by one after position 2) would not match.
        assert strict[pair["left_start"]: pair["left_start"] + pair["left_length"]] != pair["left_seq"]
        # genomic 1-based inclusive derives from the same display coordinate.
        assert pair["left_genomic_start"] == 1000 + pair["left_start"] + 1
        assert pair["left_genomic_end"] == 1000 + pair["left_end"]
        assert pair["right_genomic_start"] == 1000 + pair["right_binding_start"] + 1
        assert pair["right_genomic_end"] == 1000 + pair["right_end"]


def test_p1b_attach_reference_interval_index_map():
    """Pure-function check of the strict->display index mapping."""
    display = "ACGTRACGTACGT"
    index_map = [i for i, ch in enumerate(display) if ch in "ACGTN"]
    pair = {"left_start": 0, "left_length": 4, "right_start": 11, "right_length": 4}
    result = _attach_reference_interval(
        pair, display, seqid="chr1", offset=100, index_map=index_map
    )
    assert result["left_start"] == 0
    assert result["left_end"] == 4
    assert result["left_genomic_start"] == 101
    assert result["left_genomic_end"] == 104
    assert result["product_sequence"] == display  # whole 13-char display template
    assert result["template_start"] == 0
    assert result["template_end"] == len(display)


# ---------------------------------------------------------------------------
# P1-C: absent components report null, never fabricated/inverted intervals
# ---------------------------------------------------------------------------


def test_p1c_left_only_nulls_right_coordinates():
    data = _design(task_mode="pick_left_only", primer_type="left")
    pair = data["pairs"][0]
    assert pair["left_seq"]
    assert not pair["right_seq"]

    assert pair["right_start"] is None
    assert pair["right_length"] is None
    assert pair["right_genomic_start"] is None
    assert pair["right_genomic_end"] is None

    assert pair["left_genomic_start"] <= pair["left_genomic_end"]


def test_p1c_probe_only_exposes_internal_genomic_interval():
    data = _design(task_mode="pick_hyb_probe_only", primer_type="probe")
    pair = data["pairs"][0]
    assert pair["internal_seq"]
    assert not pair["left_seq"]
    assert not pair["right_seq"]

    assert pair["internal_genomic_start"] is not None
    assert pair["internal_genomic_end"] is not None
    assert pair["internal_genomic_start"] <= pair["internal_genomic_end"]

    assert pair["left_genomic_start"] is None
    assert pair["right_genomic_start"] is None
    # No inverted intervals anywhere in the payload.
    for key in ("left", "right", "internal"):
        start = pair.get(f"{key}_genomic_start")
        end = pair.get(f"{key}_genomic_end")
        if start is not None and end is not None:
            assert start <= end, key
