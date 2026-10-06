"""Schemas for codon and synthesis optimisation.

Two input kinds, because they are different requests: a protein has to be
back-translated (so a seed and a table version are part of the answer), while a
CDS already exists and is only being rewritten.

The constraint block is a declarative whitelist, not a place to pass behaviour.
The request can say "avoid these enzymes" and "hold homopolymers under N"; it
cannot carry a Python expression, and there is no `extra_args` escape hatch. A
synthesis run is long enough that arbitrary caller-supplied logic inside the
solver would be a much larger surface than the feature needs.

What this contract does not claim: the objective is DnaChisel's
`CodonOptimize` score, reported as the raw number it is. It is not a CAI, not
an expression probability, and not a per-codon index — the report says so in
the payload rather than leaving the reader to guess from a number between 0
and 1.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# DnaChisel solves a protein or a CDS; anything longer is a sequencing project,
# not a codon-optimisation request, and a much bigger memory bill.
MAX_SYNTHESIS_INPUT_LENGTH = 30_000
MAX_AVOID_ENZYMES = 32

# Only the standard table is offered. Every other table needs its own lock-down
# and offline acceptance; being loadable by a library is not the same as being
# correct for a synthesis order.
SUPPORTED_GENETIC_CODES = ("standard",)

_AMBIGUOUS_BASES = set("NRYKMSWBDHVX")
_AMINO_ACIDS = set("ACDEFGHIKLMNPQRSTVWY*")
_TERMINAL_STOP = "*"


class SynthesisConstraints(BaseModel):
    """The whitelist. Anything not here is not expressible in the request."""

    # Named enzymes whose recognition sites must not appear. Empty means "no
    # enzyme constraint", which is the default: picking a vendor's default
    # enzyme panel here would be a claim about synthesis difficulty that this
    # code has not verified.
    avoid_enzyme_sites: list[str] = Field(default_factory=list, max_length=MAX_AVOID_ENZYMES)
    # Longest run of one base allowed anywhere in the product.
    max_homopolymer: int | None = Field(default=None, ge=4, le=12)
    # Exact substrings to keep out, e.g. a troublesome repeat the caller already
    # knows about. ACGT only; IUPAC is not a constraint language here.
    avoid_patterns: list[str] = Field(default_factory=list, max_length=16)

    @field_validator("avoid_enzyme_sites")
    @classmethod
    def _clean_enzymes(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for name in value:
            normalized = name.strip()
            if not normalized:
                raise ValueError("enzyme names must not be empty")
            if len(normalized) > 64:
                raise ValueError(f"enzyme name {normalized!r} is too long")
            if normalized not in cleaned:
                cleaned.append(normalized)
        return cleaned

    @field_validator("avoid_patterns")
    @classmethod
    def _clean_patterns(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in value:
            pattern = "".join(raw.split()).upper()
            if not pattern:
                raise ValueError("patterns must not be empty")
            if len(pattern) > 40:
                raise ValueError("pattern is too long")
            unexpected = sorted({base for base in pattern if base not in "ACGTN"})
            if unexpected:
                raise ValueError(f"pattern must be ACGTN; found {''.join(unexpected)}")
            if pattern not in cleaned:
                cleaned.append(pattern)
        return cleaned

    def is_empty(self) -> bool:
        return not (self.avoid_enzyme_sites or self.max_homopolymer or self.avoid_patterns)


class SynthesisRequest(BaseModel):
    """Optimise a protein into DNA, or rewrite a CDS without changing it."""

    input_kind: Literal["protein", "cds"]
    sequence: str = Field(..., min_length=1, max_length=MAX_SYNTHESIS_INPUT_LENGTH)
    genetic_code: str = "standard"
    # Required for `protein`: the back-translation is random without it, and a
    # result nobody can reproduce is not a result.
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    constraints: SynthesisConstraints = Field(default_factory=SynthesisConstraints)
    # Whether a trailing stop is part of the product. A protein ending in `*`
    # already carries one, and asking for two is a different molecule.
    include_stop_codon: bool = True

    @model_validator(mode="after")
    def _check(self):
        if self.genetic_code not in SUPPORTED_GENETIC_CODES:
            raise ValueError(
                f"genetic_code {self.genetic_code!r} is not available; "
                f"this build supports {', '.join(SUPPORTED_GENETIC_CODES)}"
            )
        if self.input_kind == "protein" and self.seed is None:
            raise ValueError("a protein must be back-translated, which needs an explicit seed")
        self.sequence = "".join(self.sequence.split()).upper()
        if self.input_kind == "protein":
            unexpected = sorted(set(self.sequence) - _AMINO_ACIDS)
            if unexpected:
                # A gap in a protein is missing information. Padding it with a
                # random residue would produce a plausible-looking molecule that
                # is not the one that was asked for.
                raise ValueError(
                    f"protein contains characters outside the 20 amino acids and '*': {''.join(unexpected)}"
                )
            internal_stops = [i for i, residue in enumerate(self.sequence[:-1]) if residue == _TERMINAL_STOP]
            if internal_stops:
                raise ValueError(
                    f"protein has a stop at position {internal_stops[0]} that is not the last residue; "
                    "this is more than one coding sequence"
                )
            if self.sequence.endswith(_TERMINAL_STOP) and not self.include_stop_codon:
                raise ValueError("the protein already ends with '*'; it cannot also be asked to drop the stop")
        else:
            unexpected = sorted(set(self.sequence) - set("ACGTN"))
            if unexpected:
                raise ValueError(f"CDS contains bases outside ACGTN: {''.join(unexpected)}")
            if len(self.sequence) % 3 != 0:
                raise ValueError(
                    f"CDS length {len(self.sequence)} is not a multiple of 3, so it is not a whole number "
                    "of codons; truncating it would drop bases the caller did not choose to drop"
                )
            if not self.sequence:
                raise ValueError("CDS is empty")
        return self

    def ambiguous_count(self) -> int:
        return sum(1 for base in self.sequence.upper() if base in _AMBIGUOUS_BASES)


class ConstraintStatus(BaseModel):
    """One constraint, measured before and after by an independent check."""

    name: str
    satisfied_before: bool
    satisfied_after: bool
    violations_before: int
    violations_after: int
    detail: str = ""


class CodonUsageReport(BaseModel):
    """Raw numbers about the sequence, with no interpretation attached.

    `mean_codon_usage_frequency` is the mean of the per-codon relative
    frequencies in the locked table, nothing more. It is not a CAI: the values
    are not divided by the group's most frequent codon. It is not an expression
    probability. Both are stated in `interpretation` so a reader does not have
    to know the difference to be misled by the number.
    """

    codon_table_id: str
    codon_table_version: str
    codon_table_sha256: str
    mean_codon_usage_frequency: float
    gc_percent: float
    interpretation: str


class SynthesisDiffSite(BaseModel):
    """One codon that differs between the baseline and the product."""

    codon_index: int
    dna_start: int
    dna_end: int
    baseline_codon: str
    optimized_codon: str
    amino_acid: str


class SynthesisReport(BaseModel):
    status: Literal["completed"] = "completed"
    input_kind: Literal["protein", "cds"]
    genetic_code: str
    seed: int | None
    baseline_dna: str
    optimized_dna: str
    baseline_protein: str
    optimized_protein: str
    # The one number that has to be 100% or the run is a failure, not a partial
    # success. It is recomputed here from the product, not taken from the solver.
    protein_identity_ratio: float
    protein_identical: bool
    constraints: list[ConstraintStatus]
    rejected_patterns: list[str]
    objective: CodonUsageReport
    objective_score_raw: float
    objective_score_note: str
    diff_sites: list[SynthesisDiffSite]
    changed_codon_count: int
    changed_nucleotide_count: int
    elapsed_ms: float
    engine: dict
    warnings: list[str] = Field(default_factory=list)


class SynthesisJobResponse(BaseModel):
    job_id: str
    status: str
    input_kind: str
    genetic_code: str
    seed: int | None


class SynthesisTemplateRequest(BaseModel):
    """Display name for the derived library entry.

    Validated by the genome service, which owns the naming rules; the length
    bound here only keeps an unbounded string out of the log.
    """
    name: str = Field(..., min_length=1, max_length=200)


class SynthesisTemplateResponse(BaseModel):
    genome_id: str
    name: str
    # SHA-256 of the sequence this entry was derived from. Content addressing
    # means the lineage is re-derivable, not something a reader has to trust.
    parent_sha256: str
    source_job_id: str
    optimized_sha256: str
