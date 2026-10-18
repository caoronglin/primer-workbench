"""Schemas for the virtual cloning check (restriction digestion).

Coordinate contract: every interval this contract emits is a 0-based half-open
range on the submitted sequence, matching the Primer3 region convention. GFF/GTF
1-based closed coordinates never appear here, and the payload repeats
`coordinate_system` so a client never has to guess.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# The digestion reads the whole template in memory, so it needs a bound that
# the design path already respects. Larger plasmids belong in the template
# library, which streams from disk instead.
MAX_DIGEST_SEQUENCE_LENGTH = 2_000_000
MAX_DIGEST_ENZYMES = 64

DIGEST_COORDINATE_SYSTEM = "0-based-half-open"

_AMBIGUOUS_BASES = set("NRYKMSWBDHVX")


class DigestRequest(BaseModel):
    """Digest a pasted sequence or one stored template with an enzyme set."""

    sequence: str | None = Field(default=None, max_length=MAX_DIGEST_SEQUENCE_LENGTH)
    template_id: str | None = Field(default=None, max_length=128)
    seqid: str | None = Field(default=None, max_length=200)
    topology: Literal["linear", "circular"] = "linear"
    enzymes: list[str] = Field(..., min_length=1, max_length=MAX_DIGEST_ENZYMES)

    @field_validator("enzymes")
    @classmethod
    def _clean_enzyme_names(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for name in value:
            normalized = name.strip()
            if not normalized:
                raise ValueError("enzyme names must not be empty")
            if len(normalized) > 64:
                raise ValueError(f"enzyme name {normalized!r} is too long")
            cleaned.append(normalized)
        # Keep request order but do not run the same enzyme twice.
        seen: set[str] = set()
        unique: list[str] = []
        for name in cleaned:
            key = name.lower()
            if key not in seen:
                seen.add(key)
                unique.append(name)
        return unique

    @model_validator(mode="after")
    def _exactly_one_source(self):
        has_sequence = bool(self.sequence and self.sequence.strip())
        has_template = bool(self.template_id and self.template_id.strip())
        if has_sequence == has_template:
            raise ValueError("provide exactly one of sequence or template_id")
        if has_template and not self.seqid and self.template_id and "|" in self.template_id:
            # `seqid|genome_id` is the form the genome panel hands around; accept
            # it rather than silently reading the first contig of a multi-seqid
            # template.
            seqid, _, genome_id = self.template_id.partition("|")
            if seqid and genome_id:
                self.seqid = seqid
                self.template_id = genome_id
        return self

    def ambiguous_bases(self) -> int:
        """Count non-ACGT characters; they make a match a guess, not a fact."""
        source = self.sequence or ""
        return sum(1 for base in source.upper() if base in _AMBIGUOUS_BASES)


class EnzymeCatalogEntry(BaseModel):
    """One enzyme as the catalogue reports it."""

    name: str
    site: str
    elucidate: str
    overhang: int
    overhang_sequence: str
    site_length: int
    cuts_outside_site: bool
    cuts_both_strands_separately: bool
    capability: Literal[
        "supported", "unverified_type_ijs", "unavailable_uncharacterised"
    ]
    note: str


# Outward amplification reads the circle into memory as well, and Primer3 then
# designs on the retained backbone, so the same bound applies.
MAX_OUTWARD_SEQUENCE_LENGTH = 500_000

# Primer3 is asked to place each oligo inside a window at one end of the
# retained backbone. The window bounds where a binding site may be found, not how
# long the oligo is; Primer3's own PRIMER_MIN_SIZE/PRIMER_MAX_SIZE decide that.
MAX_BINDING_WINDOW = 5_000
MIN_BINDING_WINDOW = 20
MAX_TAIL_LENGTH = 200


class OutwardDesignRequest(BaseModel):
    """Design an outward-facing pair on one circular template.

    `delete` removes the clockwise interval `[start, end)` and amplifies what is
    left; `linearize` opens the circle at a single breakpoint and amplifies the
    whole molecule. The topology is declared, never inferred from a sequence or
    a template name: guessing circularity is how a linear plasmid gets reported
    with a wrap-around amplicon.
    """

    sequence: str | None = Field(default=None, max_length=MAX_OUTWARD_SEQUENCE_LENGTH)
    template_id: str | None = Field(default=None, max_length=128)
    seqid: str | None = Field(default=None, max_length=200)
    operation: Literal["delete", "linearize"]
    start: int = Field(..., ge=0)
    end: int | None = Field(default=None, ge=0)
    forward_window: int = Field(default=60, ge=MIN_BINDING_WINDOW, le=MAX_BINDING_WINDOW)
    reverse_window: int = Field(default=60, ge=MIN_BINDING_WINDOW, le=MAX_BINDING_WINDOW)
    # Explicit 5' tails. They are written by the caller, never inferred: a tail
    # is a cloning decision (restriction site, overlap, assembly handle), and a
    # guessed one silently changes the oligo being ordered.
    forward_tail: str = Field(default="", max_length=MAX_TAIL_LENGTH)
    reverse_tail: str = Field(default="", max_length=MAX_TAIL_LENGTH)
    num_return: int = Field(default=3, ge=1, le=10)
    product_size_range: str = Field(default="", max_length=64)
    extra_args: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _exactly_one_source(self):
        has_sequence = bool(self.sequence and self.sequence.strip())
        has_template = bool(self.template_id and self.template_id.strip())
        if has_sequence == has_template:
            raise ValueError("provide exactly one of sequence or template_id")
        if self.operation == "linearize" and self.end is not None:
            raise ValueError("linearize takes a single breakpoint; it does not take an interval end")
        if self.operation == "delete" and self.end is None:
            raise ValueError("delete requires both start and end")
        if has_template and not self.seqid and self.template_id and "|" in self.template_id:
            seqid, _, genome_id = self.template_id.partition("|")
            if seqid and genome_id:
                self.seqid = seqid
                self.template_id = genome_id
        return self

    @field_validator("extra_args")
    @classmethod
    def _safe_extra_args(cls, values):
        from ..primer3_args import validate_raw_primer3_args

        validate_raw_primer3_args(values, context="extra_args")
        for key, value in values.items():
            if key.startswith("SEQUENCE_") or key in {
                "PRIMER_TASK", "PRIMER_NUM_RETURN", "PRIMER_PRODUCT_SIZE_RANGE",
                "PRIMER_PAIR_OK_REGION_LIST",
            }:
                raise ValueError(f"argument is controlled by the outward design form: {key}")
            if key == "PRIMER_FIRST_BASE_INDEX" and str(value).strip() != "0":
                raise ValueError("outward design requires PRIMER_FIRST_BASE_INDEX=0")
        return values

    @field_validator("forward_tail", "reverse_tail")
    @classmethod
    def _clean_tails(cls, value: str) -> str:
        cleaned = "".join(value.split()).upper()
        invalid = sorted({base for base in cleaned if base not in "ACGTN"})
        if invalid:
            raise ValueError(f"5' tail must be DNA bases; found {''.join(invalid)}")
        return cleaned


class OriginalSegment(BaseModel):
    """One half-open interval of the original circular molecule."""

    start: int
    end: int
    length: int


class OutwardPrimer(BaseModel):
    """One oligo, reported both on the backbone and on the original circle."""

    strand: Literal["forward", "reverse"]
    # Backbone coordinates are 0-based half-open on the retained backbone; the
    # circle segments are the same bases after the rotation is undone.
    backbone_start: int
    backbone_end: int
    original_segments: list[OriginalSegment]
    annealing_seq: str
    oligo: str
    tail: str = ""
    gc_percent: float = 0.0
    tm: float = 0.0


class OutwardPair(BaseModel):
    """One outward-facing pair and the stretch it actually amplifies."""

    pair_id: int
    forward: OutwardPrimer
    reverse: OutwardPrimer
    # The amplified stretch on the original circle. Two segments when it wraps
    # the origin; it is never flattened into one start/end pair.
    amplicon_segments: list[OriginalSegment]
    amplicon_length: int
    retained_length: int
    covers_whole_backbone: bool


class OutwardTransformation(BaseModel):
    """What the circle was turned into before Primer3 saw it."""

    operation: Literal["delete", "linearize"]
    rotation_origin: int
    sequence_length: int
    deleted_length: int
    retained_length: int
    deleted_start: int
    deleted_end: int


class OutwardDesignResponse(BaseModel):
    status: Literal["completed"] = "completed"
    coordinate_system: Literal["0-based-half-open"] = DIGEST_COORDINATE_SYSTEM
    topology: Literal["circular"] = "circular"
    source: dict
    transformation: OutwardTransformation
    pairs: list[OutwardPair]
    # Compatibility field for older clients. Current constrained designs fail
    # on any out-of-window engine result rather than returning filtered pairs.
    rejected_candidates: list[dict] = Field(default_factory=list)
    # The service sets this only after applying the engine's four-value windows
    # and independently verifying every returned binding interval.
    position_constraint_enforced: bool = False
    position_constraint_note: str = ""
    # True when the retained backbone is exactly what gets amplified. It is not
    # automatic: a binding site may sit away from the window edge, and then the
    # product is shorter than the backbone.
    amplicon_covers_backbone: bool
    product_size_range: str = ""
    warnings: list[str] = Field(default_factory=list)
