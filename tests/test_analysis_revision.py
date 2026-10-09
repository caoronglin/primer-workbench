"""Regression coverage for evidence-rich thermo, quality, and specificity checks."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from primer3.web.genome import index_fasta, save_index
from primer3.web.schemas.thermo import ThermoRequest
from primer3.web.services.blast_service import BlastService
from primer3.web.services.quality_service import QualityService
from primer3.web.services.specificity_service import SpecificityService, _find_binding_sites
from primer3.web.services.thermo_service import ThermoService, _structure_severity, _thermo_to_dict


class CaptureThermoRunner:
    def __init__(self):
        self.calls = []

    def _record(self, operation, **kwargs):
        self.calls.append((operation, kwargs))

    def calc_tm(self, sequence, **kwargs):
        self._record("tm", **kwargs)
        return 60.0

    def calc_hairpin(self, sequence, **kwargs):
        self._record("hairpin", **kwargs)
        return SimpleNamespace(structure_found=False, tm=0.0, dg=0.0, dh=0.0, ds=0.0)

    def calc_homodimer(self, sequence, **kwargs):
        self._record("homodimer", **kwargs)
        return SimpleNamespace(structure_found=False, tm=0.0, dg=0.0, dh=0.0, ds=0.0)

    def calc_heterodimer(self, seq1, seq2, **kwargs):
        self._record("heterodimer", **kwargs)
        return SimpleNamespace(structure_found=False, tm=0.0, dg=0.0, dh=0.0, ds=0.0)

    def calc_end_stability(self, seq1, seq2, **kwargs):
        self._record("end_stability", **kwargs)
        # The second orientation is intentionally stronger, so a pair report
        # must not copy one directional value onto both primers.
        dg = -8000.0 if seq1.startswith("ACGT") else -4000.0
        return SimpleNamespace(structure_found=True, tm=50.0, dg=dg, dh=0.0, ds=0.0)


def test_thermo_defaults_and_metadata_forward_all_reaction_conditions(monkeypatch):
    runner = CaptureThermoRunner()
    monkeypatch.setattr("primer3.web.services.thermo_service.get_runner", lambda: runner)
    service = ThermoService(cache_size=4)
    service.clear_cache()

    result = service.analyze_single("ACGTGCACTGACGTCA", mv_conc=42, tm_method="breslauer", salt_correction_method="owczarzy")

    assert result["input_valid"] is True
    assert result["thermo_parameters"]["tm_model"] == "breslauer"
    assert result["thermo_parameters"]["salt_correction_method"] == "owczarzy"
    conditions = result["thermo_parameters"]["conditions"]
    assert conditions["mv_conc_mM"] == 42.0
    assert conditions["dv_conc_mM"] == 1.5
    assert conditions["dntp_conc_mM"] == 0.25
    assert conditions["dmso_factor"] == 0.6
    tm_call = next(kwargs for operation, kwargs in runner.calls if operation == "tm")
    assert tm_call["mv_conc"] == 42.0
    assert tm_call["dv_conc"] == 1.5
    assert tm_call["dntp_conc"] == 0.25
    assert tm_call["tm_method"] == "breslauer"
    assert tm_call["salt_corrections_method"] == "owczarzy"


def test_thermo_pair_reports_directional_end_stability(monkeypatch):
    runner = CaptureThermoRunner()
    monkeypatch.setattr("primer3.web.services.thermo_service.get_runner", lambda: runner)
    service = ThermoService(cache_size=4)
    service.clear_cache()

    result = service.analyze_pair("ACGTACGTACGT", "TGCATGCATGCA")

    assert result["end_stability_left"] == -8.0
    assert result["end_stability_right"] == -4.0
    assert result["end_stability_left_kcal_per_mol"] == 8.0
    assert result["end_stability_right_kcal_per_mol"] == 4.0
    assert result["end_stability_left_risk"] == "warning"
    assert result["end_stability_right_risk"] == "pass"
    assert result["end_stability_risk"] == "warning"
    orientations = [kwargs for operation, kwargs in runner.calls if operation == "end_stability"]
    assert len(orientations) == 2


@pytest.mark.parametrize(
    ("kind", "dg", "expected"),
    [("hairpin", -2.0, "warning"), ("homodimer", -5.0, "high"), ("heterodimer", -10.0, "high")],
)
def test_structure_severity_uses_type_specific_dg_cutoffs(kind, dg, expected):
    assert _structure_severity(kind, {"risk": "pass", "structure_found": True, "dg_kcal_per_mol": dg}) == expected


def test_product_tm_difference_warns_above_29c():
    result = ThermoService(cache_size=4).analyze_pair(
        "ACGTACGTACGTACGTACGT",
        "TGCATGCATGCATGCATGCA",
        product_sequence="GC" * 50,
    )
    assert result["product_tm"] is not None
    assert result["primer_product_tm_difference"] > 29
    assert result["primer_product_tm_difference_risk"] == "warning"


@pytest.mark.parametrize(
    ("tm", "dg", "primary", "supplementary"),
    [(43.0, -7000.0, "warning", "high"), (48.0, -1000.0, "high", "pass")],
)
def test_structure_risk_uses_tm_and_keeps_dg_as_supplementary(tm, dg, primary, supplementary):
    report = _thermo_to_dict(SimpleNamespace(structure_found=True, tm=tm, dg=dg, dh=0.0, ds=0.0))
    assert report["risk"] == primary
    assert report["tm_risk"] == primary
    assert report["dg_risk"] == supplementary


def test_thermo_rejects_ambiguous_bases_without_silent_inference(monkeypatch):
    service = ThermoService(cache_size=4)
    service.clear_cache()
    result = service.analyze_single("ACGTNACGT")
    assert result["input_valid"] is False
    assert result["tm"] is None
    assert result["ambiguous_bases"] == ["N"]
    assert result["invalid_characters"] == ["N"]


def test_thermo_request_has_correct_primer3_defaults_and_alias():
    request = ThermoRequest(sequence="ACGTACGT")
    assert request.dv_conc == 1.5
    assert request.dntp_conc == 0.25
    assert request.salt_corrections_method == "santalucia"
    alias_request = ThermoRequest(sequence="ACGTACGT", salt_correction_method="owczarzy")
    assert alias_request.salt_corrections_method == "owczarzy"


def test_reverse_strand_seed_positions_stay_in_primer_orientation():
    reverse_binding = "ATACGT"  # first template base creates a primer 3′ mismatch
    sites = _find_binding_sites(reverse_binding, "GTACGT", max_mismatches=1, strand="-")
    assert len(sites) == 1
    site = sites[0]
    assert site["mismatch_positions"] == [5]
    assert site["three_prime_seed_mismatches"] == 1
    assert site["three_prime_terminal_mismatch"] is True


def test_local_specificity_preserves_iupac_evidence_and_tm_provenance():
    class FakeThermo:
        def analyze_single(self, sequence):
            return {"tm": 61.25}

    service = SpecificityService(thermo_service=FakeThermo())
    result = service.check_local_single("ACGTN", "TTTTACGTAACCCCC")
    assert result["primer_tm"] is None
    assert result["primer_tm_source"] == "unavailable_ambiguous"
    assert result["matching_model"].startswith("IUPAC-compatible")
    assert result["invalid_primer_characters"] == []
    assert result["total_sites"] >= 1

    unambiguous = service.check_local_single("ACGTA", "TTTTACGTAAACCCCC")
    assert unambiguous["primer_tm"] == 61.25
    assert unambiguous["primer_tm_source"] == "primer3"

    invalid = service.check_local_single("ACGTX", "ACGTXAAAA", max_mismatches=1)
    assert invalid["input_valid"] is False
    assert invalid["primer_length"] == 5
    assert invalid["binding_sites"][0]["mismatch_positions"] == [4]


def test_blast_parser_retains_alignment_and_three_prime_seed_evidence():
    output = "\t".join([
        "pair1_left", "chr1", "10", "15", "6", "1", "0", "1", "6",
        "40.0", "1e-10", "plus", "100", "ACGTAC", "ACGTTC",
    ])
    hits = BlastService._parse_hits(output, {"pair1_left": 6}, site_limit=10, max_mismatches=1)
    hit = hits["pair1_left"][0]
    assert hit["qseq"] == "ACGTAC"
    assert hit["sseq"] == "ACGTTC"
    assert hit["mismatch_positions"] == [4]
    assert hit["three_prime_seed_mismatches"] == 1
    assert hit["three_prime_terminal_mismatch"] is False


def test_blast_forwards_search_controls_to_blastn(tmp_path, monkeypatch):
    fasta = tmp_path / "reference.fa"
    fasta.write_text(">chr1\nACGTACGTACGT\n", encoding="ascii")

    class Repo:
        def get_path(self, genome_id):
            return fasta

        def genome_dir(self, genome_id):
            return tmp_path

        def get_genome_dir(self, genome_id):
            return tmp_path

    service = BlastService(upload_repo=Repo())
    service._resolve_tools = lambda: (Path("blastn"), Path("makeblastdb"), "test")
    service._database = lambda *args, **kwargs: tmp_path / "blastdb" / "genome"
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if "-version" not in command:
            output_path = Path(command[command.index("-out") + 1])
            output_path.write_text("", encoding="ascii")
        return SimpleNamespace(returncode=0, stdout="blastn: 2.17.0+", stderr="")

    monkeypatch.setattr("primer3.web.services.blast_service.subprocess.run", fake_run)
    result = service.check_genome(
        "genome-id",
        [{"left_sequence": "ACGTACGT", "right_sequence": "TGCATGCA"}],
        params={
            "threads": 4, "max_hsps": 2, "query_coverage": 95,
            "dust": "yes", "strand": "plus", "min_amplicon_length": 20,
        },
    )
    command = next(call for call in calls if "-task" in call)
    assert command[command.index("-num_threads") + 1] == "4"
    assert command[command.index("-max_hsps") + 1] == "2"
    assert command[command.index("-qcov_hsp_perc") + 1] == "95.0"
    assert command[command.index("-dust") + 1] == "yes"
    assert command[command.index("-strand") + 1] == "plus"
    assert result["parameters"]["min_amplicon_length"] == 20


def test_blast_amplicon_expected_target_evidence_is_explicit():
    left_hits = [{"seqid": "chr1", "start": 10, "end": 20, "strand": "+", "mismatches": 0, "gaps": 0}]
    right_hits = [{"seqid": "chr1", "start": 30, "end": 40, "strand": "-", "mismatches": 0, "gaps": 0}]
    amplicons = BlastService._build_amplicons(
        left_hits, right_hits, max_amplicon=100, site_limit=10,
        expected={"seqid": "chr1", "left_start": 10, "right_end": 40, "product_size": 31},
    )
    assert amplicons[0]["target_class"] == "on_target"
    assert amplicons[0]["on_target"] is True
    assert BlastService._build_amplicons(left_hits, right_hits, 100, 10)[0]["target_class"] == "unclassified"


def test_genome_specificity_scans_chunk_boundaries_without_loading_contig(tmp_path):
    fasta = tmp_path / "reference.fa"
    fasta.write_text(">chr1\nTTTAAAACCCCTTT\n", encoding="ascii")
    index = index_fasta(fasta)
    save_index(index, tmp_path / "fasta_index.json")

    class Repo:
        def get_path(self, genome_id):
            return fasta

        def genome_dir(self, genome_id):
            return tmp_path

        def get_genome_dir(self, genome_id):
            return tmp_path

    result = SpecificityService(upload_repo=Repo(), thermo_service=object()).genome_check(
        "genome-id",
        [{"left_sequence": "AAAA", "right_sequence": "GGGG"}],
        params={"window_size": 5, "site_limit": 20},
    )
    report = result["reports"][0]
    assert result["reference_length"] == 14
    assert report["left_site_count"] >= 1
    assert report["right_site_count"] >= 1
    assert report["product_count"] >= 1
    assert result["settings"]["overlap"] == 3


def _quality_thermo(end_left=8.0, end_right=10.0):
    clean = {"risk": "pass", "structure_found": False, "dg_kcal_per_mol": 0.0, "tm": 0.0}
    return {
        "left": {"tm": 60.0, "hairpin": clean, "homodimer": clean, "hairpin_dg": 0.0, "homodimer_dg": 0.0},
        "right": {"tm": 60.0, "hairpin": clean, "homodimer": clean, "hairpin_dg": 0.0, "homodimer_dg": 0.0},
        "tm_diff": 0.0,
        "heterodimer": clean,
        "heterodimer_dg": 0.0,
        "end_stability_left": -end_left,
        "end_stability_right": -end_right,
        "end_stability_left_kcal_per_mol": end_left,
        "end_stability_right_kcal_per_mol": end_right,
        "end_stability_structure_found": True,
        "end_stability_left_structure_found": True,
        "end_stability_right_structure_found": True,
        "end_stability_left_risk": "warning",
        "end_stability_right_risk": "high",
    }


def test_quality_reports_directional_end_values_and_optional_assay_validation():
    class FakeThermo:
        def analyze_pair(self, left, right, **params):
            return _quality_thermo()

    service = QualityService(thermo_service=FakeThermo())
    result = service.analyze_pair_quality(
        "ACGT" * 5,
        "TGCA" * 5,
        product_size=120,
        efficiency_percent=100,
        standard_curve_r2=0.99,
        ntc_clean=True,
        melt_curve_single_peak=True,
        no_rt_control=True,
    )
    assert result["metrics"]["end_stability"]["left_value"] == 8.0
    assert result["metrics"]["end_stability"]["right_value"] == 10.0
    assert result["metrics"]["end_stability"]["score"] == 0.0
    assert result["assay_validation"]["status"] == "pass"
    assert result["assay_validation"]["provided_count"] == 6
    assert result["score_scope"] == "primer_plus_assay_validation"


def test_quality_missing_assay_evidence_is_not_provided_not_failure():
    class FakeThermo:
        def analyze_pair(self, left, right, **params):
            return _quality_thermo(4.0, 4.0)

    result = QualityService(thermo_service=FakeThermo()).analyze_pair_quality("ACGT" * 5, "TGCA" * 5)
    assert result["assay_validation"]["status"] == "not_provided"
    assert result["assay_validation"]["score"] is None
    assert result["score_scope"] == "primer_computational_only"


def test_blast_partial_expected_targets_are_unclassified_not_confirmed():
    """A chromosome name or size without both endpoints is not an intended target."""
    from primer3.web.services.blast_service import _amplicon_evidence

    amplicon = {"seqid": "chr1", "left_start": 101, "end": 220, "length": 120}
    for expected in ({"seqid": "chr1"}, {"seqid": "chr1", "product_size": 120},
                     {"left_start": 101, "right_end": 220}):
        result = _amplicon_evidence(amplicon, expected)
        assert result["target_class"] == "unclassified"
        assert result["on_target"] is None
