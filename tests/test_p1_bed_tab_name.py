"""F14 failure-first regression tests: Tab-separated BED with a spacey ``name``.

F4 fixed the R2-1 defect (space-delimited BED passed the validator but
``parse_bed`` dropped every row) by making ``split_bed_columns`` split on *any*
whitespace.  That fixed the space-delimited case but regressed legal tab-
separated BED whose ``name`` field contains spaces:

    chr1\\t0\\t100\\tmy feature\\t500\\t+

GA4GH BED v1.0 allows spaces inside the ``name`` field "only if the field
separator is tab throughout the file"
(https://samtools.github.io/hts-specs/BEDv1.pdf) and UCSC accepts either Tab or
whitespace (https://genome.ucsc.edu/FAQ/FAQformat.html#format1).  Under the
unconditional split the line becomes seven fields, ``score`` reads ``feature``
and the upload is rejected with 422; bypassing the validator (the unknown-suffix
path) silently mis-aligns the row instead.

The fixed rule is per line: a line containing Tab is split on Tab only; a line
with no Tab falls back to any run of whitespace.
"""
from __future__ import annotations

import io
import uuid

import pytest

from primer3.web.errors import ValidationError
from primer3.web.genome.gff_parser import parse_bed
from primer3.web.storage.uploads import _validate_bed_stream, split_bed_columns

TAB_NAME4 = "chr1\t0\t100\tmy feature\n"
TAB_NAME5 = "chr1\t0\t100\tmy feature\t500\n"
TAB_NAME6 = "chr1\t0\t100\tmy feature\t500\t+\n"
TAB_NAME12 = "chr1\t0\t100\tmy feature\t0\t+\t0\t100\t0\t2\t20,30\t0,70\n"

# One tab-separated line and one space-separated line: the separator choice is
# per line, never per field.
MIXED_PER_LINE = TAB_NAME6 + "chr1 200 250 L1 300 -\n"


def _validate(payload: str) -> dict:
    return _validate_bed_stream(io.BytesIO(payload.encode()))


def _write(tmp_path, payload: str):
    path = tmp_path / "annotation.bed"
    path.write_text(payload, encoding="utf-8")
    return path


def _unique_sequence() -> str:
    bases = "".join("ACGT"[byte % 4] for byte in uuid.uuid4().bytes)
    return bases * 6


def test_tab_bed6_name_with_space_validates_instead_of_422():
    """The exact V8 regression: pre-fix this line is a 422 ('score' = 'feature')."""
    assert _validate(TAB_NAME6)["records"] == 1


def test_tab_bed6_name_with_space_parser_keeps_name_intact(tmp_path):
    features = list(parse_bed(_write(tmp_path, TAB_NAME6)))

    assert len(features) == 1
    feature = features[0]
    assert feature["feature_id"] == "my feature"
    assert feature["seqid"] == "chr1"
    assert feature["start"] == 1  # BED 0-based half-open -> internal 1-based
    assert feature["end"] == 100
    assert feature["score"] == "500"
    assert feature["strand"] == "+"


@pytest.mark.parametrize(
    ("payload", "columns"),
    [
        (TAB_NAME4, 4),
        (TAB_NAME5, 5),
        (TAB_NAME6, 6),
        (TAB_NAME12, 12),
    ],
    ids=["bed4", "bed5", "bed6", "bed12"],
)
def test_tab_bed_name_with_space_across_bed4_5_6_12(tmp_path, payload, columns):
    line = payload.rstrip("\n")
    assert len(split_bed_columns(line)) == columns

    assert _validate(payload)["records"] == 1
    feature = list(parse_bed(_write(tmp_path, payload)))[0]
    assert feature["feature_id"] == "my feature"
    assert feature["seqid"] == "chr1"
    assert feature["start"] == 1
    assert feature["end"] == 100


def test_tab_bed12_name_with_space_has_no_column_misalignment(tmp_path):
    """12 columns must stay 12: score/strand/block fields may not shift left."""
    assert len(split_bed_columns(TAB_NAME12.rstrip("\n"))) == 12

    feature = list(parse_bed(_write(tmp_path, TAB_NAME12)))[0]

    assert feature["feature_id"] == "my feature"
    assert feature["score"] == "0"
    assert feature["strand"] == "+"
    assert feature["attributes"] == {
        "thick_start": "0",
        "thick_end": "100",
        "block_count": "2",
        "block_sizes": "20,30",
        "block_starts": "0,70",
    }
    # The mis-aligned parse (name="my", score="feature") would put blockCount at
    # the wrong offset and fail here.
    assert feature["attributes"]["block_sizes"] == "20,30"


def test_validator_without_parser_never_silently_misaligns(tmp_path):
    """Validator bypassed (unknown suffix path): the parser must not shift fields.

    Pre-fix ``parse_bed`` returns name="my", score="feature", strand="." and
    drops the real score/strand, which is exactly the silent mis-alignment this
    fix removes.
    """
    feature = list(parse_bed(_write(tmp_path, TAB_NAME12)))[0]

    assert feature["feature_id"] == "my feature"
    assert feature["score"] == "0"
    assert feature["strand"] == "+"


def test_per_line_mixed_separators_are_decided_by_tab_presence(tmp_path):
    assert _validate(MIXED_PER_LINE)["records"] == 2

    features = list(parse_bed(_write(tmp_path, MIXED_PER_LINE)))

    assert [f["feature_id"] for f in features] == ["my feature", "L1"]
    assert [f["score"] for f in features] == ["500", "300"]
    assert [f["strand"] for f in features] == ["+", "-"]


def test_intra_line_mixed_separators_are_rejected_not_guessed():
    """A Tab makes the line tab-separated, so '0 100' is one bad column.

    This is the deliberate cost of per-line separator detection: guessing
    whitespace inside a tab-separated line is what produced the 422/mis-align
    regression, so an ambiguous line is rejected instead.
    """
    with pytest.raises(ValidationError) as excinfo:
        _validate("chr1\t0 100\tAluY\t500\t+\n")

    assert "chromStart" in str(excinfo.value)


def test_space_delimited_bed_is_not_regressed(tmp_path):
    """The F4 fix (R2-1) must stay fixed: no Tab anywhere -> whitespace split."""
    spaced = "chr1 0 100 AluY 500 +\nchr1 200 250 L1 300 -\nchr2 10 20 AluSx 0 -\n"

    assert _validate(spaced)["records"] == 3
    assert len(list(parse_bed(_write(tmp_path, spaced)))) == 3


def test_tab_bed_with_space_name_upload_is_200_with_intact_name(client):
    """End-to-end: the 422 regression plus the name round-trip through the API."""
    sequence = _unique_sequence()
    response = client.post(
        "/api/v1/genomes/from-sequence",
        json={"name": "f14-bed-tab-name", "sequence": sequence},
    )
    assert response.status_code == 200, response.text
    genome_id = response.json()["genome_id"]
    annotations_url = f"/api/v1/genomes/{genome_id}/annotations"

    uploaded = client.post(
        annotations_url,
        files={"file": ("tabbed.bed", TAB_NAME6.encode(), "text/plain")},
        data={"annotation_type": "bed", "annotation_role": "reference"},
    )
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["feature_count"] == 1

    features = client.get(
        f"/api/v1/genomes/{genome_id}/features",
        params={"seqid": "chr1", "track": "reference"},
    )
    assert features.status_code == 200, features.text
    items = features.json()["items"]
    assert [item["feature_id"] for item in items] == ["my feature"]
    assert items[0]["score"] == "500"
    assert items[0]["strand"] == "+"


def test_tab_bed12_with_space_name_upload_is_200(client):
    sequence = _unique_sequence()
    response = client.post(
        "/api/v1/genomes/from-sequence",
        json={"name": "f14-bed12-tab-name", "sequence": sequence},
    )
    assert response.status_code == 200, response.text
    genome_id = response.json()["genome_id"]

    uploaded = client.post(
        f"/api/v1/genomes/{genome_id}/annotations",
        files={"file": ("tabbed12.bed", TAB_NAME12.encode(), "text/plain")},
        data={"annotation_type": "bed", "annotation_role": "reference"},
    )

    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["feature_count"] == 1

    features = client.get(
        f"/api/v1/genomes/{genome_id}/features",
        params={"seqid": "chr1", "track": "reference"},
    ).json()["items"]
    assert features[0]["feature_id"] == "my feature"
    assert features[0]["attributes"]["block_count"] == "2"
