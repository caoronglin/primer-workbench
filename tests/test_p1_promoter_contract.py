"""Contract tests for the promoter design chain (F6 / wave-2 #8, #9, hint).

These tests are deliberately written against the *observable* contract:

* ``W2-8-GUARD`` — ``/promoters/design`` merged ``design_params`` straight into
  ``global_args`` and bypassed ``validate_raw_primer3_args``.  The same
  forbidden key was a synchronous 422 on ``/api/v1/design`` but a 200 plus a
  failed background job on ``/api/v1/promoters/design`` (the real route; the
  review's ``/genomes/{id}/promoters/design`` path does not exist).
* ``W2-9-COORDS`` — the promoter job payload mixed 1-based inclusive
  ``promoter_region`` coordinates with template-local 0-based ``pairs`` and
  declared neither ``coordinate_system`` nor ``genome_id``; ``pairs`` carried
  no genomic fields at all.
* ``W2-HINT`` — an unknown annotation suffix (for example ``refseq.txt``)
  silently fell back to ``gff3``, which truncates GTF attributes, drops BED
  content, and marks nothing as inferred.
* ``F17-SNIFF`` — the W2-HINT fix over-rejected: an unknown-suffix GTF whose
  attribute column uses bare ``key value`` pairs (no quotes, no semicolons)
  reached 422 even though the shared ``parse_gtf_attributes`` grammar (and the
  old ``gff3`` fallback) parse it.  F17 re-aligns the sniffer with the shared
  grammar and unifies the empty-set (comment-only / header-only / empty) policy.

The guard and coordinate tests use the real app/engine through ``TestClient``;
the hint tests drive ``GenomeService`` directly so they exercise the
``genome_service`` fallback rather than the concurrent
``storage/uploads.py`` validator.
"""
from __future__ import annotations

import random
import time
from types import SimpleNamespace

import pytest

from primer3.web.services.genome_service import GenomeService

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

TERMINAL_JOB_STATES = {"completed", "failed", "cancelled", "interrupted"}

# The same three forbidden-key classes V6 exercised against /design.
FORBIDDEN_RAW_PARAMS = [
    pytest.param({"PRIMER_MISPRIMING_LIBRARY": "nope"}, id="library-path"),
    pytest.param({"primer_num_return": 3}, id="lowercase-key"),
    pytest.param({"SEQUENCE_TARGET": [0, 5]}, id="raw-region-key"),
]


def _wait_job(client, job_id: str, timeout: float = 90.0) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        last = client.get(f"/api/v1/jobs/{job_id}").json()
        if last.get("status") in TERMINAL_JOB_STATES:
            return last
        time.sleep(0.05)
    return last


def _revcomp(seq: str) -> str:
    return seq.translate(str.maketrans("ACGT", "TGCA"))[::-1]


@pytest.fixture(scope="module")
def promoter_genome(client):
    """Index one deterministic 4 kb genome and return (genome_id, seqid, sequence)."""
    random.seed(42)
    sequence = "".join(random.choice("ACGT") for _ in range(4000))
    created = client.post(
        "/api/v1/genomes/from-sequence",
        json={"name": "f6 promoter contract", "sequence": sequence},
    )
    assert created.status_code == 200, created.text
    genome_id = created.json()["genome_id"]
    index_job = _wait_job(client, created.json()["index_job"]["job_id"])
    assert index_job.get("status") == "completed", index_job

    info = client.get(f"/api/v1/genomes/{genome_id}").json()
    seqids = info.get("seqids") or []
    assert seqids, info
    return genome_id, seqids[0], sequence


# ---------------------------------------------------------------------------
# W2-8-GUARD: the raw Primer3 argument guard must be synchronous and shared
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("params", FORBIDDEN_RAW_PARAMS)
def test_w2_8_forbidden_design_params_rejected_synchronously(client, test_sequence, params):
    """The same forbidden raw arg must 422 on both design paths, same code."""
    design = client.post("/api/v1/design", json={"sequence": test_sequence, "global_args": params})
    assert design.status_code == 422, design.text

    promoter = client.post(
        "/api/v1/promoters/design",
        json={
            "genome_id": "0" * 64,
            "seqid": "chr1",
            "cds_start": 100,
            "cds_end": 200,
            "strand": "+",
            "upstream": 50,
            "downstream": 50,
            "design_params": params,
        },
    )
    # Before the fix this was 200 + {"job_id": ...} and failed only in the job.
    assert promoter.status_code == 422, promoter.text

    design_code = design.json()["error"]["code"]
    promoter_code = promoter.json()["error"]["code"]
    assert design_code == promoter_code == "validation_error"


# ---------------------------------------------------------------------------
# W2-9-COORDS: the promoter result must declare its coordinate systems
# ---------------------------------------------------------------------------


def test_w2_9_promoter_payload_declares_coordinate_system(client, promoter_genome):
    genome_id, seqid, genome = promoter_genome
    cds_start, cds_end = 1600, 1800
    upstream, downstream = 200, 200

    submitted = client.post(
        "/api/v1/promoters/design",
        json={
            "genome_id": genome_id,
            "seqid": seqid,
            "cds_start": cds_start,
            "cds_end": cds_end,
            "strand": "+",
            "upstream": upstream,
            "downstream": downstream,
            "design_params": {"PRIMER_NUM_RETURN": 3},
        },
    )
    assert submitted.status_code == 200, submitted.text
    job = _wait_job(client, submitted.json()["job_id"])
    assert job.get("status") == "completed", job
    payload = job["result"]

    # Payload-level annotation: chromosome coordinates plus the genome identity.
    assert payload["coordinate_system"] == "chromosome"
    assert payload["genome_id"] == genome_id
    # The response contract must not drop the raw engine dump while validating.
    assert isinstance(payload["raw"], dict) and payload["raw"]
    detail = payload["coordinate_system_detail"]
    assert "promoter_region" in detail
    assert "pairs" in detail

    region = payload["promoter_region"]
    assert region["coordinate_system"] == "chromosome"
    assert region["interval_semantics"] == "1-based-inclusive"
    # promoter_region.start/end are 1-based inclusive on the chromosome.
    assert region["sequence"] == genome[region["start"] - 1 : region["end"]]
    assert len(region["sequence"]) == region["end"] - region["start"] + 1 == region["length"]

    cds = payload["cds"]
    assert cds["coordinate_system"] == "chromosome"
    assert cds["interval_semantics"] == "1-based-inclusive"

    pairs = payload["pairs"]
    assert payload["pair_count"] == len(pairs) > 0
    offset = region["start"] - 1  # 0-based chromosome offset of the promoter template

    for pair in pairs:
        assert pair["coordinate_system"] == "chromosome"
        assert pair["genome_seqid"] == seqid
        # Template-local 0-based half-open values and chromosome 1-based
        # inclusive values must describe the same bases through the offset.
        assert pair["left_genomic_start"] - 1 - offset == pair["left_start"]
        assert pair["left_genomic_end"] - offset == pair["left_end"]
        assert pair["right_genomic_start"] - 1 - offset == pair["right_binding_start"]
        assert pair["right_genomic_end"] - offset == pair["right_end"]

    pair = next(p for p in pairs if p.get("left_seq") and p.get("right_seq"))
    # The left primer must be the same segment when read through either system.
    assert region["sequence"][pair["left_start"] : pair["left_end"]] == pair["left_seq"]
    assert genome[pair["left_genomic_start"] - 1 : pair["left_genomic_end"]] == pair["left_seq"]
    # The right primer binds the reverse strand.
    right_window = genome[pair["right_genomic_start"] - 1 : pair["right_genomic_end"]]
    assert _revcomp(right_window) == pair["right_seq"]
    # The amplicon interval is self-consistent across both systems.
    assert genome[pair["left_genomic_start"] - 1 : pair["right_genomic_end"]] == pair["product_sequence"]
    assert pair["left_genomic_end"] - pair["left_genomic_start"] + 1 == pair["left_length"]


# ---------------------------------------------------------------------------
# W2-HINT: unknown annotation suffix must not be silently guessed
# ---------------------------------------------------------------------------

GFF3_IN_TXT = b"##gff-version 3\nchr1\tsrc\tgene\t1\t100\t.\t+\t.\tID=g1;Name=foo\n"
GTF_IN_TXT = b'chr1\tsrc\tgene\t1\t100\t.\t+\t.\tgene_id "g1"; transcript_id "t1";\n'
BED_IN_TXT = b"chr1\t0\t100\tfeat1\n"


def _service(tmp_path) -> GenomeService:
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir(parents=True)
    (genome_dir / "genome_meta.json").write_text(
        '{"genome_id": "genome-1", "name": "reference.fa", "file_size": 20, "indexed": true}',
        encoding="utf-8",
    )
    # UploadRepository now separates the read-only path accessor from the
    # directory-creating writer accessor. This test double owns an existing
    # fixture directory, so both methods resolve to the same path.
    return GenomeService(upload_repo=SimpleNamespace(
        genome_dir=lambda _genome_id: genome_dir,
        get_genome_dir=lambda _genome_id, create=True: genome_dir,
    ))


def test_w2_hint_unknown_suffix_reports_inferred_format(tmp_path):
    """``.txt`` + GFF3 content is parsed as GFF3 and explicitly marked inferred."""
    service = _service(tmp_path)
    result = service.add_annotation("genome-1", GFF3_IN_TXT, "ncbi_annotation.txt", fmt="auto")

    assert result["format"] == "gff3"
    assert result["format_inferred"] is True
    assert result["warnings"], result
    assert result["feature_count"] == 1

    info = service.get_genome_info("genome-1")
    assert info["annotation_format_inferred"] == {"gff": True}

    items = service.get_features("genome-1", page=1, page_size=10)["items"]
    assert items, "GFF3 content in a .txt file must not silently parse to zero features"
    assert items[0]["attributes"].get("ID") == "g1"


def test_w2_hint_gtf_content_in_txt_is_not_parsed_as_gff3(tmp_path):
    """A RefSeq-style ``.txt`` GTF must be sniffed as GTF, not silently read as GFF3."""
    service = _service(tmp_path)
    result = service.add_annotation("genome-1", GTF_IN_TXT, "refseq_annotation.txt", fmt="auto")

    assert result["format"] == "gtf"
    assert result["format_inferred"] is True
    assert result["warnings"], result

    items = service.get_features("genome-1", page=1, page_size=10)["items"]
    assert items, "GTF content must not silently parse to zero features"
    attributes = items[0]["attributes"]
    assert attributes.get("gene_id") == "g1"
    assert attributes.get("transcript_id") == "t1"


def test_w2_hint_bed_content_in_txt_is_not_parsed_as_gff3(tmp_path):
    """BED content with an unknown suffix must be sniffed, not dropped as gff3."""
    service = _service(tmp_path)
    result = service.add_annotation("genome-1", BED_IN_TXT, "targets.txt", fmt="auto")

    assert result["format"] == "bed"
    assert result["format_inferred"] is True
    assert result["warnings"], result
    assert result["feature_count"] == 1
    feature = service.get_features("genome-1", page=1, page_size=10)["items"][0]
    assert feature["feature_id"] == "feat1"


def test_w2_hint_unknown_content_is_rejected_instead_of_guessed(tmp_path):
    """When neither filename nor content identifies a format, fail loudly."""
    from primer3.web.errors import ValidationError

    service = _service(tmp_path)
    with pytest.raises(ValidationError):
        service.add_annotation("genome-1", b"not an annotation at all\n", "mystery.txt", fmt="auto")


# ---------------------------------------------------------------------------
# F17-SNIFF: align the unknown-suffix sniffer with the shared attribute grammar
# ---------------------------------------------------------------------------

# V10's real over-rejection shape: a GTF whose attribute column is bare
# ``key value`` pairs with neither quotes nor semicolons.  The shared
# ``parse_gtf_attributes`` grammar accepts it, so the sniffer must call it GTF
# instead of rejecting the upload.
UNQUOTED_GTF_IN_TXT = b"chr1\tgi|x|y\tgene\t100\t200\t.\t+\t.\tgene_id g1\n"
# The F6 quoting fix (``;`` inside a quoted value) must not regress.
QUOTED_SEMICOLON_GTF_IN_TXT = b'chr1\tsrc\tgene\t1\t100\t.\t+\t.\tgene_id "g1"; note "a; b";\n'
# A GFF3 data row with no ``##gff-version`` header still has to sniff as GFF3.
HEADERLESS_GFF3_IN_TXT = b"chr1\tsrc\tgene\t1\t100\t.\t+\t.\tID=g1;Name=foo\n"
# A 9-column row whose 9th column matches neither the GFF3 nor the GTF grammar.
UNPARSEABLE_ATTRS_IN_TXT = b"chr1\tsrc\tgene\t1\t100\t.\t+\t.\tgene_id\n"
# Empty-set corpus: comment-only, header-only, and a truly empty file.
COMMENT_ONLY_IN_TXT = b"# nothing but comments here\n# and here\n"
HEADER_ONLY_GFF3_IN_TXT = b"##gff-version 3\n"


def test_f17_unquoted_gtf_in_txt_is_accepted_as_gtf(tmp_path):
    """A bare ``key value`` GTF attribute column must parse as GTF, not 422."""
    service = _service(tmp_path)
    result = service.add_annotation("genome-1", UNQUOTED_GTF_IN_TXT, "refseq_annotation.txt", fmt="auto")

    assert result["format"] == "gtf"
    assert result["format_inferred"] is True
    assert result["warnings"], result
    assert result["feature_count"] >= 1

    items = service.get_features("genome-1", page=1, page_size=10)["items"]
    assert items, "unquoted GTF content must not be rejected or parsed to zero features"
    assert items[0]["attributes"].get("gene_id") == "g1"


def test_f17_quoted_semicolon_gtf_in_txt_is_still_accepted(tmp_path):
    """F6's quoted-``;`` handling must survive the F17 sniffer change."""
    service = _service(tmp_path)
    result = service.add_annotation("genome-1", QUOTED_SEMICOLON_GTF_IN_TXT, "refseq_annotation.txt", fmt="auto")

    assert result["format"] == "gtf"
    assert result["format_inferred"] is True
    assert result["feature_count"] == 1

    item = service.get_features("genome-1", page=1, page_size=10)["items"][0]
    assert item["attributes"].get("gene_id") == "g1"
    assert item["attributes"].get("note") == "a; b"


def test_f17_headerless_gff3_in_txt_is_still_gff3(tmp_path):
    """A GFF3 data row without the version directive still sniffs as GFF3."""
    service = _service(tmp_path)
    result = service.add_annotation("genome-1", HEADERLESS_GFF3_IN_TXT, "custom.txt", fmt="auto")

    assert result["format"] == "gff3"
    assert result["format_inferred"] is True
    assert result["feature_count"] == 1

    item = service.get_features("genome-1", page=1, page_size=10)["items"][0]
    assert item["attributes"].get("ID") == "g1"


def test_f17_unrecognisable_content_is_rejected_with_position(tmp_path):
    """Undecidable *data* rows are rejected with a line/column diagnostic."""
    from primer3.web.errors import ValidationError

    service = _service(tmp_path)
    with pytest.raises(ValidationError) as excinfo:
        service.add_annotation("genome-1", UNPARSEABLE_ATTRS_IN_TXT, "mystery.txt", fmt="auto")

    message = str(excinfo.value)
    assert "line 1" in message, message
    assert "column 9" in message, message


def test_f17_empty_set_policy_is_200_with_zero_features(tmp_path):
    """F17 unified policy: comment-only / header-only / empty all store 0 features.

    The chosen policy is ``200 + feature_count=0 + warnings`` (never a 4xx):
    known suffixes (``.gff3``/``.gtf``/``.bed``) already return an empty store
    through ``gff_parser._finish_parse`` (which only escalates when
    ``parsed == 0 and data_lines > 0``), and that module is out of F17's edit
    scope, so rejecting here would make behavior depend on the filename.
    """
    for label, payload in (
        ("comment-only", COMMENT_ONLY_IN_TXT),
        ("header-only", HEADER_ONLY_GFF3_IN_TXT),
        ("empty", b""),
    ):
        service = _service(tmp_path / label)
        result = service.add_annotation("genome-1", payload, "mystery.txt", fmt="auto")

        assert result["format"] == "gff3", (label, result)
        assert result["feature_count"] == 0, (label, result)
        assert result["format_inferred"] is True, (label, result)
        assert result["warnings"], (label, result)
        assert service.get_features("genome-1", page=1, page_size=10)["items"] == [], label
