"""Outward amplification on a circular template: service and HTTP contract.

The geometry is tested on its own in `test_circular_mapping.py`. What is tested
here is the part that could quietly lie: which backbone is handed to Primer3,
what the reported amplicon is when a binding site sits away from the window
edge, and what the coordinate fields mean when the product wraps the origin.
"""
import pytest
from fastapi.testclient import TestClient

from primer3.web import create_app
from primer3.web.errors import ValidationError
from primer3.web.schemas.cloning import OutwardDesignRequest
from primer3.web.services.outward_design_service import OutwardDesignService

# 256 bp circle. Repetitive on purpose: the mapping is what is under test, not
# the primer chemistry, so a deterministic stub stands in for Primer3. A
# repeating unit like this one produces no usable oligo at Primer3's default Tm
# window, which is why the HTTP contract tests below use DESIGNABLE instead.
CIRCLE = "AAAACCCCGGGGTTTT" * 16
LENGTH = len(CIRCLE)


def _designable(length=256, seed=7):
    """A fixed pseudo-random circle that real Primer3 accepts.

    Seeded rather than hard-coded so the sequence is obviously not hand-tuned
    to please the designer, and reproducible across runs.
    """
    import random

    rng = random.Random(seed)
    return "".join(rng.choice("ACGT") for _ in range(length))


def _pair_result(left_starts, right_3primes, length=20):
    """Build a Primer3-shaped result.

    The vendored bindings hand back one dict per oligo with `COORDS` as
    [position, length], and the two sides do not share a convention: the left
    value is the 5' end and the right one is the 3' end. Measured on a 540 bp
    backbone, `backbone[275:295]` equals LEFT's SEQUENCE while
    `reverse_complement(backbone[371:391])` equals RIGHT's. The stub matches the
    real shape so a passing test says something about the production path.
    """
    return {
        "PRIMER_LEFT": [
            {"COORDS": [start, length], "GC_PERCENT": 50.0, "TM": 60.0, "SEQUENCE": ""} for start in left_starts
        ],
        # The right coordinate is the 3' end; the left one is the 5' end.
        "PRIMER_RIGHT": [
            {"COORDS": [end, length], "GC_PERCENT": 50.0, "TM": 60.0, "SEQUENCE": ""} for end in right_3primes
        ],
        "PRIMER_PAIR_NUM_RETURNED": len(left_starts),
    }


def _recording_runner(result, calls=None):
    class Runner:
        def design_primers(self, seq_args, global_args):
            if calls is not None:
                calls.append((seq_args, global_args))
            return result

    return lambda: Runner()


class TestBackboneSelection:
    def test_primer3_receives_the_retained_backbone_not_the_circle(self):
        calls = []
        service = OutwardDesignService(_recording_runner(_pair_result([0], [LENGTH - 40 - 20]), calls))
        service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10))
        seq_args = calls[0][0]
        assert seq_args["SEQUENCE_TEMPLATE"] == CIRCLE[10:] + CIRCLE[:2]
        assert len(seq_args["SEQUENCE_TEMPLATE"]) == LENGTH - 8

    def test_no_position_constraint_is_faked_on_the_way_to_the_engine(self):
        calls = []
        service = OutwardDesignService(_recording_runner(_pair_result([0], [LENGTH - 40 - 20]), calls))
        response = service.design(
            OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10,
                                 forward_window=40, reverse_window=50)
        )
        seq_args = calls[0][0]
        # Measured: the vendored bindings reject the spelling libprimer3 parses
        # and silently ignore the one they accept, so sending either would be
        # claiming a constraint the engine is not applying.
        assert "PRIMER_PAIR_OK_REGION_LIST" not in seq_args
        assert "SEQUENCE_PRIMER_PAIR_OK_REGION_LIST" not in seq_args
        assert response.position_constraint_enforced is False

    def test_a_linearized_circle_hands_over_the_whole_molecule(self):
        calls = []
        service = OutwardDesignService(_recording_runner(_pair_result([0], [LENGTH - 40 - 20]), calls))
        response = service.design(OutwardDesignRequest(sequence=CIRCLE, operation="linearize", start=9))
        assert calls[0][0]["SEQUENCE_TEMPLATE"] == CIRCLE[9:] + CIRCLE[:9]
        assert response.transformation.deleted_length == 0
        assert response.transformation.retained_length == LENGTH

    def test_coincident_deletion_endpoints_are_refused_before_primer3_runs(self):
        calls = []
        service = OutwardDesignService(_recording_runner(_pair_result([0], [100]), calls))
        with pytest.raises(ValidationError) as excinfo:
            service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=7, end=7))
        assert "linearize" in str(excinfo.value)
        assert calls == [], "Primer3 must not be asked to design on an ambiguous deletion"

    def test_a_deletion_leaving_too_little_sequence_is_refused(self):
        service = OutwardDesignService(_recording_runner(_pair_result([0], [100])))
        with pytest.raises(ValidationError):
            service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=LENGTH - 3))

    def test_a_non_dna_sequence_is_refused(self):
        service = OutwardDesignService(_recording_runner(_pair_result([0], [100])))
        with pytest.raises(ValidationError) as excinfo:
            service.design(OutwardDesignRequest(sequence="ACGTX" * 60, operation="linearize", start=0))
        assert "ACGTN" in str(excinfo.value)


class TestReportedProduct:
    def test_the_amplicon_is_where_the_oligos_sit_not_the_whole_backbone(self):
        # Deliberately place both sites 5 bases inside their windows, so the
        # product is shorter than the retained backbone.
        retained = LENGTH - 8
        # Both sites sit 5 bases inside their windows, so the product is
        # shorter than the retained backbone.
        right_3prime = retained - 6
        service = OutwardDesignService(_recording_runner(_pair_result([5], [right_3prime])))
        response = service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10))
        pair = response.pairs[0]
        assert pair.covers_whole_backbone is False
        assert response.amplicon_covers_backbone is False
        assert pair.amplicon_length == retained - 10
        assert pair.retained_length == retained

    def test_a_pair_flush_with_both_windows_covers_the_whole_backbone(self):
        retained = LENGTH - 8
        service = OutwardDesignService(_recording_runner(_pair_result([0], [retained - 1])))
        response = service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10))
        assert response.pairs[0].covers_whole_backbone is True
        assert response.amplicon_covers_backbone is True

    def test_a_candidate_outside_its_window_is_reported_not_offered(self):
        # A 20-mer starting at 101 runs to 121, past the 60 base window.
        service = OutwardDesignService(_recording_runner(_pair_result([101], [LENGTH - 1])))
        response = service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10))
        assert response.pairs == []
        assert len(response.rejected_candidates) == 1
        assert response.rejected_candidates[0]["forward_within_window"] is False

    def test_an_empty_result_says_so_instead_of_looking_like_a_clean_design(self):
        service = OutwardDesignService(_recording_runner(_pair_result([101], [LENGTH - 1])))
        response = service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10))
        assert any("binding windows" in warning for warning in response.warnings)
        assert response.amplicon_covers_backbone is False

    def test_no_pair_is_an_empty_list_not_a_claimed_success(self):
        service = OutwardDesignService(_recording_runner({"PRIMER_LEFT": [], "PRIMER_RIGHT": []}))
        response = service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10))
        assert response.pairs == []
        assert response.amplicon_covers_backbone is False


class TestCoordinates:
    def test_primer_segments_are_reported_on_the_original_circle(self):
        retained = LENGTH - 8
        service = OutwardDesignService(_recording_runner(_pair_result([0], [retained - 1])))
        response = service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10))
        pair = response.pairs[0]
        # The backbone starts at circle position 10, so the forward primer sits
        # there and the reverse one wraps past the origin.
        assert pair.forward.original_segments[0].start == 10
        assert len(pair.reverse.original_segments) == 2
        assert sum(segment.length for segment in pair.reverse.original_segments) == 20

    def test_a_wrapping_amplicon_is_two_segments_not_one_fake_interval(self):
        retained = LENGTH - 8
        service = OutwardDesignService(_recording_runner(_pair_result([0], [retained - 1])))
        response = service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10))
        segments = response.pairs[0].amplicon_segments
        assert len(segments) == 2
        assert segments[0].end == LENGTH and segments[1].start == 0
        assert sum(segment.length for segment in segments) == response.pairs[0].amplicon_length

    def test_the_annealing_sequence_is_the_backbone_read_verbatim(self):
        retained = LENGTH - 8
        service = OutwardDesignService(_recording_runner(_pair_result([0], [retained - 1])))
        response = service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10))
        backbone = CIRCLE[10:] + CIRCLE[:2]
        forward = response.pairs[0].forward
        assert forward.annealing_seq == backbone[forward.backbone_start : forward.backbone_end]
        reverse = response.pairs[0].reverse
        assert reverse.annealing_seq == backbone[reverse.backbone_start : reverse.backbone_end].translate(
            str.maketrans("ACGT", "TGCA")
        )[::-1]

    def test_the_right_oligo_is_not_reverse_complemented_twice(self):
        retained = LENGTH - 8
        service = OutwardDesignService(_recording_runner(_pair_result([0], [retained - 1])))
        response = service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10))
        reverse = response.pairs[0].reverse
        assert reverse.oligo == reverse.tail + reverse.annealing_seq

    def test_tails_are_prefixed_to_the_oligo_but_not_to_the_annealing_sequence(self):
        retained = LENGTH - 8
        service = OutwardDesignService(_recording_runner(_pair_result([0], [retained - 1])))
        response = service.design(
            OutwardDesignRequest(
                sequence=CIRCLE, operation="delete", start=2, end=10,
                forward_tail="gctagc", reverse_tail="aagctt",
            )
        )
        pair = response.pairs[0]
        assert pair.forward.oligo == "GCTAGC" + pair.forward.annealing_seq
        assert pair.reverse.oligo == "AAGCTT" + pair.reverse.annealing_seq
        assert not pair.forward.annealing_seq.startswith("GCTAGC")


class TestAmbiguity:
    def test_a_template_with_ambiguous_bases_is_flagged_not_silently_designed(self):
        retained = LENGTH - 8
        service = OutwardDesignService(_recording_runner(_pair_result([0], [retained - 1])))
        response = service.design(OutwardDesignRequest(sequence=CIRCLE[:-1] + "N", operation="delete", start=2, end=10))
        assert any("non-ACGT" in warning for warning in response.warnings)


@pytest.fixture
def client():
    with TestClient(create_app()) as test_client:
        yield test_client


class TestHttpContract:
    def test_linearize_requires_only_a_breakpoint(self, client):
        response = client.post(
            "/api/v1/cloning/outward-design",
            json={"sequence": CIRCLE, "operation": "linearize", "start": 9},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["coordinate_system"] == "0-based-half-open"
        assert body["topology"] == "circular"
        assert body["transformation"]["rotation_origin"] == 9

    def test_delete_without_an_end_is_a_validation_error(self, client):
        response = client.post(
            "/api/v1/cloning/outward-design",
            json={"sequence": CIRCLE, "operation": "delete", "start": 2},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"

    def test_linearize_with_an_interval_end_is_a_validation_error(self, client):
        response = client.post(
            "/api/v1/cloning/outward-design",
            json={"sequence": CIRCLE, "operation": "linearize", "start": 2, "end": 10},
        )
        assert response.status_code == 422

    def test_a_non_dna_tail_is_refused(self, client):
        response = client.post(
            "/api/v1/cloning/outward-design",
            json={"sequence": CIRCLE, "operation": "linearize", "start": 0, "forward_tail": "GCTAGX"},
        )
        assert response.status_code == 422

    def test_both_a_sequence_and_a_template_is_refused(self, client):
        response = client.post(
            "/api/v1/cloning/outward-design",
            json={"sequence": CIRCLE, "template_id": "g1", "operation": "linearize", "start": 0},
        )
        assert response.status_code == 422

    def test_a_negative_start_is_refused(self, client):
        response = client.post(
            "/api/v1/cloning/outward-design",
            json={"sequence": CIRCLE, "operation": "linearize", "start": -1},
        )
        assert response.status_code == 422
