import json

import pytest

from primer3.web.errors import ValidationError
from primer3.web.services.bowtie_service import BowtieService, _safe_sequence


def hit(seqid, start, end, strand, mismatches=0):
    return {
        "seqid": seqid,
        "start": start,
        "end": end,
        "strand": strand,
        "mismatches": mismatches,
        "three_prime_mismatch": False,
    }


def test_bowtie_rejects_unsupported_primer_characters():
    with pytest.raises(ValidationError, match="unsupported"):
        _safe_sequence("ACGTACGTX", "left primer")


def test_primer_score_table_and_three_prime_penalty():
    primer = "A" * 20
    assert [
        BowtieService._score_primer(primer, [hit("chr1", i * 30, i * 30 + 20, "+", i)])['score']
        for i in range(4)
    ] == [100.0, 80.0, 55.0, 25.0]

    terminal = hit("chr1", 0, 20, "+", 1)
    terminal["three_prime_mismatch"] = True
    assert BowtieService._score_primer(primer, [terminal])["score"] == 70.0


def test_primer_score_caps_additional_best_stratum_penalty():
    hits = [hit("chr1", index * 30, index * 30 + 20, "+", 0) for index in range(10)]
    scored = BowtieService._score_primer("A" * 20, hits)
    assert scored["best_hit_count"] == 10
    assert scored["multiplicity_penalty"] == 30.0
    assert scored["score"] == 70.0


def test_amplicon_uses_product_span_threshold_inclusive():
    left = [hit("chr1", 0, 20, "+")]
    right_at_threshold = [hit("chr1", 9_980, 10_000, "-")]
    right_over_threshold = [hit("chr1", 10_000, 10_020, "-")]
    at = BowtieService._build_amplicons(left, right_at_threshold, 100, 80, 10)[0]
    over = BowtieService._build_amplicons(left, right_over_threshold, 100, 80, 10)[0]
    assert at["distance"] == 10_000 - 0 + 1
    assert at["divisor"] == 4.0
    assert over["divisor"] == 4.0


def test_amplicon_exact_10000_product_span_uses_divisor_two():
    left = [hit("chr1", 0, 20, "+")]
    right = [hit("chr1", 9_979, 9_999, "-")]
    amplicon = BowtieService._build_amplicons(left, right, 100, 80, 10)[0]
    assert amplicon["distance"] == 10_000
    assert amplicon["divisor"] == 2.0
    assert amplicon["score"] == 90.0


def test_reverse_hit_annotation_compares_in_primer_orientation():
    hit_data = hit("chr1", 10, 14, "-")
    BowtieService._annotate_hit(hit_data, "AAGC", "GCTT")
    assert hit_data["mismatches"] == 0
    assert hit_data["mismatch_positions"] == []
    assert hit_data["three_prime_seed_length"] == 4
    assert hit_data["three_prime_seed_exact"] is True
    assert hit_data["seq"] == "GCTT"


def test_amplicon_reports_on_target_and_off_target_evidence_without_changing_score():
    left = [hit("chr1", 100, 120, "+"), hit("chr1", 500, 520, "+")]
    right = [hit("chr1", 180, 200, "-"), hit("chr1", 580, 600, "-")]
    amplicons = BowtieService._build_amplicons(
        left,
        right,
        100,
        100,
        10,
        expected={"seqid": "chr1", "left_start": 100, "right_end": 200, "size": 101},
    )
    assert amplicons[0]["target_class"] == "on_target"
    assert amplicons[0]["on_target"] is True
    assert amplicons[0]["size_matches_expected"] is True
    assert amplicons[1]["target_class"] == "off_target"
    assert amplicons[1]["on_target"] is False
    assert amplicons[0]["score"] == 100.0


def test_sam_parser_keeps_only_full_length_mapped_reads():
    sam = "\n".join([
        "@HD\tVN:1.0\tSO:unsorted",
        "q1\t0\tchr1\t11\t255\t4M\t*\t0\t0\tAAGC\tIIII\tNM:i:1",
        "q1\t4\t*\t0\t0\t*\t*\t0\t0\t*\t*",
        "q1\t0\tchr1\t20\t255\t3M\t*\t0\t0\tAAGC\tIIII\tNM:i:0",
    ])
    parsed = BowtieService._parse_sam(sam, {"q1": 4}, 100)
    assert len(parsed["q1"]) == 1
    assert parsed["q1"][0]["start"] == 10
    assert parsed["q1"][0]["end"] == 14


def test_index_ready_accepts_large_ebwtl_sidecars(tmp_path):
    prefix = tmp_path / "genome"
    manifest = tmp_path / "manifest.json"
    source = {"size": 12, "mtime_ns": 34}
    manifest.write_text(json.dumps({"source": source}), encoding="utf-8")
    for suffix in ("1", "2", "3", "4", "rev.1", "rev.2"):
        (tmp_path / f"genome.{suffix}.ebwtl").write_bytes(b"index")

    assert BowtieService._index_ready(tmp_path, prefix, manifest, source) is True
