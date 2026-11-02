"""Wave 2 R2-1 / R2-2 failure-first regression tests.

These are deliberately NOT marked ``legacy``: they are the failing-before /
fixed-after evidence for the two independently verified defects in
``docs/optimization/wave2-full-repo-review-2026-09-26.md`` §3 (#1 and #5).

#1 (P1): space-delimited BED passed the upload validator but ``parse_bed``
        silently dropped every row, so ``POST /genomes/{id}/annotations``
        returned 200 with ``feature_count=0`` and overwrote a good partition.
#5 (P2): GFF/GTF attributes were split on every ``;`` even inside quotes, and
        the validator shared that bug, so a real RefSeq GTF was rejected with
        422 and an accepted-but-mis-parsed file silently truncated attributes.

Only symbols that already existed before the fix are imported at module scope,
so the pre-fix run fails on real assertions instead of a collection error.

F14 update: the BED splitter is per line (Tab present -> split on Tab only,
otherwise any whitespace run), which is what keeps a tab-separated ``name``
field with spaces intact.  Three F4 "loosenings" flagged by V8 are asserted
back to rejection here (GFF3 bare Tab in column 9, GTF ``key<TAB>"value"``,
GFF3 ``tag = value``); see ``tests/test_p1_bed_tab_name.py`` for the BED half.
"""
from __future__ import annotations

import io
import uuid

import pytest

from primer3.web.errors import ValidationError
from primer3.web.genome.gff_parser import parse_bed, parse_gff3, parse_gtf
from primer3.web.storage.uploads import _validate_bed_stream, _validate_claimed_stream

SPACE_BED = (
    "chr1 0 100 AluY 500 +\n"
    "chr1 200 250 L1 300 -\n"
    "chr2 10 20 AluSx 0 -\n"
)

TAB_BED = (
    "chr1\t0\t100\tAluY\t500\t+\n"
    "chr1\t200\t250\tL1\t300\t-\n"
    "chr2\t10\t20\tAluSx\t0\t-\n"
)

# Per-line mixed separators: one tab-separated row, one space-separated row.
# The separator is chosen per line (Tab present -> Tab), never per field: a line
# that mixes Tab *and* whitespace inside one column is ambiguous and rejected
# (see ``test_p1_bed_tab_name.py::test_intra_line_mixed_separators_are_rejected``).
MIXED_BED = (
    "# a comment line, spaces and all\n"
    "track name=repeats\n"
    "browser position chr1:1-100\n"
    "chr1\t0\t100\tAluY\t500\t+\n"
    "chr1 200 250 L1 300 -\n"
    "\n"
    "chr2 10 20 AluSx 0 -\n"
)

EXPECTED = [
    ("AluY", "chr1", 1, 100, "+"),
    ("L1", "chr1", 201, 250, "-"),
    ("AluSx", "chr2", 11, 20, "-"),
]


def _triples(features):
    return [(f["feature_id"], f["seqid"], f["start"], f["end"], f["strand"]) for f in features]


def _write_bed(tmp_path, payload: str):
    path = tmp_path / "annotation.bed"
    path.write_text(payload, encoding="utf-8")
    return path


def _unique_sequence() -> str:
    """ACGT sequence that differs on every call.

    The session-scoped ``client`` shares a persistent data directory and genomes
    are content-addressed, so a fixed sequence would collide with artifacts left
    by an earlier run (for example the pre-fix reproduction of this very test).
    """
    bases = "".join("ACGT"[byte % 4] for byte in uuid.uuid4().bytes)
    return bases * 6


def test_space_delimited_bed_parses_every_record(tmp_path):
    features = list(parse_bed(_write_bed(tmp_path, SPACE_BED)))

    assert _triples(features) == EXPECTED
    # BED is 0-based half-open; the internal representation stays 1-based.
    assert [f["end"] - f["start"] + 1 for f in features] == [100, 50, 10]


def test_tab_delimited_bed_still_parses_every_record(tmp_path):
    features = list(parse_bed(_write_bed(tmp_path, TAB_BED)))

    assert _triples(features) == EXPECTED


def test_mixed_separators_with_comments_track_and_browser(tmp_path):
    features = list(parse_bed(_write_bed(tmp_path, MIXED_BED)))

    assert _triples(features) == EXPECTED


@pytest.mark.parametrize("payload", [SPACE_BED, TAB_BED, MIXED_BED])
def test_validator_and_parser_agree_on_bed_records(tmp_path, payload):
    """The upload gate and the parser must accept the exact same BED rows."""
    validated = _validate_claimed_stream(io.BytesIO(payload.encode()), "x.bed", "text/plain", "bed")

    features = list(parse_bed(_write_bed(tmp_path, payload)))

    assert validated["records"] == 3
    assert len(features) == 3


def test_parser_reports_zero_feature_files_instead_of_returning_empty(tmp_path):
    """A non-empty file with no parseable rows must fail, never silently yield 0."""
    bed = _write_bed(tmp_path, "chr1\tnope\tnope\nchr1\talso\tnope\n")

    with pytest.raises(ValidationError):
        list(parse_bed(bed))


def test_space_bed_annotation_upload_is_not_a_silent_zero(client):
    """Real HTTP end-to-end: the V5 reproduction must no longer produce 200+0."""
    # Unique sequence so the content-addressed genome id cannot collide with any
    # other test or the V5 reproduction script.
    sequence = _unique_sequence()
    response = client.post(
        "/api/v1/genomes/from-sequence",
        json={"name": "f4-bed-whitespace", "sequence": sequence},
    )
    assert response.status_code == 200, response.text
    genome_id = response.json()["genome_id"]
    annotations_url = f"/api/v1/genomes/{genome_id}/annotations"

    # Seed a good tab partition first: the defect replaced it with an empty one.
    tab = client.post(
        annotations_url,
        files={"file": ("repeats.bed", TAB_BED.encode(), "text/plain")},
        data={"annotation_type": "bed", "annotation_role": "reference"},
    )
    assert tab.status_code == 200, tab.text
    assert tab.json()["feature_count"] == 3

    # Then the legal whitespace-delimited BED through the same endpoint.
    spaced = client.post(
        annotations_url,
        files={"file": ("spaced.bed", SPACE_BED.encode(), "text/plain")},
        data={"annotation_type": "bed", "annotation_role": "reference"},
    )
    assert spaced.status_code == 200, spaced.text
    payload = spaced.json()
    assert payload["feature_count"] != 0, "space-delimited BED was silently dropped again"
    assert payload["feature_count"] == 3

    info = client.get(f"/api/v1/genomes/{genome_id}").json()
    assert info["has_bed"] is True
    assert info["annotation_feature_counts"]["bed"] == 3


def test_zero_feature_annotation_is_an_explicit_failure_not_200(client):
    """An unknown suffix skips upload validation, so the parser must fail itself.

    This is the "禁止静默吞" half of R2-1: the endpoint must never answer 200
    with an empty store when the input had feature rows but none parsed.
    """
    sequence = _unique_sequence()
    response = client.post(
        "/api/v1/genomes/from-sequence",
        json={"name": "f4-zero-feature", "sequence": sequence},
    )
    assert response.status_code == 200, response.text
    genome_id = response.json()["genome_id"]
    annotations_url = f"/api/v1/genomes/{genome_id}/annotations"
    info_url = f"/api/v1/genomes/{genome_id}"
    before = client.get(info_url).json()
    assert before.get("has_gff") is not True

    # 9 tab columns but an attribute token (``broken``) that is neither GFF3 nor GFF2.
    bad_gff = b"##gff-version 3\nchr1\tsrc\tgene\t1\t10\t.\t+\t.\tID=g1;broken\n"
    rejected = client.post(
        annotations_url,
        files={"file": ("refseq.txt", bad_gff, "text/plain")},
        data={"annotation_type": "auto"},
    )

    assert rejected.status_code == 422, rejected.text
    assert "none could be parsed" in rejected.text
    # A rejected annotation must leave the existing store and metadata untouched.
    after = client.get(info_url).json()
    assert after.get("has_gff") is not True
    assert after.get("annotation_feature_counts", {}).get("gff", 0) == 0


def test_parse_gtf_keeps_semicolon_inside_quotes(tmp_path):
    gtf = tmp_path / "refseq.gtf"
    gtf.write_text(
        "chr1\tRefSeq\texon\t1\t10\t.\t+\t.\t"
        'gene_id "g1"; transcript_id "t1"; note "alpha; beta"; exon_number 1\n',
        encoding="utf-8",
    )

    features = list(parse_gtf(gtf))

    assert len(features) == 1
    assert features[0]["attributes"] == {
        "gene_id": "g1",
        "transcript_id": "t1",
        "note": "alpha; beta",
        "exon_number": "1",
    }


def test_parse_gtf_handles_backslash_escapes(tmp_path):
    # GTF2.2 separates key and value with a space; \" and \\ escapes inside the
    # quoted value are decoded.  (A Tab between key and value is a 10th column
    # and is rejected; see ``test_gtf_tab_between_key_and_value_is_rejected``.)
    gtf = tmp_path / "escaped.gtf"
    gtf.write_text(
        'chr1\tsrc\tgene\t1\t10\t.\t+\t.\t'
        'gene_id "g1"; note "a \\"quoted\\" and \\\\ slash; semi"\n',
        encoding="utf-8",
    )

    features = list(parse_gtf(gtf))

    assert features[0]["attributes"]["gene_id"] == "g1"
    assert features[0]["attributes"]["note"] == 'a "quoted" and \\ slash; semi'


def test_gtf_validator_accepts_real_refseq_and_ucsc_shapes():
    refseq = (
        b"chr1\tRefSeq\texon\t1\t10\t.\t+\t.\t"
        b'gene_id "g1"; transcript_id "t1"; '
        b'note "UGA stop codon recoded as selenocysteine; The RefSeq protein"\n'
    )
    result = _validate_claimed_stream(io.BytesIO(refseq), "refseq.gtf", "text/plain", "gtf")
    assert result["records"] == 1

    ucsc = b'chr1\tsrc\texon\t1\t10\t.\t+\t.\tgene_id "g1"; exon_number 1\n'
    assert _validate_claimed_stream(io.BytesIO(ucsc), "ucsc.gtf", "text/plain", "gtf")["records"] == 1


def test_gtf_tab_between_key_and_value_is_rejected(tmp_path):
    """GTF2.2 separates key and value with a space; a Tab is a phantom 10th column.

    F14 restored this rejection (F4 had accepted it).  Empirically verified
    against real files first: NCBI RefSeq yeast GTF (38,252 data rows) and the
    GENCODE v47 human GTF prefix (135,770 data rows) contain zero
    ``key<TAB>"value"`` pairs, so no real GTF is harmed.
    """
    payload = b'chr1\tsrc\tgene\t1\t10\t.\t+\t.\tgene_id\t"g1"\n'
    with pytest.raises(ValidationError) as excinfo:
        _validate_claimed_stream(io.BytesIO(payload), "tab.gtf", "text/plain", "gtf")
    assert "exactly 9 tab-separated columns" in str(excinfo.value)

    # The parser must agree with the validator: the row is dropped loudly.
    gtf = tmp_path / "tab.gtf"
    gtf.write_bytes(payload)
    with pytest.raises(ValidationError):
        list(parse_gtf(gtf))


def test_gff3_bare_tab_in_attribute_column_is_rejected(tmp_path):
    """GFF3 v1.26 requires a literal Tab inside column 9 to be written ``%09``.

    F14 restored this rejection (F4 had merged the Tab into the attribute
    value, i.e. silently mis-parsed it).  Real-file scan before deciding:
    maize NAM5 GFF3 (1,143,803 data rows), the maize TE GFF3 (1,776,802),
    NCBI RefSeq yeast GFF3 (27,135) and Ensembl yeast chromosome I (504) all
    have zero rows whose Tab-separated column count differs from nine.
    """
    payload = b"##gff-version 3\nchr1\tsrc\tgene\t1\t10\t.\t+\t.\tID=g1\tNote=x\n"
    with pytest.raises(ValidationError) as excinfo:
        _validate_claimed_stream(io.BytesIO(payload), "tab.gff3", "text/plain", "gff3")
    assert "exactly 9 tab-separated columns" in str(excinfo.value)

    gff3 = tmp_path / "tab.gff3"
    gff3.write_bytes(payload)
    with pytest.raises(ValidationError):
        list(parse_gff3(gff3))


def test_gff3_space_around_equals_is_rejected():
    """GFF3 attributes are ``tag=value`` with no whitespace around ``=``.

    F14 restored this rejection (F4 had stripped the key).  Real-file scan:
    zero occurrences of ``tag = value`` across 2.9M maize GFF3 rows plus the
    RefSeq/Ensembl GFF3 samples.
    """
    payload = b"##gff-version 3\nchr1\tsrc\tgene\t1\t10\t.\t+\t.\tID = g1\n"
    with pytest.raises(ValidationError) as excinfo:
        _validate_claimed_stream(io.BytesIO(payload), "spaced.gff3", "text/plain", "gff3")
    message = str(excinfo.value)
    assert "column 9" in message
    assert "ID = g1" in message


def test_gff3_attribute_grammar_matches_the_spec_and_the_parser(tmp_path):
    # GFF3 v1.26 requires ';' inside a value to be %3B and says values should
    # not be quoted, so rejecting Note="alpha; beta" is spec-correct (V5
    # explicitly refuted the "GFF3 rejection is a defect" half of R2-2).
    accepted = b"##gff-version 3\nchr1\tsrc\tgene\t1\t10\t.\t+\t.\tID=g1;Note=alpha%3Bbeta\n"
    assert _validate_claimed_stream(io.BytesIO(accepted), "g.gff3", "text/plain", "gff3")["records"] == 1
    gff3 = tmp_path / "accepted.gff3"
    gff3.write_bytes(accepted)
    assert list(parse_gff3(gff3))[0]["attributes"]["Note"] == "alpha%3Bbeta"

    rejected = b'##gff-version 3\nchr1\tsrc\tgene\t1\t10\t.\t+\t.\tID=g1;Note="alpha; beta"\n'
    with pytest.raises(ValidationError) as excinfo:
        _validate_claimed_stream(io.BytesIO(rejected), "g.gff3", "text/plain", "gff3")
    message = str(excinfo.value)
    # The 4xx must name the line and the attribute column, not just "invalid".
    assert "line 2" in message
    assert "column 9" in message


def test_bed_validator_reports_the_offending_column():
    with pytest.raises(ValidationError) as excinfo:
        _validate_bed_stream(io.BytesIO(b"chr1\tnot-a-number\t100\n"))
    message = str(excinfo.value)
    assert "line 1" in message
    assert "chromStart" in message
