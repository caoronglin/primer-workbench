"""P1 regression: the right primer's methylation window must be its binding site.

Primer3 reports a right primer as ``[right_start, right_length]`` where
``right_start`` is the 0-based coordinate of the primer's **3' end** (the anchor
base).  The binding window on the plus strand is therefore::

    [right_start - right_length + 1, right_start + 1)

The left primer is different: ``left_start`` already is its 5' start, so its
window stays ``[left_start, left_start + left_length)``.

The methylation workflow used to feed ``right_start`` into the generic
``_primer_context`` slicer as if it were a 5' start, shifting the right window
``right_length - 1`` bases downstream.  Every right-primer field
(``cpg_sites`` / ``cpg_count`` / ``three_prime_cpg`` / ``non_cpg_c_count``) was
read off non-binding sequence, which flips both ``_bsp_allowed`` (admits
CpG-containing primers) and ``_msp_allowed`` (rejects primers with a 3' CpG).
The tests below pin the window against the real Primer3 engine and against
synthetic templates whose correct and shifted windows disagree about CpG
content in both directions.

``tests/test_methylation_design.py`` gives independent, synthetic pair dicts
with ``right_start``/``right_length`` zero, which exercises the same window code
without the engine.
"""
from __future__ import annotations

import random

from primer3.web.primer3_adapter import get_runner
from primer3.web.services.methylation_service import (
    _annotate_pair,
    _bsp_allowed,
    _msp_allowed,
    _primer_context,
    reverse_complement,
)

# ---------------------------------------------------------------------------
# Deterministic templates
# ---------------------------------------------------------------------------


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


# Enough CpG material that Primer3's best pair puts CpGs inside the right
# primer: the true window then reports 3 CpGs while the shifted window reports
# only 2, so the window choice is observable through the engine result itself.
ENGINE_TEMPLATE = _cpg_free(200, 7) + _cpg_rich(400, 11) + _cpg_free(200, 8)

# Synthetic templates.  The right primer is fixed at right_start=20,
# right_length=8, so the true window is [13, 21) and the old (buggy) window is
# [20, 28).  Each template also carries an MSP-usable left window
# ("ATATATCG", CpG at its 3' end) at offset 32 and a CpG-free left window
# ("ATATATAT") at offset 0.
#
# TEMPLATE_TRUE_HAS_CPG: the true window contains a CpG, the shifted window
# does not.
# TEMPLATE_WRONG_HAS_CPG: the true window has no CpG, the shifted window does.
TEMPLATE_TRUE_HAS_CPG = "ATATATAT" + "ATATA" + "CG" + "AT" * 8 + "A" + "ATATATCG"
TEMPLATE_WRONG_HAS_CPG = "ATATATAT" + "ATATA" + "ATATATA" + "CG" + "ATATATATAT" + "ATATATCG"

assert len(TEMPLATE_TRUE_HAS_CPG) == 40
assert len(TEMPLATE_WRONG_HAS_CPG) == 40

RIGHT_START = 20
RIGHT_LENGTH = 8
CPG_FREE_LEFT_START = 0
MSP_LEFT_START = 32
LEFT_LENGTH = 8
MAX_3PRIME_DISTANCE = 3


def _engine_global_args() -> dict:
    """Same engine arguments as ``methylation_service._design_candidates``."""
    return {
        "PRIMER_TASK": "pick_pcr_primers",
        "PRIMER_NUM_RETURN": 10,
        "PRIMER_MIN_SIZE": 18,
        "PRIMER_OPT_SIZE": 20,
        "PRIMER_MAX_SIZE": 27,
        "PRIMER_MIN_TM": 56.0,
        "PRIMER_OPT_TM": 60.0,
        "PRIMER_MAX_TM": 64.0,
        "PRIMER_MIN_GC": 30.0,
        "PRIMER_MAX_GC": 70.0,
        "PRIMER_PRODUCT_SIZE_RANGE": [[80, 400]],
        "PRIMER_PICK_LEFT_PRIMER": 1,
        "PRIMER_PICK_RIGHT_PRIMER": 1,
        "PRIMER_PICK_INTERNAL_OLIGO": 0,
    }


def _design_with_engine(template: str) -> dict:
    raw = get_runner().design_primers(
        {"SEQUENCE_ID": "p1_window", "SEQUENCE_TEMPLATE": template},
        _engine_global_args(),
    )
    assert int(raw.get("PRIMER_PAIR_NUM_RETURNED") or 0) >= 1
    return raw


def _pair(
    left_start: int,
    left_length: int = LEFT_LENGTH,
    right_start: int = RIGHT_START,
    right_length: int = RIGHT_LENGTH,
) -> dict:
    return {
        "left_start": left_start,
        "left_length": left_length,
        "right_start": right_start,
        "right_length": right_length,
        "left_tm": 60.0,
        "right_tm": 60.0,
    }


def _true_right_context(sequence: str) -> dict:
    return _primer_context(
        sequence, RIGHT_START - RIGHT_LENGTH + 1, RIGHT_LENGTH, "right", MAX_3PRIME_DISTANCE
    )


def _shifted_right_context(sequence: str) -> dict:
    """The pre-fix window: right_start treated as a 5' start."""
    return _primer_context(sequence, RIGHT_START, RIGHT_LENGTH, "right", MAX_3PRIME_DISTANCE)


def _with_right_context(annotated: dict, context: dict) -> dict:
    return {
        **annotated,
        "methylation_context": {**annotated["methylation_context"], "right": context},
    }


# ---------------------------------------------------------------------------
# Real engine: the right primer's sequence defines its binding window
# ---------------------------------------------------------------------------


def test_real_engine_right_window_matches_primer_sequence():
    raw = _design_with_engine(ENGINE_TEMPLATE)
    right_start, right_length = raw["PRIMER_RIGHT_0"]
    right_seq = raw["PRIMER_RIGHT_0_SEQUENCE"]

    correct_window = reverse_complement(
        ENGINE_TEMPLATE[right_start - right_length + 1 : right_start + 1]
    )
    shifted_window = reverse_complement(
        ENGINE_TEMPLATE[right_start : right_start + right_length]
    )

    assert right_seq == correct_window
    assert right_seq != shifted_window
    # The fixture is only a regression test if the two windows actually differ.
    assert correct_window != shifted_window


def test_annotated_right_context_uses_the_real_binding_window():
    raw = _design_with_engine(ENGINE_TEMPLATE)
    right_start, right_length = raw["PRIMER_RIGHT_0"]
    right_seq = raw["PRIMER_RIGHT_0_SEQUENCE"]

    annotated = _annotate_pair(
        ENGINE_TEMPLATE, _pair(0, right_length=right_length, right_start=right_start), MAX_3PRIME_DISTANCE
    )
    context = annotated["methylation_context"]["right"]

    # The primer's own sequence is the independent oracle: the correct binding
    # window is rc(right_seq), so its CpG content must equal the primer's.
    assert context["cpg_count"] == right_seq.count("CG")
    assert context["three_prime_cpg"] is any(
        right_seq[index : index + 2] == "CG"
        for index in range(max(0, len(right_seq) - 1))
        if (len(right_seq) - 1 - index) < MAX_3PRIME_DISTANCE
    )
    assert context == _primer_context(
        ENGINE_TEMPLATE, right_start - right_length + 1, right_length, "right", MAX_3PRIME_DISTANCE
    )
    # Regression guard: the shifted window is a different window for this pair,
    # so a context read off it cannot satisfy the oracle above.
    assert context["cpg_count"] != _primer_context(
        ENGINE_TEMPLATE, right_start, right_length, "right", MAX_3PRIME_DISTANCE
    )["cpg_count"]


# ---------------------------------------------------------------------------
# Synthetic windows: both directions of the BSP/MSP flip
# ---------------------------------------------------------------------------


def test_true_window_cpg_is_counted_and_shifted_window_is_not():
    sequence = TEMPLATE_TRUE_HAS_CPG
    true_context = _true_right_context(sequence)
    shifted_context = _shifted_right_context(sequence)
    # Fixture sanity: the two windows disagree, true has the CpG.
    assert true_context["cpg_count"] == 1
    assert shifted_context["cpg_count"] == 0
    assert true_context["three_prime_cpg"] is True
    assert shifted_context["three_prime_cpg"] is False

    annotated = _annotate_pair(sequence, _pair(CPG_FREE_LEFT_START), MAX_3PRIME_DISTANCE)
    assert annotated["methylation_context"]["right"] == true_context

    # BSP: the CpG-bearing right primer must be rejected.  Before the fix the
    # shifted window reported no CpG and admitted it.
    assert _bsp_allowed(annotated) is False
    assert _bsp_allowed(_with_right_context(annotated, shifted_context)) is True

    # MSP: with an MSP-usable left primer the pair is allowed; the shifted
    # window made it look CpG-free and rejected it.
    msp_pair = _annotate_pair(sequence, _pair(MSP_LEFT_START), MAX_3PRIME_DISTANCE)
    assert msp_pair["methylation_context"]["right"] == true_context
    assert _msp_allowed(msp_pair) is True
    assert _msp_allowed(_with_right_context(msp_pair, shifted_context)) is False


def test_shifted_window_cpg_is_not_counted():
    sequence = TEMPLATE_WRONG_HAS_CPG
    true_context = _true_right_context(sequence)
    shifted_context = _shifted_right_context(sequence)
    # Fixture sanity: the two windows disagree, shifted has the CpG.
    assert true_context["cpg_count"] == 0
    assert shifted_context["cpg_count"] == 1
    assert true_context["three_prime_cpg"] is False
    assert shifted_context["three_prime_cpg"] is True

    annotated = _annotate_pair(sequence, _pair(CPG_FREE_LEFT_START), MAX_3PRIME_DISTANCE)
    assert annotated["methylation_context"]["right"] == true_context

    # BSP: the CpG-free right primer must be admitted.  Before the fix the
    # shifted window reported a CpG and rejected it.
    assert _bsp_allowed(annotated) is True
    assert _bsp_allowed(_with_right_context(annotated, shifted_context)) is False

    # MSP: the right primer lacks a 3' CpG, so the pair must be rejected even
    # though the left primer is MSP-usable.  Before the fix the shifted window
    # reported one and admitted it.
    msp_pair = _annotate_pair(sequence, _pair(MSP_LEFT_START), MAX_3PRIME_DISTANCE)
    assert msp_pair["methylation_context"]["right"] == true_context
    assert _msp_allowed(msp_pair) is False
    assert _msp_allowed(_with_right_context(msp_pair, shifted_context)) is True


def test_left_primer_window_still_uses_the_five_prime_start():
    """Protective: the left primer's 5' start must not be shifted."""
    raw = _design_with_engine(ENGINE_TEMPLATE)
    left_start, left_length = raw["PRIMER_LEFT_0"]
    left_seq = raw["PRIMER_LEFT_0_SEQUENCE"]

    assert left_seq == ENGINE_TEMPLATE[left_start : left_start + left_length]

    annotated = _annotate_pair(
        ENGINE_TEMPLATE, _pair(left_start, left_length), MAX_3PRIME_DISTANCE
    )
    assert annotated["methylation_context"]["left"] == _primer_context(
        ENGINE_TEMPLATE, left_start, left_length, "left", MAX_3PRIME_DISTANCE
    )
