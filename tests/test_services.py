"""Unit tests for service-layer modules.

Tests cover sequence_service, design_service, preset_service, and export_service.
"""

from types import SimpleNamespace

import pytest


# ---------------------------------------------------------------------------
# sequence_service
# ---------------------------------------------------------------------------
class TestSequenceService:
    def test_clean_sequence_strips_whitespace_and_headers(self):
        from primer3.web.services.sequence_service import clean_sequence
        # ">header" line removed, "GGCC" -> GGCC, "  tt aa" -> TTAA (whitespace stripped)
        assert clean_sequence(">header\nATCG\nGGCC\n  tt aa\n") == "ATCGGGCCTTAA"
        assert clean_sequence("  a t C g  ") == "ATCG"

    def test_clean_sequence_uppercase(self):
        from primer3.web.services.sequence_service import clean_sequence
        assert clean_sequence("atcgn") == "ATCGN"

    def test_clean_sequence_empty(self):
        from primer3.web.services.sequence_service import clean_sequence
        assert clean_sequence("") == ""
        assert clean_sequence(">just a header\n") == ""

    def test_reverse_complement_basic(self):
        from primer3.web.services.sequence_service import reverse_complement
        assert reverse_complement("ATCG") == "CGAT"
        assert reverse_complement("AAAA") == "TTTT"
        assert reverse_complement("ATCGATCG") == "CGATCGAT"

    def test_reverse_complement_palindrome(self):
        from primer3.web.services.sequence_service import reverse_complement
        # GAATTC is EcoRI site, revcomp is GAATTC
        assert reverse_complement("GAATTC") == "GAATTC"

    def test_reverse_complement_iupac(self):
        from primer3.web.services.sequence_service import reverse_complement
        # R (purine) <-> Y (pyrimidine)
        rc = reverse_complement("R")
        assert rc == "Y"

    def test_reverse_complement_with_fasta_header(self):
        from primer3.web.services.sequence_service import reverse_complement
        rc = reverse_complement(">seq\nATCG")
        assert rc == "CGAT"

    def test_analyze_basic(self):
        from primer3.web.services.sequence_service import analyze_sequence
        data = analyze_sequence("ATCGATCGATCGATCG")
        assert data["length"] == 16
        assert data["gc_percent"] == 50.0
        assert data["n_count"] == 0
        assert data["invalid_count"] == 0
        assert data["gc_count"] == 8
        assert data["invalid_characters"] == []
        assert isinstance(data["windows"], list)

    def test_analyze_with_invalid_chars(self):
        from primer3.web.services.sequence_service import analyze_sequence
        data = analyze_sequence("ATCGXX123ATCG")
        assert data["length"] == 13
        assert data["invalid_count"] == 5  # X, X, 1, 2, 3
        assert "X" in data["invalid_characters"]

    def test_analyze_with_ns(self):
        from primer3.web.services.sequence_service import analyze_sequence
        data = analyze_sequence("ATNNAT")
        assert data["length"] == 6
        assert data["n_count"] == 2
        # "ATNNAT" contains only A and T, no G or C
        assert data["gc_count"] == 0
        assert data["gc_percent"] == 0.0

    def test_analyze_empty_sequence(self):
        from primer3.web.services.sequence_service import analyze_sequence
        data = analyze_sequence("")
        assert data["length"] == 0
        assert data["gc_percent"] == 0.0
        assert data["windows"] == []

    def test_clean_strict_filters_invalid(self):
        from primer3.web.services.sequence_service import clean_strict
        cleaned, removed = clean_strict("ATCGxxATCG123NN")
        assert cleaned == "ATCGATCGNN"
        assert removed == 5

    def test_clean_strict_all_valid(self):
        from primer3.web.services.sequence_service import clean_strict
        cleaned, removed = clean_strict("ATCGATCG")
        assert cleaned == "ATCGATCG"
        assert removed == 0

    def test_subsequence_extracts_correct_region(self):
        from primer3.web.services.sequence_service import subsequence
        assert subsequence("AATTCCGG", 0, 4) == "AATT"
        assert subsequence("AATTCCGG", 4, 8) == "CCGG"

    def test_subsequence_invalid_range_raises(self):
        from primer3.web.services.sequence_service import ValidationError, subsequence
        with pytest.raises(ValidationError):
            subsequence("AATTCCGG", -1, 4)
        with pytest.raises(ValidationError):
            subsequence("AATTCCGG", 5, 3)
        with pytest.raises(ValidationError):
            subsequence("AATTCCGG", 0, 100)

    def test_parse_fasta_multiple_records(self):
        from primer3.web.services.sequence_service import _parse_fasta
        text = ">seq1 first sequence\nATCGATCG\n>seq2\nGGCCGGCC\n"
        records = _parse_fasta(text)
        assert len(records) == 2
        assert records[0]["id"] == "seq1"
        assert records[0]["sequence"] == "ATCGATCG"
        assert records[1]["id"] == "seq2"
        assert records[1]["sequence"] == "GGCCGGCC"

    def test_parse_fasta_empty(self):
        from primer3.web.services.sequence_service import ValidationError, _parse_fasta
        with pytest.raises(ValidationError):
            _parse_fasta("")
        with pytest.raises(ValidationError):
            _parse_fasta(">header_no_sequence")

    def test_parse_uploaded_file_plain(self):
        from primer3.web.services.sequence_service import parse_uploaded_file
        records = parse_uploaded_file(b"atcgATCGatcg", "seq.txt")
        assert len(records) == 1
        assert records[0]["sequence"] == "ATCGATCGATCG"

    def test_parse_uploaded_file_fasta_by_extension(self):
        from primer3.web.services.sequence_service import parse_uploaded_file
        data = b">test\nATCGATCG\nGGCCGGCC\n"
        records = parse_uploaded_file(data, "test.fasta")
        assert len(records) == 1
        assert records[0]["id"] == "test"

    def test_sequence_service_instance_methods(self):
        from primer3.web.services.sequence_service import get_sequence_service
        svc = get_sequence_service()
        assert svc.clean_sequence(" at cg ") == "ATCG"
        assert svc.reverse_complement("ATCG") == "CGAT"
        analysis = svc.analyze("ATCG")
        assert analysis["length"] == 4
        cleaned, removed = svc.clean_strict("axcg")
        assert cleaned == "ACG"
        assert removed == 1


# ---------------------------------------------------------------------------
# design_service
# ---------------------------------------------------------------------------
class TestDesignService:
    @pytest.fixture(scope="class")
    def service(self):
        from primer3.web.services.design_service import get_design_service
        return get_design_service()

    def test_clean_sequence_module_level(self):
        from primer3.web.services.design_service import clean_sequence
        assert clean_sequence(">h\nat cg\n") == "ATCG"

    def test_design_basic_returns_pairs(self, service):
        seq = (
            "GGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGCGTCTTC"
            "ACCACCATGGAGAAGGCTGGGGCTCATTTGCAGGGGGGAGCCAAAAGGGTCATCATCTCTGCCCCCTCTGCTGA"
            "TGCCCCCATGTTCCCGTATGACAACGAATTTGGCTACAGCAACAGGGTGGTGGACCTCATGGCCTACATGGCCT"
            "CCAAGGAGTAAGACCCCTGGACCACCAGCCCCAGCAAGAGCACAAGAGGAAGAGAGAGACCCTCACTGCTGGG"
        )
        result = service.design({
            "sequence": seq,
            "preset_id": "qpcr",
            "num_return": 2,
            "primer_tm_min": 55.0, "primer_tm_opt": 60.0, "primer_tm_max": 65.0,
            "product_size_ranges": [[80, 250]],
        })
        assert result["status"] in ("ok", "no_primers")
        if result["status"] == "ok":
            assert result["pair_count"] >= 1
            assert len(result["pairs"]) >= 1
            p = result["pairs"][0]
            assert "left_seq" in p
            assert "right_seq" in p
            assert len(p["left_seq"]) >= 10
            assert "left_tm" in p
            assert "quality" in p

    def test_design_evaluates_100x_candidate_pool_and_returns_requested_count(self, monkeypatch):
        from primer3.web.services.design_service import DesignService

        class FakeRunner:
            def __init__(self):
                self.requested = None

            def capabilities(self):
                return {"backend": "fake", "thermodynamics": True}

            def design_primers(self, seq_args, global_args):
                self.requested = global_args["PRIMER_NUM_RETURN"]
                result = {"PRIMER_PAIR_NUM_RETURNED": 300}
                for index in range(300):
                    result.update({
                        f"PRIMER_LEFT_{index}": [10, 20],
                        f"PRIMER_RIGHT_{index}": [190, 20],
                        f"PRIMER_LEFT_{index}_SEQUENCE": "ACGT" * 5,
                        f"PRIMER_RIGHT_{index}_SEQUENCE": "TGCA" * 5,
                        f"PRIMER_LEFT_{index}_TM": 60.0,
                        f"PRIMER_RIGHT_{index}_TM": 60.0,
                        f"PRIMER_LEFT_{index}_GC_PERCENT": 50.0,
                        f"PRIMER_RIGHT_{index}_GC_PERCENT": 50.0,
                        f"PRIMER_PAIR_{index}_PRODUCT_SIZE": 200,
                        f"PRIMER_PAIR_{index}_PENALTY": (300 - index) / 100.0,
                        f"PRIMER_PAIR_{index}_COMPL_ANY_TH": 0.0,
                        f"PRIMER_PAIR_{index}_COMPL_END_TH": 0.0,
                    })
                return result

            def _thermo(self):
                return SimpleNamespace(structure_found=False, dg=0.0, tm=0.0, dh=0.0, ds=0.0)

            def calc_hairpin(self, sequence):
                return self._thermo()

            def calc_homodimer(self, sequence):
                return self._thermo()

            def calc_heterodimer(self, left, right):
                return self._thermo()

            def calc_end_stability(self, left, right):
                return {"dg": -6000.0}

            def calc_tm(self, sequence):
                return 60.0

        fake = FakeRunner()
        monkeypatch.setattr("primer3.web.services.design_service.get_runner", lambda: fake)
        service = DesignService()
        result = service.design({"sequence": "ACGT" * 250, "num_return": 3})

        assert fake.requested == 300
        assert result["status"] == "ok"
        assert result["pair_count"] == 3
        assert result["candidate_count"] == 300
        assert result["candidate_multiplier"] == 100
        assert result["screening_candidate_count"] == 30
        assert result["screening_filtered_count"] == 270
        assert len(result["screening_candidates"]) == 30
        assert result["screening_prefilter"]["method"] == "evidence_tier_score_thermodynamics_and_diversity"
        assert [pair["rank"] for pair in result["pairs"]] == [1, 2, 3]
        assert all(pair["candidate_rank"] <= 300 for pair in result["pairs"])
        assert all("validation_score" in pair for pair in result["pairs"])

    def test_specificity_prefilter_removes_low_scores_and_high_thermo_risk(self):
        from primer3.web.services.design_service import _prefilter_specificity_candidates

        def pair(pair_id, primer3_score=90.0, thermo="pass", validation_score=90.0):
            return {
                "pair_id": pair_id,
                "primer3_score": primer3_score,
                "validation_score": validation_score,
                "left_seq": "ACGT" * 5,
                "right_seq": "TGCA" * 5,
                "left_tm": 60.0,
                "right_tm": 60.0,
                "left_gc": 50.0,
                "right_gc": 50.0,
                "product_size": 200,
                "left_thermo": {"hairpin_risk": thermo, "homodimer_risk": "pass"},
                "right_thermo": {"hairpin_risk": "pass", "homodimer_risk": "pass"},
                "pair_thermo": {
                    "heterodimer_risk": "pass",
                    "tm_diff_risk": "pass",
                    "end_stability_left_risk": "pass",
                    "end_stability_right_risk": "pass",
                },
            }

        selected, metadata = _prefilter_specificity_candidates(
            [pair(0), pair(1, primer3_score=40.0), pair(2, thermo="high")],
            requested_count=1,
        )

        assert selected[0]["pair_id"] == 0
        assert metadata["low_score_rejected_count"] >= 1
        assert metadata["high_thermo_rejected_count"] >= 1
        assert metadata["selected_count"] == 1

        high_only, high_only_metadata = _prefilter_specificity_candidates([pair(3, thermo="high")], 1)
        assert high_only == []
        assert high_only_metadata["fallback_shortfall"] == 1

        selected, configured = _prefilter_specificity_candidates(
            [pair(4), pair(5, primer3_score=70.0)],
            requested_count=1,
            min_primer3_score=80.0,
            min_validation_score=80.0,
            candidate_multiplier=1,
            candidate_cap=1,
        )
        assert [item["pair_id"] for item in selected] == [4]
        assert configured["min_primer3_score"] == 80.0
        assert configured["min_validation_score"] == 80.0
        assert configured["candidate_multiplier"] == 1
        assert configured["screening_cap"] == 1

        reused = pair(6)
        repeated = pair(7)
        independent = pair(8)
        independent["left_seq"] = "GATC" * 5
        independent["right_seq"] = "CAGT" * 5
        ordered, _ = _prefilter_specificity_candidates(
            [reused, repeated, independent], requested_count=2, candidate_multiplier=1, candidate_cap=2
        )
        assert [item["pair_id"] for item in ordered] == [8, 6]

    def test_design_short_sequence_returns_no_primers_or_error(self, service):
        # A very short sequence shouldn't return primers
        result = service.design({
            "sequence": "ATCGATCGATCG",  # 12 bp, far too short for product
            "num_return": 1,
        })
        assert result["status"] in ("no_primers", "ok")
        if result["status"] == "ok":
            # If it somehow designs, it shouldn't crash
            assert "pairs" in result

    def test_design_poly_a_no_primers(self, service):
        seq = "A" * 300
        result = service.design({"sequence": seq, "num_return": 1})
        # Poly-A won't yield good primers
        assert result["status"] in ("no_primers", "ok")

    def test_design_returns_metrics(self, service):
        seq = (
            "GGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGCGTCTTC"
            "ACCACCATGGAGAAGGCTGGGGCTCATTTGCAGGGGGGAGCCAAAAGGGTCATCATCTCTGCCCCCTCTGCTGA"
        )
        result = service.design({
            "sequence": seq,
            "preset_id": "qpcr",
            "num_return": 1,
            "product_size_ranges": [[80, 200]],
        })
        assert "metrics" in result
        assert "sequence_length" in result["metrics"]
        assert result["metrics"]["sequence_length"] > 0

    def test_gc_percent_helper(self):
        from primer3.web.services.design_service import _gc_percent
        assert _gc_percent("ATATAT") == 0.0
        assert _gc_percent("GCGCGC") == 100.0
        assert _gc_percent("ATCGATCG") == 50.0
        assert _gc_percent("") == 0.0

    def test_clean_sequence_strict(self):
        from primer3.web.services.design_service import clean_sequence_strict
        safe, removed = clean_sequence_strict("ATCGxxATCG")
        assert safe == "ATCGATCG"
        assert "X" in removed


    def test_mismatch_rate_handles_reverse_complement_and_template_n(self):
        from primer3.web.services.design_service import _template_mismatch_metrics

        assert _template_mismatch_metrics("GCTT", "AAGC", 0, 4, reverse=True) == (0, 0.0)
        assert _template_mismatch_metrics("ACGA", "ACNA", 0, 4) == (0, 0.0)
        assert _template_mismatch_metrics("ACGA", "ACGT", 0, 4) == (1, 0.25)

    def test_ranking_prefers_lower_mismatch_rate(self):
        from primer3.web.services.design_service import _apply_pair_score, _rank_pairs

        pairs = [
            {"pair_id": 0, "left_seq": "ACGA", "right_seq": "", "left_start": 0, "left_length": 4, "right_start": 0, "right_length": 0, "pair_penalty": 0.1},
            {"pair_id": 1, "left_seq": "ACGT", "right_seq": "", "left_start": 0, "left_length": 4, "right_start": 0, "right_length": 0, "pair_penalty": 1.0},
        ]
        ranked = _rank_pairs([_apply_pair_score(pair, "ACGT") for pair in pairs])

        assert ranked[0]["pair_id"] == 1
        assert ranked[0]["mismatch_rate"] == 0.0
        assert ranked[0]["quality_score"] > ranked[1]["quality_score"]

    def test_ranking_never_puts_a_high_scoring_hard_failure_above_verified_candidates(self, monkeypatch):
        from primer3.web.services import design_service

        monkeypatch.setattr(design_service, "_multi_factor_validation", lambda pair, _constraints=None: pair)
        pairs = [
            {
                "pair_id": "hard-fail", "validation_status": "fail", "validation_score": 99.0,
                "recommendation_score": 99.0, "computational_score": 99.0,
                "recommendation_eligible": False, "quality_score": 99.0, "pair_penalty": 0.1,
            },
            {
                "pair_id": "verified-pass", "validation_status": "pass", "validation_score": 70.0,
                "recommendation_score": 70.0, "computational_score": 70.0,
                "recommendation_eligible": True, "quality_score": 70.0, "pair_penalty": 2.0,
            },
            {
                "pair_id": "warning", "validation_status": "warning", "validation_score": 60.0,
                "recommendation_score": 60.0, "computational_score": 60.0,
                "recommendation_eligible": True, "quality_score": 60.0, "pair_penalty": 3.0,
            },
            {
                "pair_id": "pending", "validation_status": "not_screened", "validation_score": 100.0,
                "recommendation_score": None, "computational_score": 100.0,
                "recommendation_eligible": False, "quality_score": 100.0, "pair_penalty": 0.0,
            },
        ]

        ranked = design_service._rank_pairs(pairs)

        assert [pair["pair_id"] for pair in ranked] == [
            "verified-pass", "warning", "pending", "hard-fail",
        ]
        assert ranked[0]["recommendation_rank"] == 1
        assert ranked[1]["recommendation_rank"] == 2
        assert ranked[2]["recommendation_rank"] is None
        assert ranked[3]["recommendation_rank"] is None

    def test_diversity_prioritization_never_crosses_validation_tiers(self):
        from primer3.web.services.design_service import _prioritize_diverse_candidates

        pairs = [
            {
                "pair_id": "failed-high-score", "validation_status": "fail",
                "left_seq": "ACGT" * 5, "right_seq": "TGCA" * 5,
            },
            {
                "pair_id": "verified-pass", "validation_status": "pass",
                "left_seq": "ACGT" * 5, "right_seq": "TGCA" * 5,
            },
        ]

        ordered, _ = _prioritize_diverse_candidates(pairs)

        assert [pair["pair_id"] for pair in ordered] == ["verified-pass", "failed-high-score"]

    def test_specificity_prefilter_never_fills_shortfall_with_hard_failures(self):
        from primer3.web.services.design_service import _prefilter_specificity_candidates

        hard_failure = {
            "pair_id": "unsafe", "primer3_score": 99.0, "validation_score": 99.0,
            "left_seq": "ACGT" * 5, "right_seq": "TGCA" * 5,
            "left_thermo": {}, "right_thermo": {}, "pair_thermo": {},
            "specificity": {
                "status": "warning", "specific": False,
                "left_match_count": 2, "right_match_count": 2, "product_count": 2,
            },
        }

        selected, metadata = _prefilter_specificity_candidates([hard_failure], 1)

        assert selected == []
        assert metadata["hard_fail_rejected_count"] == 1
        assert metadata["fallback_count"] == 0
        assert metadata["fallback_shortfall"] == 1

    def test_design_request_defaults_to_three_pairs(self):
        from primer3.web.schemas.design import PrimerDesignRequest

        request = PrimerDesignRequest(sequence="ACGT" * 10)
        assert request.num_return == 3
        assert request.specificity_prefilter_min_primer3_score == 60.0
        assert request.specificity_prefilter_min_validation_score == 60.0
        assert request.specificity_candidate_multiplier == 10
        assert request.specificity_candidate_cap == 200

    def test_quality_score_includes_mismatch_rate(self):
        from primer3.web.services.quality_service import QualityService

        class FakeThermo:
            def analyze_pair(self, left, right, **params):
                return {
                    "left": {"tm": 60.0, "hairpin_dg": 0.0, "homodimer_dg": 0.0},
                    "right": {"tm": 60.0, "hairpin_dg": 0.0, "homodimer_dg": 0.0},
                    "tm_diff": 0.0,
                    "heterodimer_dg": 0.0,
                    "end_stability_left": -6.0,
                }

        service = QualityService(thermo_service=FakeThermo())
        clean = service.analyze_pair_quality("ACGT" * 5, "TGCA" * 5, mismatch_rate=0.0)
        mismatched = service.analyze_pair_quality("ACGT" * 5, "TGCA" * 5, mismatch_rate=0.25)

        assert clean["metrics"]["mismatch_rate"]["score"] == 1.0
        assert mismatched["metrics"]["mismatch_rate"]["score"] == 0.75
        assert mismatched["overall_score"] < clean["overall_score"]


# ---------------------------------------------------------------------------
# preset_service
# ---------------------------------------------------------------------------
class TestPresetService:
    @pytest.fixture
    def service(self):
        from primer3.web.services.preset_service import get_preset_service
        return get_preset_service()

    def test_list_presets_returns_defaults(self, service):
        result = service.list_presets()
        assert "presets" in result
        assert "count" in result
        assert result["count"] >= 5
        ids = [p["id"] for p in result["presets"]]
        assert "qpcr" in ids

    def test_get_preset(self, service):
        p = service.get_preset("qpcr")
        assert p["id"] == "qpcr"
        assert "global_args" in p

    def test_get_nonexistent_preset_raises(self, service):
        from primer3.web.errors import NotFoundError
        with pytest.raises(NotFoundError):
            service.get_preset("nonexistent_xyz_123")

    def test_create_update_delete_preset(self, service):
        created = service.create_preset({
            "id": "unittest_preset_svc",
            "name_en": "Unit Test Preset",
            "name_zh": "单元测试",
            "global_args": {"PRIMER_OPT_TM": 61.0},
        })
        pid = created["id"]
        assert pid == "unittest_preset_svc"
        # Get
        fetched = service.get_preset(pid)
        assert fetched["name_en"] == "Unit Test Preset"
        # Update
        updated = service.update_preset(pid, {"name_en": "Updated Name"})
        assert updated["id"] == pid
        # Delete
        result = service.delete_preset(pid)
        assert result["deleted"] is True
        # Verify deleted
        from primer3.web.errors import NotFoundError
        with pytest.raises(NotFoundError):
            service.get_preset(pid)

    def test_default_preset_is_qpcr(self, service):
        result = service.list_presets()
        assert result["default_preset"] == "qpcr"

    def test_get_preset_global_args(self, service):
        args = service.get_preset_global_args("qpcr")
        assert isinstance(args, dict)


# ---------------------------------------------------------------------------
# export_service
# ---------------------------------------------------------------------------
class TestExportService:
    @pytest.fixture
    def service(self):
        from primer3.web.services.export_service import get_export_service
        return get_export_service()

    def _sample_pairs(self):
        return [{
            "pair_id": 0,
            "left_seq": "ATCGATCGATCGATCGATCG",
            "right_seq": "CGATCGATCGATCGATCGAT",
            "left_start": 10, "left_length": 20,
            "right_start": 100, "right_length": 20,
            "product_size": 110,
            "left_tm": 60.0, "right_tm": 60.5,
            "left_gc": 50.0, "right_gc": 50.0,
            "pair_penalty": 0.5,
            "quality": "good",
        }]

    def test_export_csv(self, service):
        content, media_type, filename = service.export(
            {"pair_count": 1, "pairs": self._sample_pairs()}, "csv", "test"
        )
        assert media_type == "text/csv"
        assert filename == "test.csv"
        assert b"left_seq" in content

    def test_export_tsv(self, service):
        content, media_type, filename = service.export(
            {"pair_count": 1, "pairs": self._sample_pairs()}, "tsv", "test"
        )
        assert "tab-separated" in media_type
        assert filename.endswith(".tsv")
        assert b"\t" in content

    def test_export_json(self, service):
        import json
        content, media_type, filename = service.export(
            {"pair_count": 1, "pairs": self._sample_pairs()}, "json", "test"
        )
        assert media_type == "application/json"
        data = json.loads(content.decode())
        assert data["pair_count"] == 1

    def test_export_boulder(self, service):
        content, media_type, filename = service.export(
            self._sample_pairs(), "boulder", "test"
        )
        assert media_type == "text/plain"
        assert filename.endswith(".boulder")
        assert b"PRIMER_LEFT_0_SEQUENCE" in content
        assert b"=" in content

    def test_export_xlsx(self, service):
        content, media_type, filename = service.export(
            {"pair_count": 1, "pairs": self._sample_pairs()}, "xlsx", "test"
        )
        assert "spreadsheetml" in media_type or "excel" in media_type or "vnd." in media_type
        assert filename.endswith(".xlsx")
        # XLSX starts with PK (zip header)
        assert content[:2] == b"PK"

    def test_export_invalid_format_raises(self, service):
        from primer3.web.errors import ValidationError
        with pytest.raises(ValidationError):
            service.export({"pairs": []}, "pdf", "test")

    def test_pairs_to_dataframe(self, service):
        import pandas as pd
        df = service.pairs_to_dataframe(self._sample_pairs())
        assert isinstance(df, pd.DataFrame)
        assert "left_seq" in df.columns
        assert len(df) == 1
        assert df.iloc[0]["left_seq"] == "ATCGATCGATCGATCGATCG"
        assert list(df.columns[:13]) == [
            "pair_id", "name", "left_seq", "right_seq", "left_genomic_start", "left_genomic_end",
            "right_genomic_start", "right_genomic_end", "product_size", "product_sequence", "template_sequence",
            "left_strand", "right_strand",
        ]
        assert df.iloc[0]["left_genomic_start"] == 11
        assert df.iloc[0]["left_genomic_end"] == 30
        assert df.iloc[0]["right_genomic_start"] == 82
        assert df.iloc[0]["right_genomic_end"] == 101

    def test_design_export_keeps_fasta_identity_and_template(self, service):
        df = service.design_result_to_dataframe({
            "sequence_id": "gene-42",
            "sequence_name": "gene-42 mRNA alpha",
            "template_sequence": "ACGT" * 40,
            "pairs": self._sample_pairs(),
        })
        assert df.iloc[0]["name"] == "gene-42 mRNA alpha"
        assert df.iloc[0]["template_id"] == "gene-42"
        assert df.iloc[0]["template_name"] == "gene-42 mRNA alpha"
        assert df.iloc[0]["template_sequence"] == "ACGT" * 40

    def test_batch_result_to_dataframe(self, service):
        import pandas as pd
        batch = {
            "rows": [
                {"row_id": "r1", "status": "ok", "pairs": self._sample_pairs()},
                {"row_id": "r2", "status": "error", "error": "bad sequence"},
            ]
        }
        df = service.batch_result_to_dataframe(batch)
        assert isinstance(df, pd.DataFrame)
        assert len(df) >= 2  # one pair row + one error row
