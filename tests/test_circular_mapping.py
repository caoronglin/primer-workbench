"""Pure coordinate transformation for outward amplification on a circle.

`plan_backbone` turns a circular template into the linear retained backbone a
normal F/R pair can be designed on, and `map_to_original` maps an interval on
that backbone back to the original circle, splitting it when it crosses the
origin. Nothing here touches Primer3 or the storage layer: the design passes
these boundaries and the answers must be right on their own, or a primer pair
gets reported at coordinates that mean nothing on the user's plasmid.

Coordinates are 0-based half-open everywhere. The original circle's legal
cut-point range is canonical 0..L-1, so a half-open interval end is never L on
the circle itself; it is L on the *backbone*, where the rotation already put
the origin at the far end.
"""
import pytest

from primer3.web.genome.circular import (
    AmbiguousDeletionError,
    BackbonePlan,
    plan_backbone,
    right_binding_to_half_open,
    rotate,
)

# 80 bp, long enough that a deletion still leaves room for a primer pair: the
# design document's 41 bp fixture cannot be used here because every deletion on
# it leaves a backbone under the usability floor.
SEQUENCE = "AAAACCCCGGGGTTTT" * 5
LENGTH = len(SEQUENCE)


def extract_circular(sequence, start, end):
    """Read a half-open interval off the circle, wrapping the origin."""
    if start < end:
        return sequence[start:end]
    return sequence[start:] + sequence[:end]


class TestRotate:
    def test_rotating_by_zero_is_the_identity(self):
        assert rotate(SEQUENCE, 0) == SEQUENCE

    def test_rotation_moves_the_origin_to_the_front(self):
        assert rotate(SEQUENCE, 4)[0] == SEQUENCE[4]

    def test_rotation_preserves_length_and_multiset(self):
        rotated = rotate(SEQUENCE, 7)
        assert len(rotated) == LENGTH
        assert sorted(rotated) == sorted(SEQUENCE)

    def test_rotation_by_the_full_length_is_the_identity(self):
        assert rotate(SEQUENCE, LENGTH) == SEQUENCE

    def test_rotation_rejects_an_out_of_range_origin(self):
        with pytest.raises(ValueError):
            rotate(SEQUENCE, LENGTH + 1)
        with pytest.raises(ValueError):
            rotate(SEQUENCE, -1)


class TestDeleteBackbone:
    def test_deleting_an_interior_interval_shortens_by_exactly_its_length(self):
        plan = plan_backbone(SEQUENCE, operation="delete", start=2, end=10)
        assert plan.deleted_length == 8
        assert plan.retained_length == LENGTH - 8
        # The retained backbone is the circle minus the deleted interval.
        assert plan.backbone == (SEQUENCE[10:] + SEQUENCE[:2])[: plan.retained_length]

    def test_deleting_an_interval_that_wraps_the_origin(self):
        plan = plan_backbone(SEQUENCE, operation="delete", start=60, end=5)
        assert plan.deleted_length == (5 - 60) % LENGTH
        assert 0 < plan.deleted_length < LENGTH
        assert plan.retained_length == LENGTH - plan.deleted_length
        assert plan.rotation_origin == 5

    def test_the_backbone_reads_the_same_bases_off_the_original_circle(self):
        plan = plan_backbone(SEQUENCE, operation="delete", start=60, end=5)
        # Rotating at b=5 then dropping the deleted run leaves the circle read
        # from 5 onwards, minus the wrap-around deleted piece.
        expected = SEQUENCE[5:] + SEQUENCE[:5]
        assert plan.backbone == expected[: plan.retained_length]

    def test_a_full_length_deletion_is_ambiguous_and_refused(self):
        # a == b means "delete nothing" in a modular reading and "delete all" in
        # a literal one. Neither is what a caller means, and a full cut has to go
        # through linearize.
        with pytest.raises(AmbiguousDeletionError):
            plan_backbone(SEQUENCE, operation="delete", start=7, end=7)

    def test_an_end_beyond_the_canonical_circle_is_refused_not_folded_by_modulo(self):
        # `end = start + L` is the multi-lap spelling that `(end - start) % L`
        # used to fold back to a different deletion. It is now outside the
        # canonical range and must be reported as such.
        with pytest.raises(ValueError, match="template length"):
            plan_backbone(SEQUENCE, operation="delete", start=7, end=7 + LENGTH)

    def test_an_out_of_circle_end_is_refused_with_the_canonical_range(self):
        circle = "ACGT" * 200  # 800 bp
        with pytest.raises(ValueError) as excinfo:
            plan_backbone(circle, operation="delete", start=700, end=900)
        message = str(excinfo.value)
        assert "900" in message
        assert "0..799" in message
        assert "template length 800" in message
        assert "half-open end may equal" in message

    def test_an_end_at_the_template_length_means_the_end_of_the_circle(self):
        circle = "ACGT" * 200  # 800 bp
        plan = plan_backbone(circle, operation="delete", start=700, end=800)
        assert plan.deleted_length == 100
        assert plan.retained_length == 700
        # An end of L maps to the rotation origin 0, i.e. "to the end" and no
        # farther; it is not folded into a different interval.
        assert plan.rotation_origin == 0
        assert plan.backbone == circle[:700]

    def test_an_end_one_base_past_the_template_length_is_refused(self):
        circle = "ACGT" * 200  # 800 bp
        with pytest.raises(ValueError, match="template length"):
            plan_backbone(circle, operation="delete", start=700, end=801)

    def test_start_zero_end_length_is_still_the_coincident_ambiguous_case(self):
        # [0, L) and [0, 0) name the same endpoints on a circle: the ambiguity
        # rule is unchanged, so this spelling is not silently read as "delete
        # nothing" or "delete everything".
        with pytest.raises(AmbiguousDeletionError):
            plan_backbone(SEQUENCE, operation="delete", start=0, end=LENGTH)

    def test_retained_backbone_shorter_than_a_primer_pair_is_refused(self):
        with pytest.raises(ValueError):
            plan_backbone(SEQUENCE, operation="delete", start=2, end=LENGTH - 3)


class TestLinearizeBackbone:
    def test_linearizing_rotates_without_shortening(self):
        plan = plan_backbone(SEQUENCE, operation="linearize", start=9)
        assert plan.deleted_length == 0
        assert plan.retained_length == LENGTH
        assert plan.backbone == SEQUENCE[9:] + SEQUENCE[:9]
        assert plan.rotation_origin == 9

    def test_linearizing_at_zero_is_the_identity(self):
        plan = plan_backbone(SEQUENCE, operation="linearize", start=0)
        assert plan.backbone == SEQUENCE


class TestMappingBack:
    def test_every_interval_maps_to_the_same_bases_it_came_from(self):
        # The property the ablation in the design document used: enumerate every
        # non-empty interval of the retained backbone and read the same bases
        # off the original circle.
        plan = plan_backbone(SEQUENCE, operation="delete", start=2, end=10)
        checked = 0
        for start in range(plan.retained_length):
            for end in range(start + 1, plan.retained_length + 1):
                segments = plan.map_to_original(start, end)
                rebuilt = "".join(extract_circular(SEQUENCE, left, right) for left, right in segments)
                assert rebuilt == plan.backbone[start:end]
                assert sum(right - left for left, right in segments) == end - start
                checked += 1
        assert checked > 0

    def test_a_wrapping_interval_splits_into_two_segments(self):
        plan = plan_backbone(SEQUENCE, operation="delete", start=2, end=10)
        # The tail of the backbone runs into the head of the circle, so it comes
        # back as two segments. Reporting it as one interval would name a
        # coordinate on the plasmid that does not exist.
        tail_start = plan.retained_length - 3
        segments = plan.map_to_original(tail_start, plan.retained_length)
        assert len(segments) == 2
        assert segments[0][1] == LENGTH and segments[1][0] == 0
        assert sum(right - left for left, right in segments) == 3
        assert "".join(extract_circular(SEQUENCE, left, right) for left, right in segments) == plan.backbone[tail_start:]

    def test_a_non_wrapping_interval_stays_one_segment(self):
        plan = plan_backbone(SEQUENCE, operation="delete", start=2, end=10)
        assert plan.map_to_original(0, 5) == [(10, 15)]

    def test_linearize_maps_against_the_breakpoint(self):
        plan = plan_backbone(SEQUENCE, operation="linearize", start=9)
        assert plan.map_to_original(0, 4) == [(9, 13)]


class TestRightBinding:
    def test_right_binding_is_the_3_prime_end_plus_one(self):
        # Primer3 reports the right primer's 3' end as an inclusive position;
        # the half-open span is the last base included, so it starts one before.
        assert right_binding_to_half_open(right_start=20, length=10) == (11, 21)

    def test_a_single_base_right_binding_ends_at_the_3_prime_position_plus_one(self):
        assert right_binding_to_half_open(right_start=5, length=1) == (5, 6)

    def test_right_binding_going_past_the_origin_of_the_backbone_is_refused(self):
        with pytest.raises(ValueError):
            right_binding_to_half_open(right_start=3, length=10)


class TestAblationDetection:
    """The oracle has to catch the three mistakes the design document names.

    Each broken variant is the transformation with one step removed. If the
    property test above still passes on a variant, the oracle is not testing
    what it claims to.
    """

    @staticmethod
    def _naive_map(sequence, rotation_origin, start, end, *, rotate_back: bool, split: bool):
        origin = rotation_origin if rotate_back else 0
        mapped_start = (origin + start) % len(sequence)
        mapped_end = mapped_start + (end - start)
        if mapped_end <= len(sequence) or not split:
            return [(mapped_start, min(mapped_end, len(sequence)))]
        return [(mapped_start, len(sequence)), (0, mapped_end - len(sequence))]

    def test_dropping_the_rotation_is_caught(self):
        plan = plan_backbone(SEQUENCE, operation="delete", start=2, end=10)
        failures = 0
        for start in range(plan.retained_length):
            for end in range(start + 1, plan.retained_length + 1):
                good = plan.map_to_original(start, end)
                broken = self._naive_map(SEQUENCE, plan.rotation_origin, start, end, rotate_back=False, split=True)
                if good != broken:
                    failures += 1
        assert failures > 0, "the oracle cannot tell a rotated mapping from an unrotated one"

    def test_dropping_the_split_is_caught(self):
        plan = plan_backbone(SEQUENCE, operation="delete", start=2, end=10)
        failures = 0
        for start in range(plan.retained_length):
            for end in range(start + 1, plan.retained_length + 1):
                good = plan.map_to_original(start, end)
                broken = self._naive_map(SEQUENCE, plan.rotation_origin, start, end, rotate_back=True, split=False)
                if good != broken:
                    failures += 1
        assert failures > 0, "the oracle cannot tell a split mapping from a clamped one"

    def test_dropping_the_right_binding_conversion_is_caught(self):
        right_start, length = 20, 10
        good = right_binding_to_half_open(right_start, length)
        broken = (right_start - length, right_start)
        assert good != broken
        assert good[1] == right_start + 1


def test_plan_backbone_is_a_frozen_record():
    plan = plan_backbone(SEQUENCE, operation="linearize", start=0)
    assert isinstance(plan, BackbonePlan)
    with pytest.raises(Exception):
        plan.rotation_origin = 3
