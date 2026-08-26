"""Biological-correctness and performance regressions for specificity checks.

These tests pin down that only correctly oriented, non-overlapping primer
pairs are counted as PCR products, and that the whole-genome BLAST amplicon
pairing stays linear and boundary-aware.
"""
from __future__ import annotations

from primer3.web.services.blast_service import BlastService
from primer3.web.services.specificity_service import SpecificityService


# ---------------------------------------------------------------------------
# local_check: primer-3'-end orientation / overlap
# ---------------------------------------------------------------------------
class TestLocalProductOrientation:
    def test_local_check_excludes_overlapping_primers(self):
        # The reverse-complement of the right primer (CCCC) also binds inside
        # the forward primer binding window, so the pair overlaps and is not a
        # genuine PCR product.
        template = "AAAACCCCCCGGGGTTTT"
        service = SpecificityService()
        result = service.local_check(template, [
            {"left_sequence": "CCCC", "right_sequence": "GGGG"},
        ])
        report = result["reports"][0]
        assert report["product_count"] == 0

    def test_local_check_counts_valid_non_overlapping_product(self):
        template = "AAAACCCCGGGGAAAATTTT"
        service = SpecificityService()
        result = service.local_check(template, [
            {"left_sequence": "CCCC", "right_sequence": "TTTT"},
        ])
        report = result["reports"][0]
        assert report["product_count"] == 1
        product = report["products"][0]
        # 5'-to-5' amplicon length for a 4 bp forward (l5=4) and a reverse
        # primer whose 5' end is at position 15: 15 - 4 + 1 = 12.
        assert product["left_start"] == 4
        assert product["right_start"] == 12
        assert product["product_size"] == 12


# ---------------------------------------------------------------------------
# BlastService._build_amplicons: orientation, grouping, and bounds
# ---------------------------------------------------------------------------
class TestBlastAmpliconOrientation:
    def test_valid_in_order_pair_produces_one_product(self):
        left = [{"seqid": "chr1", "start": 10, "end": 29, "strand": "+"}]
        right = [{"seqid": "chr1", "start": 50, "end": 69, "strand": "-"}]
        amplicons = BlastService._build_amplicons(left, right, max_amplicon=5000, site_limit=10)
        assert len(amplicons) == 1
        assert amplicons[0]["seqid"] == "chr1"
        assert amplicons[0]["length"] == 69 - 10 + 1
        assert amplicons[0]["start"] == 10
        assert amplicons[0]["end"] == 69

    def test_overlapping_pair_is_excluded(self):
        # Reverse primer 3' end (start=20) is inside the forward binding window
        # (10..29), so this is not a valid PCR product.
        left = [{"seqid": "chr1", "start": 10, "end": 29, "strand": "+"}]
        right = [{"seqid": "chr1", "start": 20, "end": 39, "strand": "-"}]
        assert BlastService._build_amplicons(left, right, max_amplicon=5000, site_limit=10) == []

    def test_inverted_pair_is_excluded(self):
        left = [{"seqid": "chr1", "start": 10, "end": 29, "strand": "+"}]
        right = [{"seqid": "chr1", "start": 1, "end": 20, "strand": "-"}]
        assert BlastService._build_amplicons(left, right, max_amplicon=5000, site_limit=10) == []

    def test_wrong_strand_and_seqid_are_ignored(self):
        left = [{"seqid": "chr1", "start": 10, "end": 29, "strand": "+"}]
        right = [
            {"seqid": "chr1", "start": 50, "end": 69, "strand": "+"},  # plus, not a reverse primer
            {"seqid": "chr2", "start": 50, "end": 69, "strand": "-"},  # different sequence
        ]
        assert BlastService._build_amplicons(left, right, max_amplicon=5000, site_limit=10) == []

    def test_max_amplicon_bound_trim(self):
        left = [{"seqid": "chr1", "start": 10, "end": 29, "strand": "+"}]
        right = [{"seqid": "chr1", "start": 50, "end": 69, "strand": "-"}]
        # product length 60 > 40, so it must be dropped.
        assert BlastService._build_amplicons(left, right, max_amplicon=40, site_limit=10) == []

    def test_groups_across_sequences(self):
        left = [
            {"seqid": "chr1", "start": 10, "end": 29, "strand": "+"},
            {"seqid": "chr2", "start": 10, "end": 29, "strand": "+"},
        ]
        right = [
            {"seqid": "chr1", "start": 50, "end": 69, "strand": "-"},
            {"seqid": "chr2", "start": 50, "end": 69, "strand": "-"},
        ]
        amplicons = BlastService._build_amplicons(left, right, max_amplicon=5000, site_limit=10)
        assert len(amplicons) == 2
        assert {a["seqid"] for a in amplicons} == {"chr1", "chr2"}

    def test_mixed_overlap_and_valid_keeps_only_in_order(self):
        # The first reverse hit overlaps the forward primer, the second is a
        # valid downstream product; only the in-order one should be kept.
        left = [{"seqid": "chr1", "start": 10, "end": 29, "strand": "+"}]
        right = [
            {"seqid": "chr1", "start": 20, "end": 39, "strand": "-"},
            {"seqid": "chr1", "start": 50, "end": 69, "strand": "-"},
        ]
        amplicons = BlastService._build_amplicons(left, right, max_amplicon=5000, site_limit=10)
        assert len(amplicons) == 1
        assert amplicons[0]["start"] == 10
        assert amplicons[0]["end"] == 69

    def test_site_limit_caps_products(self):
        left = [
            {"seqid": "chr1", "start": 10, "end": 29, "strand": "+"},
            {"seqid": "chr1", "start": 40, "end": 59, "strand": "+"},
        ]
        right = [
            {"seqid": "chr1", "start": 50, "end": 69, "strand": "-"},
            {"seqid": "chr1", "start": 80, "end": 99, "strand": "-"},
        ]
        amplicons = BlastService._build_amplicons(left, right, max_amplicon=5000, site_limit=1)
        assert len(amplicons) == 1
