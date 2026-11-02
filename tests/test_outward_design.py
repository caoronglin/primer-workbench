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
from primer3.web.services.outward_design_service import OutwardDesignError, OutwardDesignService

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
        service = OutwardDesignService(_recording_runner(_pair_result([0], [LENGTH - 21]), calls))
        service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10))
        seq_args = calls[0][0]
        assert seq_args["SEQUENCE_TEMPLATE"] == CIRCLE[10:] + CIRCLE[:2]
        assert len(seq_args["SEQUENCE_TEMPLATE"]) == LENGTH - 8

    def test_no_position_constraint_is_faked_on_the_way_to_the_engine(self):
        calls = []
        service = OutwardDesignService(_recording_runner(_pair_result([0], [LENGTH - 21]), calls))
        response = service.design(
            OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10,
                                 forward_window=40, reverse_window=50)
        )
        seq_args = calls[0][0]
        assert "PRIMER_PAIR_OK_REGION_LIST" not in seq_args
        assert seq_args["SEQUENCE_PRIMER_PAIR_OK_REGION_LIST"] == [[0, 40, LENGTH - 8 - 50, 50]]
        assert response.position_constraint_enforced is True

    def test_a_linearized_circle_hands_over_the_whole_molecule(self):
        calls = []
        service = OutwardDesignService(_recording_runner(_pair_result([0], [LENGTH - 21]), calls))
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

    def test_a_delete_end_past_the_circle_is_refused_before_primer3_runs(self):
        calls = []
        service = OutwardDesignService(_recording_runner(_pair_result([0], [100]), calls))
        with pytest.raises(ValidationError) as excinfo:
            service.design(
                OutwardDesignRequest(sequence="ACGT" * 200, operation="delete", start=700, end=900)
            )
        assert "template length 800" in str(excinfo.value)
        assert calls == [], "an out-of-circle interval must not be folded into another deletion"

    def test_an_end_at_the_template_length_is_accepted(self):
        calls = []
        service = OutwardDesignService(_recording_runner(_pair_result([0], [699]), calls))
        response = service.design(
            OutwardDesignRequest(sequence="ACGT" * 200, operation="delete", start=700, end=800)
        )
        assert response.transformation.deleted_length == 100
        assert response.transformation.retained_length == 700
        assert response.transformation.rotation_origin == 0
        assert calls and len(calls[0][0]["SEQUENCE_TEMPLATE"]) == 700


class TestDefaultProductRange:
    """A short retained backbone must not become an inverted default range."""

    @pytest.mark.parametrize("sequence, request_kwargs, retained", [
        (CIRCLE[:50], {"operation": "linearize", "start": 0}, 50),
        (CIRCLE[:100], {"operation": "delete", "start": 0, "end": 50}, 50),
    ])
    def test_a_backbone_shorter_than_the_minimum_product_is_refused_with_remedies(
        self, sequence, request_kwargs, retained
    ):
        calls = []
        service = OutwardDesignService(_recording_runner(_pair_result([], []), calls))
        with pytest.raises(ValidationError) as excinfo:
            service.design(OutwardDesignRequest(sequence=sequence, **request_kwargs))
        message = str(excinfo.value)
        assert f"{retained} bp" in message
        assert "60" in message
        assert "product_size_range" in message
        assert calls == [], "the inverted-range request must be caught before the engine"

    @pytest.mark.parametrize("length", [60, 65])
    def test_a_retained_backbone_at_the_minimum_reaches_the_engine(self, length):
        calls = []
        service = OutwardDesignService(_recording_runner(_pair_result([], []), calls))
        response = service.design(
            OutwardDesignRequest(sequence=CIRCLE[:length], operation="linearize", start=0)
        )
        assert calls, "a 60-65 bp backbone is still a legal request"
        assert calls[0][0]["PRIMER_PRODUCT_SIZE_RANGE"] == [[60, length]]
        assert response.product_size_range == f"60-{length}"

    def test_an_explicit_product_range_is_kept_on_a_short_backbone(self):
        calls = []
        service = OutwardDesignService(_recording_runner(_pair_result([], []), calls))
        response = service.design(
            OutwardDesignRequest(
                sequence=CIRCLE[:50], operation="linearize", start=0, product_size_range="40-50"
            )
        )
        assert calls[0][0]["PRIMER_PRODUCT_SIZE_RANGE"] == [[40, 50]]
        assert response.product_size_range == "40-50"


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
        with pytest.raises(OutwardDesignError, match="outside"):
            service.design(OutwardDesignRequest(sequence=CIRCLE, operation="delete", start=2, end=10))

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

    def test_an_out_of_circle_delete_end_is_a_422_not_a_design_result(self, monkeypatch):
        from primer3.web.api.v1 import cloning as api

        calls = []
        monkeypatch.setattr(
            api,
            "get_outward_design_service",
            lambda: OutwardDesignService(_recording_runner(_pair_result([0], [100]), calls)),
        )
        with TestClient(create_app()) as test_client:
            response = test_client.post(
                "/api/v1/cloning/outward-design",
                json={"sequence": "ACGT" * 200, "operation": "delete", "start": 700, "end": 900},
            )
        assert response.status_code == 422
        body = response.json()
        assert body["error"]["code"] == "validation_error"
        assert "template length 800" in body["error"]["message"]
        assert calls == [], "the error must come from geometry, not from an engine result"

    @pytest.mark.parametrize("payload", [
        {"sequence": CIRCLE[:50], "operation": "linearize", "start": 0},
        {"sequence": CIRCLE[:100], "operation": "delete", "start": 0, "end": 50},
    ])
    def test_a_backbone_below_the_product_minimum_is_a_422_not_an_engine_error(self, monkeypatch, payload):
        from primer3.web.api.v1 import cloning as api

        calls = []
        monkeypatch.setattr(
            api,
            "get_outward_design_service",
            lambda: OutwardDesignService(_recording_runner(_pair_result([], []), calls)),
        )
        with TestClient(create_app()) as test_client:
            response = test_client.post("/api/v1/cloning/outward-design", json=payload)
        assert response.status_code == 422
        message = response.json()["error"]["message"]
        assert "50 bp" in message
        assert "60" in message
        assert "product_size_range" in message
        assert calls == [], "the inverted-range default must fail before the engine is asked"


@pytest.mark.parametrize("extra", [
    {"SEQUENCE_TEMPLATE": "ACGT"}, {"PRIMER_NUM_RETURN": "100"},
    {"PRIMER_FIRST_BASE_INDEX": "1"}, {"PRIMER_THERMODYNAMIC_PARAMETERS_PATH": "/tmp"},
    {"PRIMER_PAIR_OK_REGION_LIST": "0,20,40,20"},
])
def test_outward_rejects_overrides_of_coordinates_and_file_access(extra):
    with pytest.raises(ValueError):
        OutwardDesignRequest(sequence=CIRCLE, operation="linearize", start=0, extra_args=extra)


def test_outward_refuses_inconsistent_engine_binding_sequence():
    result = _pair_result([0], [LENGTH - 1])
    result["PRIMER_RIGHT"][0]["SEQUENCE"] = "A" * 20
    with pytest.raises(OutwardDesignError, match="does not match"):
        OutwardDesignService(_recording_runner(result)).design(
            OutwardDesignRequest(sequence=CIRCLE, operation="linearize", start=0))


def test_outward_checks_cancellation_after_engine_returns():
    from types import SimpleNamespace
    from unittest.mock import Mock

    job = SimpleNamespace(cancellation_token=SimpleNamespace(check=Mock(side_effect=[None, None, RuntimeError("cancelled")])))
    service = OutwardDesignService(_recording_runner(_pair_result([0], [LENGTH - 1])))
    with pytest.raises(RuntimeError, match="cancelled"):
        service.design(OutwardDesignRequest(sequence=CIRCLE, operation="linearize", start=0), job=job)


def test_real_engine_honors_distinct_windows_and_binding_readback():
    """A real-engine ablation: disjoint windows must change returned coordinates."""
    from primer3.web.primer3_adapter import get_runner

    sequence = _designable(800)
    runner = get_runner()
    base = {"SEQUENCE_TEMPLATE": sequence, "PRIMER_PRODUCT_SIZE_RANGE": [[60, 800]], "PRIMER_NUM_RETURN": 3}
    positions = []
    for region in ([0, 100, 650, 150], [200, 150, 450, 150]):
        result = runner.design_primers({**base, "SEQUENCE_PRIMER_PAIR_OK_REGION_LIST": [region]}, {})
        assert result["PRIMER_LEFT"] and result["PRIMER_RIGHT"]
        left = result["PRIMER_LEFT"][0]
        right = result["PRIMER_RIGHT"][0]
        a, n = left["COORDS"]
        b, m = right["COORDS"]
        assert region[0] <= a and a + n <= region[0] + region[1]
        assert region[2] <= b - m + 1 and b + 1 <= region[2] + region[3]
        assert sequence[a:a+n] == left["SEQUENCE"]
        assert sequence[b-m+1:b+1].translate(str.maketrans("ACGT", "TGCA"))[::-1] == right["SEQUENCE"]
        positions.append((a, b))
    assert positions[0] != positions[1]


def test_async_outward_job_publishes_verified_result(client):
    import time

    response = client.post("/api/v1/cloning/outward-design/jobs", json={
        "sequence": _designable(800), "operation": "linearize", "start": 10,
        "forward_window": 100, "reverse_window": 150,
    })
    assert response.status_code == 202
    for _ in range(100):
        payload = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()
        if payload["status"] in {"completed", "failed", "cancelled", "interrupted"}:
            break
        time.sleep(0.02)
    assert payload["status"] == "completed", payload
    assert payload["result"]["position_constraint_enforced"] is True
    assert payload["result"]["pairs"]


@pytest.mark.parametrize("seqid", ["circleA", "circleB"])
def test_saved_template_reads_the_selected_fasta_record(tmp_path, monkeypatch, seqid):
    from types import SimpleNamespace

    from primer3.web.repositories import upload_repository
    from primer3.web.services import genome_service

    path = tmp_path / "circles.fa"
    path.write_text(f">circleA\n{CIRCLE}\n>circleB\n{CIRCLE[::-1]}\n")
    monkeypatch.setattr(upload_repository, "get_upload_repository", lambda: SimpleNamespace(get_path=lambda _: path))
    monkeypatch.setattr(genome_service, "get_genome_service", lambda: SimpleNamespace(
        get_genome_info=lambda _: {"file_hash": "reference", "seqids": ["circleA", "circleB"]}))
    calls = []
    result = OutwardDesignService(_recording_runner(_pair_result([0], [LENGTH-1]), calls)).design(
        OutwardDesignRequest(template_id="reference", seqid=seqid, operation="linearize", start=0))
    assert calls[0][0]["SEQUENCE_TEMPLATE"] == (CIRCLE if seqid == "circleA" else CIRCLE[::-1])
    assert result.source["seqid"] == seqid


def test_saved_template_rejects_oversized_record_before_engine(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from primer3.web.repositories import upload_repository
    from primer3.web.schemas.cloning import MAX_OUTWARD_SEQUENCE_LENGTH
    from primer3.web.services import genome_service

    path = tmp_path / "large.fa"
    path.write_bytes(b">circle\n" + b"A" * (MAX_OUTWARD_SEQUENCE_LENGTH + 1))
    monkeypatch.setattr(upload_repository, "get_upload_repository", lambda: SimpleNamespace(get_path=lambda _: path))
    monkeypatch.setattr(genome_service, "get_genome_service", lambda: SimpleNamespace(get_genome_info=lambda _: {"seqids": ["circle"]}))
    calls = []
    with pytest.raises(ValidationError, match="exceeds"):
        OutwardDesignService(_recording_runner({}, calls)).design(
            OutwardDesignRequest(template_id="reference", operation="linearize", start=0))
    assert calls == []


def test_saved_template_checks_cancellation_while_skipping_records(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from primer3.web.repositories import upload_repository
    from primer3.web.services import genome_service

    path = tmp_path / "circles.fa"
    path.write_bytes(b">large\n" + b"A" * 100000 + b"\n>circle\nACGT\n")
    monkeypatch.setattr(upload_repository, "get_upload_repository", lambda: SimpleNamespace(get_path=lambda _: path))
    monkeypatch.setattr(genome_service, "get_genome_service", lambda: SimpleNamespace(get_genome_info=lambda _: {"seqids": ["large", "circle"]}))
    job = SimpleNamespace(cancellation_token=SimpleNamespace(check=Mock(side_effect=RuntimeError("cancelled"))))
    with pytest.raises(RuntimeError, match="cancelled"):
        OutwardDesignService()._resolve_sequence(
            OutwardDesignRequest(template_id="reference", seqid="circle", operation="linearize", start=0), job=job)


def _install_saved_template(tmp_path, monkeypatch, records, info):
    from types import SimpleNamespace

    from primer3.web.repositories import upload_repository
    from primer3.web.services import genome_service

    path = tmp_path / "template.fa"
    path.write_text("".join(f">{seqid}\n{sequence}\n" for seqid, sequence in records))
    monkeypatch.setattr(upload_repository, "get_upload_repository", lambda: SimpleNamespace(get_path=lambda _: path))
    monkeypatch.setattr(genome_service, "get_genome_service", lambda: SimpleNamespace(get_genome_info=lambda _: info))
    return path


def test_saved_template_without_seqid_metadata_refuses_a_multi_record_file(tmp_path, monkeypatch):
    # No `seqids` metadata means the contract cannot prove which record the
    # caller meant. Reading the first record anyway would silently design on the
    # wrong contig, so the presence of a second record is detected and refused.
    _install_saved_template(
        tmp_path, monkeypatch,
        [("circleA", CIRCLE), ("circleB", CIRCLE[::-1])],
        {"file_hash": "reference"},
    )
    calls = []
    with pytest.raises(ValidationError) as excinfo:
        OutwardDesignService(_recording_runner({}, calls)).design(
            OutwardDesignRequest(template_id="reference", operation="linearize", start=0)
        )
    message = str(excinfo.value)
    assert "seqid" in message
    assert "circleA" in message and "circleB" in message
    assert calls == [], "no primer design may run on a silently chosen record"


def test_saved_template_without_seqid_metadata_is_a_422_over_http(tmp_path, monkeypatch):
    from primer3.web.api.v1 import cloning as api

    _install_saved_template(
        tmp_path, monkeypatch,
        [("circleA", CIRCLE), ("circleB", CIRCLE[::-1])],
        {"file_hash": "reference"},
    )
    calls = []
    monkeypatch.setattr(
        api,
        "get_outward_design_service",
        lambda: OutwardDesignService(_recording_runner({}, calls)),
    )
    with TestClient(create_app()) as test_client:
        response = test_client.post(
            "/api/v1/cloning/outward-design",
            json={"template_id": "reference", "operation": "linearize", "start": 0},
        )
    assert response.status_code == 422
    assert "seqid" in response.json()["error"]["message"]
    assert calls == []


def test_saved_template_without_seqid_metadata_resolves_a_single_record(tmp_path, monkeypatch):
    _install_saved_template(
        tmp_path, monkeypatch,
        [("circle", CIRCLE)],
        {"file_hash": "reference"},
    )
    calls = []
    result = OutwardDesignService(_recording_runner(_pair_result([0], [LENGTH - 1]), calls)).design(
        OutwardDesignRequest(template_id="reference", operation="linearize", start=0)
    )
    assert result.source["seqid"] == "circle"
    assert calls and calls[0][0]["SEQUENCE_TEMPLATE"] == CIRCLE


def test_saved_template_without_seqid_metadata_still_honors_an_explicit_seqid(tmp_path, monkeypatch):
    _install_saved_template(
        tmp_path, monkeypatch,
        [("circleA", CIRCLE), ("circleB", CIRCLE[::-1])],
        {"file_hash": "reference"},
    )
    calls = []
    result = OutwardDesignService(_recording_runner(_pair_result([0], [LENGTH - 1]), calls)).design(
        OutwardDesignRequest(template_id="reference", seqid="circleB", operation="linearize", start=0)
    )
    assert result.source["seqid"] == "circleB"
    assert calls and calls[0][0]["SEQUENCE_TEMPLATE"] == CIRCLE[::-1]
