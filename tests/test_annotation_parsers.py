from __future__ import annotations

from primer3.web.genome.bed_parser import parse_bed
from primer3.web.genome.gff_parser import parse_annotation_file


def test_parse_bed_converts_half_open_coordinates_once(tmp_path):
    bed = tmp_path / "features.bed"
    bed.write_text(
        "track name=genes\n"
        "browser position chr1:1-20\n"
        "chr1\t0\t10\tfirst\t500\t+\n"
        "chr1\t10\t20\tsecond\t0\t-\n",
        encoding="utf-8",
    )

    features = list(parse_bed(bed))

    assert [(feature["feature_id"], feature["start"], feature["end"], feature["strand"]) for feature in features] == [
        ("first", 1, 10, "+"),
        ("second", 11, 20, "-"),
    ]
    assert [feature["end"] - feature["start"] + 1 for feature in features] == [10, 10]


def test_annotation_dispatch_preserves_bed_coordinate_contract(tmp_path):
    bed = tmp_path / "one_feature.bed"
    bed.write_text("chr7\t99\t101\tfeature-7\n", encoding="utf-8")

    features = parse_annotation_file(bed)

    assert features == [{
        "feature_id": "feature-7",
        "seqid": "chr7",
        "source": "bed",
        "type": "bed_feature",
        "start": 100,
        "end": 101,
        "score": "0",
        "strand": ".",
        "phase": None,
        "attributes": {},
    }]
