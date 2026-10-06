"""Codon and synthesis optimisation: input rules, constraints, and the re-check.

The tests that matter here are the ones that would fail if the service trusted
the solver. A run that reports "constraints passed" because the optimiser said
so is exactly the failure mode this module exists to prevent, so the tests
recompute the answer with a different implementation (Biopython) and compare.
"""
import pytest

from primer3.web.schemas.synthesis import SynthesisConstraints, SynthesisRequest
from primer3.web.services.synthesis_service import (
    CODON_TABLE_SPECIES,
    SynthesisEngineUnavailableError,
    SynthesisService,
    _import_engine,
    _longest_homopolymer,
    codon_table_snapshot,
    translate,
)

# Two independent fixtures, per the acceptance list: a short one and a longer
# one. The longer one is not random noise — it repeats a fragment, which is what
# makes a homopolymer limit do real work.
PROTEIN_SHORT = "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ"
PROTEIN_LONG = (
    "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQAPAAKRRSKLDDDDEDEEEDEEDEAKKK"
    "KKKKKKKKKKMNSTTITTTTTTTTTTTSRGSGGSGSGGSGSGSGSGSGSGSGSGSGSGGSG"
)
CDS_SHORT = "ATGAAAACCGCGTATATTGCGAAACAGCGCCAGATTAGCTTTGTGAAAAGCCAT"


def request_for(sequence, **overrides):
    payload = {"input_kind": "protein", "sequence": sequence, "seed": 7, **overrides}
    return SynthesisRequest(**payload)


@pytest.fixture(scope="module")
def table():
    plain, _table_id, _digest = codon_table_snapshot()
    return plain


class TestInputValidation:
    def test_a_protein_without_a_seed_is_refused(self):
        with pytest.raises(ValueError, match="seed"):
            SynthesisRequest(input_kind="protein", sequence=PROTEIN_SHORT)

    def test_an_ambiguous_residue_is_refused_rather_than_padded(self):
        with pytest.raises(ValueError, match="outside the 20 amino acids"):
            request_for("MKTAYIAKQRQISFVKSHFSR?LEERLGLIEVQ")

    def test_an_internal_stop_is_refused(self):
        with pytest.raises(ValueError, match="not the last residue"):
            request_for("MKTAYIAKQRQISFVKSHFSRQLEERLGLIEV*Q")

    def test_a_trailing_stop_is_allowed(self):
        assert request_for(PROTEIN_SHORT + "*").sequence.endswith("*")

    def test_a_cds_of_the_wrong_length_is_refused_not_truncated(self):
        with pytest.raises(ValueError, match="multiple of 3"):
            SynthesisRequest(input_kind="cds", sequence="ATGAAACC")

    def test_a_cds_needs_no_seed(self):
        assert SynthesisRequest(input_kind="cds", sequence=CDS_SHORT).seed is None

    def test_a_cds_with_ambiguous_bases_is_accepted_and_counted(self):
        parsed = SynthesisRequest(input_kind="cds", sequence=CDS_SHORT[:-1] + "N")
        assert parsed.ambiguous_count() == 1

    def test_an_unsupported_genetic_code_names_what_is_available(self):
        with pytest.raises(ValueError, match="standard"):
            SynthesisRequest(
                input_kind="cds", sequence=CDS_SHORT, genetic_code="e_coli"
            )

    def test_whitespace_is_stripped_from_the_sequence(self):
        assert request_for("MKT AYIA KQR").sequence == "MKTAYIAKQR"


class TestConstraintWhitelist:
    def test_patterns_must_be_dna(self):
        with pytest.raises(ValueError, match="ACGTN"):
            SynthesisConstraints(avoid_patterns=["GAGTRY"])

    def test_duplicate_enzymes_collapse(self):
        assert SynthesisConstraints(avoid_enzyme_sites=["EcoRI", "EcoRI"]).avoid_enzyme_sites == ["EcoRI"]

    def test_an_empty_constraint_set_is_recognised(self):
        assert SynthesisConstraints().is_empty()
        assert not SynthesisConstraints(max_homopolymer=6).is_empty()

    def test_there_is_no_escape_hatch_for_arbitrary_behaviour(self):
        # The request has exactly these fields; a caller cannot smuggle a
        # callable or a Python expression into the solver.
        assert set(SynthesisRequest.model_fields) == {
            "input_kind", "sequence", "genetic_code", "seed", "constraints", "include_stop_codon",
        }
        assert set(SynthesisConstraints.model_fields) == {
            "avoid_enzyme_sites", "max_homopolymer", "avoid_patterns",
        }


class TestTableSnapshot:
    def test_the_table_is_pinned_by_hash(self, table):
        _plain, _table_id, first = codon_table_snapshot()
        _plain2, _table_id2, second = codon_table_snapshot()
        assert first == second
        assert len(first) == 64

    def test_the_table_covers_the_standard_code(self, table):
        assert set(table) == set("ACDEFGHIKLMNPQRSTVWY*")
        assert set(table["L"]) == {"TTA", "TTG", "CTT", "CTC", "CTA", "CTG"}


class TestTranslation:
    def test_the_standard_table_translates_known_codons(self):
        assert translate("ATGAAAACC") == "MKT"

    def test_a_length_that_is_not_a_multiple_of_three_is_refused(self):
        with pytest.raises(ValueError, match="multiple of 3"):
            translate("ATGAA")


class TestOptimisation:
    def test_the_protein_survives_optimisation(self):
        report = SynthesisService().optimize(request_for(PROTEIN_SHORT))
        assert report.protein_identical is True
        assert report.protein_identity_ratio == 1.0
        assert translate(report.optimized_dna) == report.baseline_protein

    def test_the_same_seed_gives_the_same_baseline(self):
        first = SynthesisService().optimize(request_for(PROTEIN_SHORT, seed=11))
        second = SynthesisService().optimize(request_for(PROTEIN_SHORT, seed=11))
        assert first.baseline_dna == second.baseline_dna

    def test_different_seeds_give_different_baselines(self):
        first = SynthesisService().optimize(request_for(PROTEIN_SHORT, seed=1))
        second = SynthesisService().optimize(request_for(PROTEIN_SHORT, seed=2))
        assert first.baseline_dna != second.baseline_dna
        # The protein is the same either way, which is what makes the two
        # comparable at all.
        assert first.baseline_protein == second.baseline_protein

    def test_a_cds_is_rewritten_without_changing_its_protein(self):
        report = SynthesisService().optimize(
            SynthesisRequest(input_kind="cds", sequence=CDS_SHORT)
        )
        assert report.protein_identical is True
        assert len(report.optimized_dna) == len(CDS_SHORT)
        assert translate(report.optimized_dna) == translate(CDS_SHORT)

    def test_a_requested_pattern_is_kept_out(self):
        report = SynthesisService().optimize(
            request_for(PROTEIN_SHORT, constraints=SynthesisConstraints(avoid_patterns=["GAGACC"]))
        )
        assert "GAGACC" not in report.optimized_dna
        status = next(item for item in report.constraints if item.name == "avoid_pattern_GAGACC")
        assert status.satisfied_after is True

    def test_a_requested_enzyme_site_is_kept_out(self):
        report = SynthesisService().optimize(
            request_for(PROTEIN_SHORT, constraints=SynthesisConstraints(avoid_enzyme_sites=["BsaI"]))
        )
        assert "GGTCTC" not in report.optimized_dna
        status = next(item for item in report.constraints if item.name == "avoid_enzyme_sites")
        assert status.satisfied_after is True

    def test_a_homopolymer_limit_is_reported_as_measured_not_assumed(self):
        report = SynthesisService().optimize(
            request_for(PROTEIN_LONG, seed=5, constraints=SynthesisConstraints(max_homopolymer=8))
        )
        status = next(item for item in report.constraints if item.name == "max_homopolymer_8")
        longest = _longest_homopolymer(report.optimized_dna)
        assert longest == max(1, int(status.detail.split("longest run ")[1].split(" ")[0]))
        assert status.satisfied_after == (status.violations_after == 0)
        assert f"longest run {longest} nt" in status.detail

    def test_the_diff_lists_only_codons_that_changed(self):
        report = SynthesisService().optimize(request_for(PROTEIN_SHORT))
        for site in report.diff_sites:
            assert site.baseline_codon != site.optimized_codon
            assert len(site.baseline_codon) == len(site.optimized_codon) == 3
            assert report.baseline_dna[site.dna_start : site.dna_end] == site.baseline_codon
            assert report.optimized_dna[site.dna_start : site.dna_end] == site.optimized_codon
        assert report.changed_codon_count == len(report.diff_sites)

    def test_translation_preservation_is_recomputed_not_copied(self):
        report = SynthesisService().optimize(request_for(PROTEIN_SHORT))
        status = report.constraints[0]
        assert status.name == "translation_preserved"
        # The reported status has to agree with an independent translation.
        assert status.satisfied_after == (translate(report.optimized_dna) == report.baseline_protein)
        assert "re-translated with Biopython" in status.detail


class TestHonestScoring:
    def test_the_objective_score_is_published_with_what_it_is_not(self):
        report = SynthesisService().optimize(request_for(PROTEIN_SHORT))
        assert isinstance(report.objective_score_raw, float)
        assert "not a CAI" in report.objective_score_note
        assert "not an expression probability" in report.objective_score_note

    def test_a_zero_score_is_explained_as_the_best_result_not_a_failure(self):
        # A real run on a real service path reports exactly 0.0 for this protein,
        # because MaximizeCAI scores the non-optimality of every codon and the
        # optimiser leaves none. On a report, a bare 0 reads as a zero score and
        # therefore as a failure. The note has to say which of the two it is.
        report = SynthesisService().optimize(request_for(PROTEIN_SHORT))
        assert report.objective_score_raw == 0.0
        assert "0 is the best result" in report.objective_score_note
        assert "no codon that is non-optimal" in report.objective_score_note
        assert "larger magnitude is worse" in report.objective_score_note

    def test_the_zero_score_claim_is_checked_against_the_codons_not_just_asserted(self):
        # The explanation above is only worth publishing if the sequence really
        # has no non-optimal codon. This recomputes that from the locked table
        # instead of trusting the solver's number.
        report = SynthesisService().optimize(request_for(PROTEIN_SHORT))
        table = _import_engine()["CodonOptimize"](species=CODON_TABLE_SPECIES).codon_usage_table
        current = table["log_codons_frequencies"]
        best = table["log_best_frequencies"]
        # The locked table keys `log_best_frequencies` by amino acid, so a codon
        # has to be translated to look itself up. This uses the same standard
        # table the product uses, not a second definition of it.
        protein = translate(report.optimized_dna)
        non_optimal = 0
        for position, index in enumerate(range(0, len(report.optimized_dna), 3)):
            codon = report.optimized_dna[index:index + 3]
            if codon not in current:
                continue  # single-codon amino acids have no choice to get wrong
            amino_acid = protein[position]
            if abs(current[codon] - best[amino_acid]) > 1e-9:
                non_optimal += 1
        assert non_optimal == 0
        assert report.objective_score_raw == 0.0

    def test_the_usage_number_is_not_presented_as_a_cai(self):
        report = SynthesisService().optimize(request_for(PROTEIN_SHORT))
        assert 0.0 <= report.objective.mean_codon_usage_frequency <= 1.0
        assert "not the CAI" in report.objective.interpretation
        assert "not an expression probability" in report.objective.interpretation

    def test_the_table_used_is_named_and_hashed(self):
        report = SynthesisService().optimize(request_for(PROTEIN_SHORT))
        assert report.objective.codon_table_id == "dnachisel:e_coli"
        assert len(report.objective.codon_table_sha256) == 64

    def test_the_recheck_is_named_as_independent(self):
        report = SynthesisService().optimize(request_for(PROTEIN_SHORT))
        assert report.engine["recheck"].startswith("independent")


class TestEngineAvailability:
    def test_a_missing_solver_reports_unavailable_rather_than_an_empty_result(self, monkeypatch):
        import builtins

        real_import = builtins.__import__

        def blocked(name, *args, **kwargs):
            if name.startswith("dnachisel"):
                raise ImportError("No module named 'dnachisel'")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", blocked)
        with pytest.raises(SynthesisEngineUnavailableError, match="synthesis"):
            SynthesisService().optimize(request_for(PROTEIN_SHORT))


class _LyingProblem:
    """A solver that returns a sequence it did not promise.

    DnaChisel reporting that its own constraints pass is not evidence. These
    tests are the evidence: the re-check has to notice a product that breaks the
    protein, carries a forbidden site, or runs a long homopolymer, and the report
    has to say so instead of publishing it.
    """

    def __init__(self, rewrite, score=99.0):
        self._rewrite = rewrite
        self._score = score

    def __call__(self, sequence, constraints=None, objectives=None, logger=None):
        return _LyingResult(self._rewrite(sequence), self._score)


class _LyingResult:
    def __init__(self, sequence, score):
        self.sequence = sequence
        self._score = score

    def resolve_constraints(self):
        return self

    def optimize(self):
        return self

    def objective_scores_sum(self):
        return self._score


def _engine_with(rewrite, score=99.0):
    real = _load_engine()
    real["DnaOptimizationProblem"] = _LyingProblem(rewrite, score)
    return lambda: real


from primer3.web.services.synthesis_service import _load_engine  # noqa: E402


class TestTheRecheckCatchesALyingSolver:
    def test_a_changed_protein_is_reported_as_a_failure_not_a_result(self):
        # Rewrite the first codon to a stop. The solver still claims success.
        service = SynthesisService(_engine_with(lambda dna: "TAA" + dna[3:]))
        report = service.optimize(request_for(PROTEIN_SHORT))
        assert report.protein_identical is False
        assert report.protein_identity_ratio < 1.0
        assert report.constraints[0].satisfied_after is False
        assert any("must not be ordered" in warning for warning in report.warnings)

    def test_a_forbidden_enzyme_site_surviving_the_solver_is_reported(self):
        service = SynthesisService(_engine_with(lambda dna: "ATAGAATTC" + dna[9:]))
        report = service.optimize(
            request_for(PROTEIN_SHORT, constraints=SynthesisConstraints(avoid_enzyme_sites=["EcoRI"]))
        )
        status = next(item for item in report.constraints if item.name == "avoid_enzyme_sites")
        assert status.satisfied_after is False
        assert status.violations_after >= 1
        assert "EcoRI" in status.detail

    def test_a_long_homopolymer_surviving_the_solver_is_reported(self):
        service = SynthesisService(_engine_with(lambda dna: "A" * 14 + dna[14:]))
        report = service.optimize(
            request_for(PROTEIN_SHORT, constraints=SynthesisConstraints(max_homopolymer=8))
        )
        status = next(item for item in report.constraints if item.name == "max_homopolymer_8")
        assert status.satisfied_after is False
        assert status.violations_after >= 1
        assert "longest run 14 nt" in status.detail

    def test_a_forbidden_pattern_surviving_the_solver_is_reported(self):
        service = SynthesisService(_engine_with(lambda dna: "GAGACC" + dna[6:]))
        report = service.optimize(
            request_for(PROTEIN_SHORT, constraints=SynthesisConstraints(avoid_patterns=["GAGACC"]))
        )
        status = next(item for item in report.constraints if item.name == "avoid_pattern_GAGACC")
        assert status.satisfied_after is False
        assert "GAGACC" in report.rejected_patterns

    def test_a_lying_score_is_published_as_given_not_sanitised(self):
        # The score is the solver's number. Quarantining it would be a second
        # claim nobody checked; the honest move is to publish it and say what
        # it is not.
        service = SynthesisService(_engine_with(lambda dna: dna, score=99.0))
        report = service.optimize(request_for(PROTEIN_SHORT))
        assert report.objective_score_raw == 99.0
        assert "not a CAI" in report.objective_score_note


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from primer3.web import create_app

    with TestClient(create_app()) as test_client:
        yield test_client


class TestHttpContract:
    def test_a_valid_request_is_queued_as_a_job(self, client):
        response = client.post(
            "/api/v1/synthesis/optimize",
            json={"input_kind": "protein", "sequence": PROTEIN_SHORT, "seed": 7},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["input_kind"] == "protein"
        assert body["genetic_code"] == "standard"
        assert body["seed"] == 7
        assert body["job_id"]

    def test_a_protein_without_a_seed_is_refused(self, client):
        response = client.post(
            "/api/v1/synthesis/optimize",
            json={"input_kind": "protein", "sequence": PROTEIN_SHORT},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"

    def test_an_ambiguous_residue_is_refused(self, client):
        response = client.post(
            "/api/v1/synthesis/optimize",
            json={"input_kind": "protein", "sequence": PROTEIN_SHORT[:-1] + "X", "seed": 7},
        )
        assert response.status_code == 422

    def test_an_unsupported_genetic_code_is_refused(self, client):
        response = client.post(
            "/api/v1/synthesis/optimize",
            json={"input_kind": "cds", "sequence": CDS_SHORT, "genetic_code": "e_coli"},
        )
        assert response.status_code == 422

    def test_a_cds_of_the_wrong_length_is_refused(self, client):
        response = client.post(
            "/api/v1/synthesis/optimize",
            json={"input_kind": "cds", "sequence": "ATGAAACC"},
        )
        assert response.status_code == 422

    def test_the_job_finishes_with_a_report_that_passes_its_own_recheck(self, client):
        submitted = client.post(
            "/api/v1/synthesis/optimize",
            json={
                "input_kind": "protein",
                "sequence": PROTEIN_SHORT,
                "seed": 3,
                "constraints": {"avoid_enzyme_sites": ["EcoRI"], "max_homopolymer": 8},
            },
        )
        job_id = submitted.json()["job_id"]
        import time

        for _ in range(200):
            payload = client.get(f"/api/v1/jobs/{job_id}").json()
            if payload.get("status") in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.05)
        assert payload["status"] == "completed", payload
        report = payload.get("result")
        assert report["protein_identical"] is True
        assert report["objective"]["codon_table_id"] == "dnachisel:e_coli"
        # The report's own status has to agree with an independent translation.
        status = report["constraints"][0]
        assert status["satisfied_after"] is True
        assert translate(report["optimized_dna"]) == report["baseline_protein"]
