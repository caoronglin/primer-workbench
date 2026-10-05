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
