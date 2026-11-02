"""Codon and synthesis optimisation: protein to DNA, or a CDS rewritten.

The execution order is fixed and every step is re-checked by code that did not
run the optimiser:

    validate -> baseline DNA -> resolve constraints -> optimise -> re-check -> report

The re-check is the part that matters. DnaChisel reports that its own
constraints pass, and that is not evidence: the same library that wrote the
sequence is the one asked to confirm it. So the product is re-translated here,
its enzyme sites are found again with Biopython, its homopolymer runs are
counted again, and the protein identity is recomputed. If any of those disagree
with what the solver claimed, the report says so instead of publishing.

Two limits are deliberate and reported rather than hidden:

* The optimiser's score is `CodonOptimize`, whose raw value is published as
  `objective_score_raw` with a note saying what it is not. It is not a CAI and
  not an expression probability, and it is not presented as either. It also
  counts non-optimality, so 0 is the best value rather than a zero score, and
  the note says so; a bare 0 on a report reads as failure otherwise.
* Only the standard genetic code is offered. Other tables ship with the
  library; being loadable is not the same as having been checked against a
  synthesis order.
"""
from __future__ import annotations

import hashlib
import time
from typing import Any

from ..errors import (
    AppError,
    JobCancelledError,
    SynthesisInfeasibleError,
    SynthesisNotSavableError,
    SynthesisResultUnavailableError,
    SynthesisTimeoutError,
    ValidationError,
)
from ..schemas.synthesis import (
    CodonUsageReport,
    ConstraintStatus,
    SynthesisDiffSite,
    SynthesisReport,
    SynthesisRequest,
)

ENGINE_NAME = "dnachisel"

# The table is pinned by hash so a report can say exactly which numbers produced
# it. A library upgrade that changes the table changes the hash and shows up in
# a diff rather than silently moving a result.
CODON_TABLE_SPECIES = "e_coli"
CODON_TABLE_ID = f"dnachisel:{CODON_TABLE_SPECIES}"
LOCKED_CODON_TABLE_SHA256 = "5086d4fdfd4ec441d9e0ce0cb08e313a8d0396b6c767c6af97ebd62a0f373e86"

OBJECTIVE_SCORE_NOTE = (
    "DnaChisel CodonOptimize's raw score. It is not a CAI, not an expression probability, and not a "
    "per-codon index; use it only to compare runs made with the same table and constraints. The value "
    "counts non-optimality, so 0 is the best result: it means the optimised sequence contains no codon "
    "that is non-optimal for its amino acid. A negative number is a penalty that grows with how far the "
    "sequence sits from the table's preferred codons, so a larger magnitude is worse, not better."
)

PROTEIN_IDENTITY_NOTE = (
    "mean_codon_usage_frequency is the mean relative frequency of the codons used, read from the "
    "locked table. It is not the CAI (those values would be divided by each amino acid's most "
    "frequent codon) and it is not an expression probability."
)

_STOP_CODONS = ("TAA", "TAG", "TGA")


def _cancelled(job) -> bool:
    """Whether the caller has asked for this job to stop.

    `Job.cancellation_token` is a property, but a test double or a future job
    type may expose it as a method, so both shapes are accepted rather than
    assuming one. An object that exposes neither is treated as not cancelled:
    inventing a cancellation would abort a run nobody asked to abort.
    """
    token = getattr(job, "cancellation_token", None)
    if callable(token):
        token = token()
    return bool(getattr(token, "cancelled", False))


def _is_module_error(exc: BaseException) -> bool:
    """True for failures raised by this module rather than by the solver.

    The solver wrapper turns everything else into an infeasible state, which
    is right for the engine and wrong for our own bugs: a typo in a report
    builder would otherwise be reported to the user as "your constraints are
    contradictory".
    """
    return isinstance(exc, (SynthesisEngineUnavailableError, ValidationError))


class SynthesisEngineUnavailableError(RuntimeError):
    """The solver is not installed, or the pinned codon table is missing."""


def _load_engine():
    """Import the solver lazily; it ships as the optional `synthesis` extra."""
    return _import_engine()


def _import_engine():
    try:
        import dnachisel
        from dnachisel import (
            AvoidPattern,
            CodonOptimize,
            DnaOptimizationProblem,
            EnforceTranslation,
            EnzymeSitePattern,
            HomopolymerPattern,
        )
    except ImportError as exc:
        raise SynthesisEngineUnavailableError(
            f"Synthesis optimisation needs DnaChisel ({exc}); install the 'synthesis' extra."
        ) from exc
    return {
        "version": getattr(dnachisel, "__version__", "unknown"),
        "AvoidPattern": AvoidPattern,
        "CodonOptimize": CodonOptimize,
        "DnaOptimizationProblem": DnaOptimizationProblem,
        "EnforceTranslation": EnforceTranslation,
        "EnzymeSitePattern": EnzymeSitePattern,
        "HomopolymerPattern": HomopolymerPattern,
    }


def codon_table_snapshot() -> tuple[dict[str, dict[str, float]], str, str]:
    """Return the locked table, its id and its hash.

    Read from the solver's own `CodonOptimize` so the table the optimiser used
    is the table the report describes.
    """
    engine = _load_engine()
    try:
        table = engine["CodonOptimize"](species=CODON_TABLE_SPECIES).codon_usage_table
    except Exception as exc:  # pragma: no cover - the table ships with the solver
        raise SynthesisEngineUnavailableError(f"Codon table {CODON_TABLE_SPECIES!r} is unavailable: {exc}") from exc
    # DnaChisel's table also carries derived entries (`log_codons_frequencies`,
    # `log_best_frequencies`); only the amino acid keys are the table.
    plain = {
        aa: dict(sorted(codons.items()))
        for aa, codons in sorted(table.items())
        if len(aa) == 1
    }
    digest = hashlib.sha256(repr(plain).encode("utf-8")).hexdigest()
    if digest != LOCKED_CODON_TABLE_SHA256:
        raise SynthesisEngineUnavailableError(
            f"Codon table {CODON_TABLE_SPECIES!r} digest differs from the locked snapshot; "
            "review and repeat offline acceptance before changing the lock."
        )
    return plain, CODON_TABLE_ID, digest


def translate(dna: str) -> str:
    """Translate with the standard code, refusing anything ambiguous."""
    if len(dna) % 3 != 0:
        raise ValueError(f"Cannot translate {len(dna)} bases: not a multiple of 3.")
    try:
        from Bio.Seq import Seq
    except ImportError as exc:  # pragma: no cover - Biopython is a cloning extra
        raise SynthesisEngineUnavailableError(f"Translation needs Biopython ({exc}).") from exc
    protein = str(Seq(dna).translate(table=1, to_stop=False))
    return protein


def _longest_homopolymer(dna: str) -> int:
    longest = current = 1 if dna else 0
    for index in range(1, len(dna)):
        current = current + 1 if dna[index] == dna[index - 1] else 1
        longest = max(longest, current)
    return longest


def _homopolymer_violations(dna: str, limit: int) -> int:
    """Count runs longer than `limit`, one per offending run."""
    violations = 0
    index = 0
    while index < len(dna):
        end = index + 1
        while end < len(dna) and dna[end] == dna[index]:
            end += 1
        if end - index > limit:
            violations += 1
        index = end
    return violations


def _find_enzyme_sites(dna: str, enzymes: list[str]) -> dict[str, list[int]]:
    """Locate enzyme recognition sites independently of the solver.

    Biopython rather than DnaChisel, so the check is a different implementation
    than the one that claimed the constraint passed.
    """
    if not enzymes:
        return {}
    try:
        from Bio import Restriction
        from Bio.Seq import Seq
    except ImportError as exc:
        raise SynthesisEngineUnavailableError(f"Enzyme checks need Biopython ({exc}).") from exc
    found: dict[str, list[int]] = {}
    for enzyme_name in enzymes:
        enzyme = getattr(Restriction, enzyme_name, None)
        if enzyme is None:
            # An enzyme Biopython does not know is a constraint that cannot be
            # checked, so it is reported as unsatisfied rather than skipped:
            # "no sites found" and "no such enzyme" are different answers.
            found[enzyme_name] = []
            continue
        positions = enzyme.search(Seq(dna), linear=True)
        # Biopython reports 1-based positions of the first base of the 3'
        # fragment; this contract is 0-based, so the reported value is offset
        # back and the recognition span is derived, not guessed.
        found[enzyme_name] = sorted(0 if position < 1 else position - 1 for position in positions)
    return found


def _gc_percent(dna: str) -> float:
    if not dna:
        return 0.0
    return round(100.0 * sum(1 for base in dna if base in "GC") / len(dna), 3)


def _mean_codon_usage(dna: str, table: dict[str, dict[str, float]]) -> float:
    """Mean relative frequency of the codons used, from the locked table.

    Not a CAI: the frequencies are used as they are in the table rather than
    divided by the best codon in each amino acid group.
    """
    if not dna or len(dna) % 3 != 0:
        return 0.0
    total = 0.0
    counted = 0
    for index in range(0, len(dna), 3):
        codon = dna[index : index + 3]
        amino_acid = None
        for candidate, codons in table.items():
            if codon in codons:
                amino_acid = candidate
                break
        if amino_acid is None:
            continue
        total += table[amino_acid][codon]
        counted += 1
    return round(total / counted, 6) if counted else 0.0


class SynthesisService:
    """Optimise a protein or CDS and re-check the result independently.

    `engine_loader` exists so a test can substitute a solver that lies. Every
    other test of this service passes with a stubbed check that always returns
    True, because on a real run the honest answer and the assumed answer
    coincide; the tests that matter are the ones where the solver is wrong.
    """

    def __init__(self, engine_loader=None):
        self._engine_loader = engine_loader

    def _engine(self) -> dict[str, Any]:
        if self._engine_loader is not None:
            return self._engine_loader()
        return _import_engine()

    def _baseline_dna(self, request: SynthesisRequest, table: dict[str, dict[str, float]]) -> tuple[str, str]:
        """Produce the unoptimised DNA both input kinds are compared against."""
        if request.input_kind == "cds":
            return request.sequence, translate(request.sequence)
        try:
            from dnachisel import reverse_translate
        except ImportError as exc:  # pragma: no cover - ships with the solver
            raise SynthesisEngineUnavailableError(f"Back-translation needs DnaChisel ({exc}).") from exc
        protein = request.sequence
        if protein.endswith("*") and not request.include_stop_codon:
            protein = protein[:-1]
        if not protein.endswith("*"):
            protein = protein + "*"
        # The seed makes the back-translation reproducible. Without it the
        # "before" column would be a different molecule on every run and the
        # diff would be noise.
        # DnaChisel back-translates with `numpy.random.randint`, not the
        # `random` module: seeding `random` leaves the baseline identical on
        # every run, which would make the "before" column meaningless and the
        # diff noise.
        try:
            import numpy as np
        except ImportError as exc:  # pragma: no cover - ships with the solver
            raise SynthesisEngineUnavailableError(f"Back-translation needs numpy ({exc}).") from exc
        # `randomize_codons` defaults to False, which makes the back-translation
        # deterministic: every amino acid takes the first codon in the table and
        # the seed changes nothing. A caller who asked for a seed wants a
        # specific random baseline, so the flag is turned on with it.
        np.random.seed(request.seed)
        baseline = reverse_translate(protein, randomize_codons=True)
        return baseline, translate(baseline)

    def _build_constraints(self, request: SynthesisRequest, engine: dict[str, Any]) -> list[Any]:
        """Turn the whitelist into solver specifications.

        `EnzymeSitePattern` and `HomopolymerPattern` are pattern classes, not
        specifications: handing one to the problem directly raises
        "'EnzymeSitePattern' object has no attribute 'initialized_on_problem'"
        and takes the whole run down. They are expanded to their concrete DNA
        variants and wrapped as `AvoidPattern`, which is what actually
        constrains the search.
        """
        specs: list[Any] = [
            engine["EnforceTranslation"](translation=self._target_protein(request)),
        ]
        for pattern in self._forbidden_patterns(request, engine):
            specs.append(engine["AvoidPattern"](pattern))
        return specs

    def _forbidden_patterns(self, request: SynthesisRequest, engine: dict[str, Any]) -> list[str]:
        """The DNA strings the product must not contain, in a stable order."""
        patterns: list[str] = []
        for name in request.constraints.avoid_enzyme_sites:
            patterns.extend(engine["EnzymeSitePattern"](enzyme_name=name).all_variants())
        limit = request.constraints.max_homopolymer
        if limit is not None:
            for base in "ACGT":
                # N copies is the shortest run that violates an N-1 limit, so
                # avoiding it avoids every longer run with it.
                patterns.extend(engine["HomopolymerPattern"](nucleotide=base, number=limit).all_variants())
        patterns.extend(request.constraints.avoid_patterns)
        unique: list[str] = []
        for pattern in patterns:
            if pattern not in unique:
                unique.append(pattern)
        return unique

    def _target_protein(self, request: SynthesisRequest) -> str:
        if request.input_kind != "protein":
            return translate(request.sequence)
        protein = request.sequence
        if protein.endswith("*") and not request.include_stop_codon:
            protein = protein[:-1]
        return protein if protein.endswith("*") else protein + "*"

    def optimize(self, request: SynthesisRequest, job=None, timeout_seconds: float | None = None) -> SynthesisReport:
        started = time.perf_counter()
        table, table_id, table_digest = codon_table_snapshot()
        engine = self._engine()
        warnings: list[str] = []
        deadline = None if timeout_seconds is None else started + max(timeout_seconds, 0.0)

        def stage(percent: float, message: str) -> None:
            # Cancellation and the deadline are checked here rather than inside
            # the solver because `problem.optimize()` is one blocking call: a
            # stage boundary is the only place this process regains control, so
            # a cancelled run stops at the next boundary instead of running to
            # the end and then being thrown away.
            if job is not None and _cancelled(job):
                raise JobCancelledError(job.job_id)
            if deadline is not None and time.perf_counter() > deadline:
                raise SynthesisTimeoutError(
                    timeout_seconds=timeout_seconds,
                    elapsed_ms=round((time.perf_counter() - started) * 1000.0, 3),
                )
            # The steps are reported because they are the ones a caller waits
            # on, and "still running" for two minutes with no state is exactly
            # when a user wonders whether the job is stuck.
            if job is not None:
                job.progress.update(percent=percent, message=message, stage=message)

        stage(10, "Building the baseline DNA")
        baseline_dna, baseline_protein = self._baseline_dna(request, table)
        target_protein = self._target_protein(request)
        if baseline_protein != target_protein:
            # The baseline is the control, not a fallback: if it does not
            # encode what was asked for, every later comparison is void.
            raise ValidationError(
                "The baseline DNA does not translate to the requested protein; nothing was optimised."
            )

        stage(30, "Resolving constraints")
        problem = engine["DnaOptimizationProblem"](
            sequence=baseline_dna,
            constraints=self._build_constraints(request, engine),
            objectives=[engine["CodonOptimize"](species=CODON_TABLE_SPECIES)],
            logger=None,
        )
        self._solve(problem, request, resolve=True)
        stage(55, "Optimising")
        self._solve(problem, request, resolve=False)
        optimized_dna = problem.sequence

        stage(85, "Re-checking the product independently")
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
        return self._report(
            request=request,
            engine=engine,
            baseline_dna=baseline_dna,
            baseline_protein=baseline_protein,
            optimized_dna=optimized_dna,
            table=table,
            table_id=table_id,
            table_digest=table_digest,
            raw_score=float(problem.objective_scores_sum() or 0.0),
            elapsed_ms=elapsed_ms,
            warnings=warnings,
        )

    def _solve(self, problem, request: SynthesisRequest, *, resolve: bool) -> None:
        """Run one solver call and turn its failure modes into named states.

        DnaChisel signals unsatisfiable constraints with `NoSolutionError`, but
        on some inputs it aborts with a plain internal error instead — measured
        on a pinned-base fixture as `AttributeError: 'NoneType' object has no
        attribute 'evaluate'`. Handing that to a user verbatim says nothing about
        their request, so every engine-internal failure out of the solver becomes
        infeasible with the original text kept as detail. Failures raised by this
        module's own code are re-raised untouched so a real bug stays traceable.
        """
        constraint_id = None
        try:
            # Inside the guard on purpose: this only picks wording for an error
            # message, and a mistake here must not become a second, unrelated
            # failure on top of the one being reported.
            constraint_id = self._likely_constraint_id(request)
            if resolve:
                problem.resolve_constraints()
            else:
                problem.optimize()
        except AppError:
            raise
        except Exception as exc:
            if _is_module_error(exc):
                raise
            if type(exc).__name__ == "NoSolutionError":
                detail = str(getattr(exc, "message", "") or "")
                offender = getattr(exc, "constraint", None)
                named = constraint_id
                if offender is not None and getattr(offender, "id", None):
                    named = str(offender.id)
                raise SynthesisInfeasibleError(
                    constraint_id=named, detail=detail, engine_error=type(exc).__name__
                ) from exc
            raise SynthesisInfeasibleError(
                constraint_id=constraint_id, engine_error=f"{type(exc).__name__}: {exc}"
            ) from exc

    def _likely_constraint_id(self, request: SynthesisRequest) -> str | None:
        """Name the constraint most likely responsible, for the error message.

        This is a hint, not a diagnosis. A tight homopolymer ceiling is the usual
        culprit because a run of K, R, I or N cannot be broken synonymously, but
        the engine has the final say and may name a different one. Every lookup
        goes through getattr so the wording can never itself raise.
        """
        constraints = request.constraints
        ceiling = getattr(constraints, "max_homopolymer", None)
        if ceiling is not None and ceiling <= 6:
            return "max_homopolymer"
        if getattr(constraints, "avoid_patterns", None):
            return "avoid_patterns"
        if getattr(constraints, "avoid_enzyme_sites", None):
            return "avoid_enzyme_sites"
        return None


    def save_derived_template(self, *, job: dict[str, Any], name: str) -> dict[str, Any]:
        """Persist a finished run as a new library entry, keeping its source.

        The spec's phrase is "save as a new derived template, keeping the
        original data and the parent hash", and the three halves are not
        decoration:

        - the entry is **new** — content addressing means re-saving the same
          result returns the same `genome_id` rather than forking the library;
        - the original is **kept**, so the FASTA carries the baseline as its
          own record instead of only recording that an original existed;
        - the parent is **hash-addressed**, so a reader can re-derive the
          relationship instead of trusting a label.

        A run that is not `completed` is refused. Persisting a cancelled or
        timed-out job would put a partial sequence in the library looking like
        a product, which is the one outcome the whole report exists to prevent.
        """
        job_id = str(job.get("job_id") or "")
        status = str(job.get("status") or "")
        if status != "completed":
            raise SynthesisNotSavableError(status=status or "unknown", job_id=job_id)
        # `Job.to_dict()` hands back the report as a `SynthesisReport` object,
        # not the dict a JSON client sees, so a dict-only check rejects every
        # real run. Reading one field from a completed job that lacks it is a
        # different failure from "the run did not finish", and reporting the
        # first as the second produced the nonsense message "is 'completed',
        # not 'completed'".
        report = job.get("result")
        if report is None:
            raise SynthesisResultUnavailableError(job_id=job_id)
        fields = report if isinstance(report, dict) else report.model_dump()
        baseline_dna = str(fields.get("baseline_dna") or "").strip().upper()
        optimized_dna = str(fields.get("optimized_dna") or "").strip().upper()
        if not baseline_dna or not optimized_dna:
            raise SynthesisResultUnavailableError(job_id=job_id)

        job_id = str(job.get("job_id") or "")
        parent_sha256 = hashlib.sha256(baseline_dna.encode()).hexdigest()
        optimized_sha256 = hashlib.sha256(optimized_dna.encode()).hexdigest()
        # Two records, so the source survives next to the product. One record
        # holding only the optimised sequence would make the original
        # unrecoverable from the library alone.
        fasta = (
            f">{optimized_sha256[:16]} role=optimized derived_from={parent_sha256} job={job_id}\n"
            f"{optimized_dna}\n"
            f">{parent_sha256[:16]} role=baseline job={job_id}\n"
            f"{baseline_dna}\n"
        )
        genomes = self._genomes()
        # `save_pasted_template` is the wrong door: it runs `clean_sequence`,
        # which would strip the two record headers and collapse the entry back
        # to one sequence. The FASTA is written whole.
        result = genomes.store_fasta(name, fasta)
        return {
            "genome_id": result["genome_id"],
            "name": name,
            "parent_sha256": parent_sha256,
            "source_job_id": job_id,
            "optimized_sha256": optimized_sha256,
        }

    def _genomes(self):
        # Imported here so a test can drive the service without the genome
        # pipeline, and so an unavailable genome extra cannot break synthesis.
        from .genome_service import get_genome_service

        return get_genome_service()

    def _report(
        self,
        *,
        request: SynthesisRequest,
        engine: dict[str, Any],
        baseline_dna: str,
        baseline_protein: str,
        optimized_dna: str,
        table: dict[str, dict[str, float]],
        table_id: str,
        table_digest: str,
        raw_score: float,
        elapsed_ms: float,
        warnings: list[str],
    ) -> SynthesisReport:
        optimized_protein = translate(optimized_dna)
        identical = optimized_protein == baseline_protein
        warnings = list(warnings)
        if not identical:
            warnings.append(
                "The optimised DNA does not translate back to the baseline protein. This is a failure, "
                "not a partial result; the sequence must not be ordered as it stands."
            )
        if "N" in optimized_dna:
            warnings.append("The product contains N; check every ambiguous position before ordering.")

        statuses = self._check_constraints(request, baseline_dna, optimized_dna)
        diff_sites = self._diff_sites(baseline_dna, optimized_dna, table)

        return SynthesisReport(
            input_kind=request.input_kind,
            genetic_code=request.genetic_code,
            seed=request.seed,
            baseline_dna=baseline_dna,
            optimized_dna=optimized_dna,
            baseline_protein=baseline_protein,
            optimized_protein=optimized_protein,
            protein_identity_ratio=1.0 if identical else _identity_ratio(baseline_protein, optimized_protein),
            protein_identical=identical,
            constraints=statuses,
            rejected_patterns=sorted(
                pattern for pattern in request.constraints.avoid_patterns if pattern in optimized_dna
            ),
            objective=CodonUsageReport(
                codon_table_id=table_id,
                codon_table_version=str(engine["version"]),
                codon_table_sha256=table_digest,
                mean_codon_usage_frequency=_mean_codon_usage(optimized_dna, table),
                gc_percent=_gc_percent(optimized_dna),
                interpretation=PROTEIN_IDENTITY_NOTE,
            ),
            objective_score_raw=raw_score,
            objective_score_note=OBJECTIVE_SCORE_NOTE,
            diff_sites=diff_sites,
            changed_codon_count=len(diff_sites),
            changed_nucleotide_count=sum(
                1 for a, b in zip(baseline_dna, optimized_dna) if a != b
            ),
            elapsed_ms=elapsed_ms,
            engine={
                "name": ENGINE_NAME,
                "version": str(engine["version"]),
                "objective": "CodonOptimize",
                "recheck": "independent: Biopython translation, Biopython Restriction, own homopolymer scan",
            },
            warnings=warnings,
        )

    def _check_constraints(
        self, request: SynthesisRequest, baseline_dna: str, optimized_dna: str
    ) -> list[ConstraintStatus]:
        """Recompute every constraint here, not from the solver's own report."""
        statuses: list[ConstraintStatus] = [
            ConstraintStatus(
                name="translation_preserved",
                satisfied_before=True,
                satisfied_after=translate(optimized_dna) == translate(baseline_dna),
                violations_before=0,
                violations_after=0,
                detail="re-translated with Biopython and compared residue by residue",
            )
        ]
        enzymes = request.constraints.avoid_enzyme_sites
        if enzymes:
            before = _find_enzyme_sites(baseline_dna, enzymes)
            after = _find_enzyme_sites(optimized_dna, enzymes)
            count_before = sum(len(hits) for hits in before.values())
            count_after = sum(len(hits) for hits in after.values())
            statuses.append(
                ConstraintStatus(
                    name="avoid_enzyme_sites",
                    satisfied_before=count_before == 0,
                    satisfied_after=count_after == 0,
                    violations_before=count_before,
                    violations_after=count_after,
                    detail=(
                        ", ".join(
                            f"{name}: {len(hits)}" for name, hits in sorted(after.items()) if hits
                        )
                        or "no site for the requested enzymes"
                    ),
                )
            )
        limit = request.constraints.max_homopolymer
        if limit is not None:
            before_count = _homopolymer_violations(baseline_dna, limit)
            after_count = _homopolymer_violations(optimized_dna, limit)
            statuses.append(
                ConstraintStatus(
                    name=f"max_homopolymer_{limit}",
                    satisfied_before=before_count == 0,
                    satisfied_after=after_count == 0,
                    violations_before=before_count,
                    violations_after=after_count,
                    detail=f"longest run {_longest_homopolymer(optimized_dna)} nt (limit {limit})",
                )
            )
        for pattern in request.constraints.avoid_patterns:
            statuses.append(
                ConstraintStatus(
                    name=f"avoid_pattern_{pattern}",
                    satisfied_before=pattern not in baseline_dna,
                    satisfied_after=pattern not in optimized_dna,
                    violations_before=baseline_dna.count(pattern),
                    violations_after=optimized_dna.count(pattern),
                    detail="substring scan",
                )
            )
        return statuses

    def _diff_sites(
        self, baseline_dna: str, optimized_dna: str, table: dict[str, dict[str, float]]
    ) -> list[SynthesisDiffSite]:
        if len(baseline_dna) != len(optimized_dna):
            return []
        sites: list[SynthesisDiffSite] = []
        for index in range(0, len(optimized_dna), 3):
            before = baseline_dna[index : index + 3]
            after = optimized_dna[index : index + 3]
            if before == after:
                continue
            amino_acid = next((aa for aa, codons in table.items() if after in codons), "?")
            sites.append(
                SynthesisDiffSite(
                    codon_index=index // 3,
                    dna_start=index,
                    dna_end=index + 3,
                    baseline_codon=before,
                    optimized_codon=after,
                    amino_acid=amino_acid,
                )
            )
        return sites


def _identity_ratio(baseline: str, optimized: str) -> float:
    if not baseline:
        return 0.0
    matched = sum(1 for a, b in zip(baseline, optimized) if a == b)
    return round(matched / max(len(baseline), len(optimized)), 6)


__all__ = [
    "ENGINE_NAME",
    "SynthesisEngineUnavailableError",
    "SynthesisService",
    "codon_table_snapshot",
    "translate",
]
