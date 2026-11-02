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


# --- Cancellation, timeout and infeasibility ---------------------------------
#
# The spec says these three "return a traceable state as-is, and an unfinished
# sequence never overwrites the original template". None of that works if the
# engine's own failure text reaches the user, so these tests pin the state
# rather than the wording.

class _StubToken:
    def __init__(self, cancelled=False):
        self.cancelled = cancelled


class _StubJob:
    """Mirrors the real `Job` surface the service touches.

    `cancellation_token` is a property on the real class, so the double has to be
    one too: a method here is what let a wrong `job.cancellation_token()` call
    pass every test and then fail inside the executor.
    """

    def __init__(self, job_id="job-stub", cancelled=False):
        self.job_id = job_id
        self.progress = type("P", (), {"update": lambda self, **kw: None})()
        self.cancellation_token = _StubToken(cancelled)


def test_a_cancelled_run_stops_at_the_next_stage_boundary():
    from primer3.web.errors import JobCancelledError

    job = _StubJob(job_id="job-42", cancelled=True)
    service = SynthesisService(engine_loader=lambda: _import_engine())
    with pytest.raises(JobCancelledError) as caught:
        service.optimize(request_for(PROTEIN_SHORT), job=job)
    assert caught.value.details["job_id"] == "job-42"


def test_a_run_that_passes_its_deadline_reports_a_timeout_not_a_slow_success():
    from primer3.web.errors import SynthesisTimeoutError

    # A deadline already in the past must trip before any solving happens.
    service = SynthesisService(engine_loader=lambda: _import_engine())
    with pytest.raises(SynthesisTimeoutError) as caught:
        service.optimize(request_for(PROTEIN_SHORT), job=_StubJob(), timeout_seconds=0.0)
    assert "timeout" in caught.value.error_code


def test_a_timed_out_run_never_returns_a_sequence():
    from primer3.web.errors import SynthesisTimeoutError

    service = SynthesisService(engine_loader=lambda: _import_engine())
    try:
        report = service.optimize(request_for(PROTEIN_SHORT), timeout_seconds=0.0)
    except SynthesisTimeoutError:
        return
    # Returning a report at all is the failure: an unfinished optimisation must
    # not hand back a sequence that looks finished.
    raise AssertionError(f"a zero-second deadline still produced {report!r}")


def test_an_unsatisfiable_run_reports_infeasible_and_names_the_offending_constraint():
    from primer3.web.errors import SynthesisInfeasibleError

    # Every protein product starts with ATG, so forbidding that pattern makes the
    # request unsatisfiable no matter how the rest is back-translated. Two earlier
    # attempts at this fixture were wrong and are worth recording: twelve
    # threonines are satisfiable (T has two codons, ACT/ACC alternate), and five
    # methionines are satisfiable too (ATGATG has no homopolymer at all).
    impossible = request_for(
        PROTEIN_SHORT,
        constraints=SynthesisConstraints(avoid_patterns=["ATG"]),
    )
    service = SynthesisService(engine_loader=lambda: _import_engine())
    with pytest.raises(SynthesisInfeasibleError) as caught:
        service.optimize(impossible)
    # The user has to be able to tell which constraint to relax, so the
    # identifier travels with the failure.
    assert "avoid_patterns" in str(caught.value)
    # DnaChisel's own text is kept because it names the offending position,
    # which is strictly more useful than the identifier alone.
    assert "ATG" in str(caught.value)


def test_a_failed_optimisation_never_reports_a_sequence():
    """Whatever the engine raises, the job must not end up with a sequence."""

    class _ExplodingProblem:
        def __init__(self, **kwargs):
            self.sequence = "ATGTAA"

        def resolve_constraints(self):
            raise AttributeError("'NoneType' object has no attribute 'evaluate'")

        def optimize(self):
            raise AssertionError("must not be reached")

    engine = _import_engine()
    engine["DnaOptimizationProblem"] = _ExplodingProblem
    service = SynthesisService(engine_loader=lambda: engine)
    with pytest.raises(Exception) as caught:
        service.optimize(request_for(PROTEIN_SHORT))
    # An engine-internal AttributeError is meaningless to a user, so it is
    # wrapped into something that names the cause.
    assert not isinstance(caught.value, AttributeError), "raw engine error leaked to the caller"


def test_the_deadline_comes_from_settings_and_zero_means_no_deadline():
    from primer3.web.settings import Settings

    # Documented behaviour, not an implementation detail: the default is finite,
    # zero is the only spelling of "no limit", and a negative value is a
    # configuration mistake rather than a second way to disable it.
    assert Settings().synthesis_timeout_seconds > 0
    assert Settings(synthesis_timeout_seconds=0).synthesis_timeout_seconds == 0
    with pytest.raises(ValueError, match="synthesis_timeout_seconds"):
        Settings(synthesis_timeout_seconds=-1)


def test_a_run_without_a_deadline_still_produces_a_report():
    """Disabling the deadline must not change what a normal run returns."""
    service = SynthesisService(engine_loader=lambda: _import_engine())
    report = service.optimize(request_for(PROTEIN_SHORT), timeout_seconds=None)
    assert report.protein_identical is True
    assert report.optimized_dna


def test_a_long_protein_is_accepted_instead_of_failing_with_a_500():
    """A 6000-residue protein is inside the declared 30k limit.

    It used to fail with `internal_error` because the dedupe key embedded the
    whole sequence and blew past the executor's 4096-byte cap. A test that only
    inspected the key format would have passed while the endpoint kept failing,
    so this one drives the endpoint and requires a job back.
    """
    from fastapi.testclient import TestClient

    from primer3.web.app import create_app

    long_protein = "MKTAYIAKQR" * 600
    assert len(long_protein) <= 30_000
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/synthesis/optimize",
            json={"input_kind": "protein", "sequence": long_protein, "seed": 7},
        )
    assert response.status_code == 200, response.text
    assert response.json()["status"] in {"queued", "running", "completed"}
    assert response.json()["job_id"]


# --- The UI can only distinguish these states if the code travels with them ----
#
# `Job.error` is a bare string, so `error.message` on the client is always
# undefined and the user sees a generic "job failed". Distinguishing infeasible
# from timeout from cancelled needs the error code on the payload, which is a
# general job-contract change rather than a synthesis-specific one.

def test_a_failed_job_carries_the_error_code_so_the_ui_can_branch():
    from fastapi.testclient import TestClient

    from primer3.web.app import create_app

    with TestClient(create_app()) as client:
        submitted = client.post(
            "/api/v1/synthesis/optimize",
            json={
                "input_kind": "protein",
                "sequence": PROTEIN_SHORT,
                "seed": 7,
                # This fixture starts with M, whose standard-code codon is ATG.
                "constraints": {"avoid_patterns": ["ATG"]},
            },
        )
        job_id = submitted.json()["job_id"]
        import time

        for _ in range(200):
            payload = client.get(f"/api/v1/jobs/{job_id}").json()
            if payload.get("status") in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.05)
    assert payload["status"] == "failed", payload
    assert payload["error_code"] == "synthesis_infeasible", payload.get("error")
    # The message is still a plain string; only the code is added.
    assert isinstance(payload["error"], str)
    assert payload["error"]


def test_a_cancelled_job_reports_cancelled_without_an_error_code():
    from fastapi.testclient import TestClient

    from primer3.web.app import create_app

    with TestClient(create_app()) as client:
        submitted = client.post(
            "/api/v1/synthesis/optimize",
            json={"input_kind": "protein", "sequence": PROTEIN_SHORT, "seed": 7},
        )
        job_id = submitted.json()["job_id"]
        client.post(f"/api/v1/jobs/{job_id}/cancel")
        import time

        for _ in range(200):
            payload = client.get(f"/api/v1/jobs/{job_id}").json()
            if payload.get("status") in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.05)
    # A cancellation is not a failure, so it must not carry a failure code.
    assert payload["status"] in {"cancelled", "completed"}, payload
    if payload["status"] == "cancelled":
        assert not payload.get("error_code")


# --- Saving a result as a derived template ------------------------------------
#
# The spec says an unfinished run must not overwrite the original, and a
# finished one is "saved as a new derived template, keeping the original data
# and the parent hash". So the saved record has to carry BOTH sequences and the
# hash of the one it was derived from, otherwise the lineage is a claim.

def _wait_for(client, job_id, timeout=30.0):
    import time

    deadline = time.time() + timeout
    payload = {}
    while time.time() < deadline:
        payload = client.get(f"/api/v1/jobs/{job_id}").json()
        if payload.get("status") in {"completed", "failed", "cancelled"}:
            return payload
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} never reached a terminal state: {payload}")


def test_a_finished_run_is_saved_as_a_template_that_keeps_both_sequences():
    from fastapi.testclient import TestClient

    from primer3.web.app import create_app

    with TestClient(create_app()) as client:
        job_id = client.post(
            "/api/v1/synthesis/optimize",
            json={"input_kind": "protein", "sequence": PROTEIN_SHORT, "seed": 7},
        ).json()["job_id"]
        done = _wait_for(client, job_id)
        assert done["status"] == "completed", done

        saved = client.post(
            f"/api/v1/synthesis/jobs/{job_id}/save-template",
            json={"name": "short-opt"},
        )
        assert saved.status_code == 200, saved.text
        payload = saved.json()
        genome_id = payload["genome_id"]
        assert genome_id

        # The parent hash has to be the SHA-256 of the sequence it came from,
        # so the lineage can be re-derived rather than trusted.
        import hashlib

        report = done["result"]
        assert payload["parent_sha256"] == hashlib.sha256(report["baseline_dna"].encode()).hexdigest()

        listing = client.get("/api/v1/genomes").json()
        entry = next(g for g in listing["genomes"] if g["genome_id"] == genome_id)
        assert entry["name"] == "short-opt"


def test_synthesis_save_refreshes_a_nonempty_prewarmed_library(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from primer3.web.app import create_app
    from primer3.web.services.genome_service import get_genome_service

    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    with TestClient(create_app()) as client:
        existing = get_genome_service().store_fasta("existing", ">existing\nACGT\n")
        before = client.get("/api/v1/genomes").json()["genomes"]
        assert [entry["genome_id"] for entry in before] == [existing["genome_id"]]
        job_id = client.post(
            "/api/v1/synthesis/optimize",
            json={"input_kind": "protein", "sequence": PROTEIN_SHORT, "seed": 7},
        ).json()["job_id"]
        done = _wait_for(client, job_id)
        assert done["status"] == "completed", done
        saved = client.post(f"/api/v1/synthesis/jobs/{job_id}/save-template", json={"name": "new-derived"})
        assert saved.status_code == 200, saved.text
        after = client.get("/api/v1/genomes").json()["genomes"]
        assert {entry["genome_id"] for entry in after} == {existing["genome_id"], saved.json()["genome_id"]}


def test_saving_twice_reuses_one_entry_instead_of_forking_the_library():
    from fastapi.testclient import TestClient

    from primer3.web.app import create_app

    with TestClient(create_app()) as client:
        job_id = client.post(
            "/api/v1/synthesis/optimize",
            json={"input_kind": "protein", "sequence": PROTEIN_SHORT, "seed": 7},
        ).json()["job_id"]
        _wait_for(client, job_id)
        first = client.post(f"/api/v1/synthesis/jobs/{job_id}/save-template", json={"name": "twice"}).json()
        second = client.post(f"/api/v1/synthesis/jobs/{job_id}/save-template", json={"name": "twice"}).json()
    # Content addressing is what keeps the library from growing a duplicate per
    # click; the display name is the only thing allowed to differ.
    assert first["genome_id"] == second["genome_id"]


def test_an_unfinished_run_cannot_be_saved_because_there_is_nothing_complete():
    from fastapi.testclient import TestClient

    from primer3.web.app import create_app

    with TestClient(create_app()) as client:
        # Unavoidable: every product starts with ATG.
        job_id = client.post(
            "/api/v1/synthesis/optimize",
            json={
                "input_kind": "protein",
                "sequence": PROTEIN_SHORT,
                "seed": 7,
                "constraints": {"avoid_patterns": ["ATG"]},
            },
        ).json()["job_id"]
        _wait_for(client, job_id)
        response = client.post(f"/api/v1/synthesis/jobs/{job_id}/save-template", json={"name": "nope"})

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "synthesis_not_savable"


def test_saving_someone_elses_job_is_refused():
    from fastapi.testclient import TestClient

    from primer3.web.app import create_app

    with TestClient(create_app()) as owner:
        job_id = owner.post(
            "/api/v1/synthesis/optimize",
            json={"input_kind": "protein", "sequence": PROTEIN_SHORT, "seed": 7},
        ).json()["job_id"]
        _wait_for(owner, job_id)

    # A fresh client has no owner cookie, so the job is not theirs to save.
    with TestClient(create_app()) as stranger:
        response = stranger.post(f"/api/v1/synthesis/jobs/{job_id}/save-template", json={"name": "stolen"})

    assert response.status_code == 404, response.text
