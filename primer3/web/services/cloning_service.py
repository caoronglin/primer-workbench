"""Virtual restriction digestion for the cloning check.

The enzyme library is Biopython's `Bio.Restriction`, imported lazily because it
ships as the optional `cloning` extra: when it is absent the endpoint reports
`available: false` with the import error, never an empty-but-successful
digestion.

Two rules keep the numbers honest.

* Biopython's `search()` returns "the first base of the 3' fragment", which is
  one past the top-strand cut, and it does not report which strand a site was
  read from. The coordinates here are therefore derived from the enzyme
  metadata (`fst5` measured from the 5' end of the recognition site) and then
  cross-checked against `catalyse()`, which is a different code path in the
  same library. A site whose derived cuts do not survive that cross-check is
  reported as unverified rather than confirmed.
* Type IIS enzymes cut outside their recognition site and on both strands. That
  geometry has no oracle in this repository yet, so those enzymes are
  advertised as `unverified_type_ijs` and produce no confirmed cuts.

Fragment topology is computed here rather than taken from the library, so the
circular cases (zero cuts stays circular, one cut linearises the whole molecule,
n cuts give n fragments) are covered by tests that do not need Biopython.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import NotFoundError
from ..schemas.cloning import DIGEST_COORDINATE_SYSTEM, MAX_DIGEST_SEQUENCE_LENGTH, DigestRequest, EnzymeCatalogEntry

ENGINE_NAME = "biopython-restriction"

# A cleavage event is only confirmed when the geometry has an oracle behind it;
# everything else is a capability statement, never a silent pass.
CAPABILITY_SUPPORTED = "supported"
CAPABILITY_TYPE_IJS = "unverified_type_ijs"
CAPABILITY_UNVERIFIED_GEOMETRY = "unverified_geometry"
CAPABILITY_UNCHARACTERISED = "unavailable_uncharacterised"

_AMBIGUOUS_RE = re.compile(r"[NRYKMSWBDHVX]", re.IGNORECASE)
_COORDINATE_CONTRACT = (
    "fragment and cut coordinates are 0-based half-open offsets on the submitted sequence; "
    "bottom_strand_cut = top_strand_cut + overhang"
)


class DigestUnavailableError(RuntimeError):
    """The enzyme library is not installed, or the requested name is unknown."""


@dataclass(frozen=True)
class ResolvedEnzyme:
    name: str
    site: str
    elucidate: str
    overhang: int
    overhang_sequence: str
    site_length: int
    capability: str
    cuts_both_strands_separately: bool
    cuts_outside_site: bool
    note: str
    enzyme: Any

    def public(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "site": self.site,
            "elucidate": self.elucidate,
            "overhang": self.overhang,
            "overhang_sequence": self.overhang_sequence,
            "site_length": self.site_length,
            "cuts_outside_site": self.cuts_outside_site,
            "cuts_both_strands_separately": self.cuts_both_strands_separately,
            "capability": self.capability,
            "note": self.note,
        }


def _restriction_module():
    """Import the optional enzyme library, or explain why it is missing."""
    try:
        from Bio import Restriction
    except ModuleNotFoundError as exc:
        raise DigestUnavailableError(
            "The virtual cloning check needs Biopython, which ships as the optional `cloning` "
            f"extra. Install it with `uv pip install '.[cloning]'`. Original error: {exc}"
        ) from exc
    return Restriction


def _biopython_version() -> str:
    try:
        import Bio
    except ModuleNotFoundError:  # pragma: no cover - guarded by every caller
        return "unavailable"
    return getattr(Bio, "__version__", "unknown")


def _enzyme_name(enzyme: Any) -> str:
    return str(getattr(enzyme, "__name__", enzyme))


def _describe(enzyme: Any) -> ResolvedEnzyme:
    """Classify one Biopython enzyme class.

    `cut_once`/`cut_twice` are methods, not flags, and a fair number of enzymes
    carry no characterised cut geometry at all (`fst5 is None`). Both cases are
    capability statements: an uncharacterised enzyme must never be read as "no
    sites found".
    """
    site = str(enzyme.site)
    site_length = len(site)
    fst5 = getattr(enzyme, "fst5", None)
    fst3 = getattr(enzyme, "fst3", None)
    uncharacterised = fst5 is None or fst3 is None
    if uncharacterised:
        capability = CAPABILITY_UNCHARACTERISED
        note = (
            "This library entry carries no characterised cut geometry, so this build reports "
            "neither sites nor cut coordinates for it."
        )
        cuts_twice = False
        cuts_outside = False
    else:
        # `fst5`/`fst3` are distances from the two ends of the recognition site
        # to the top-strand cut; a magnitude larger than the site means the
        # enzyme cuts outside what it recognises.
        cuts_outside = abs(int(fst5)) > site_length or abs(int(fst3)) > site_length
        cuts_twice = bool(enzyme.cut_twice())
        if cuts_twice or cuts_outside:
            capability = CAPABILITY_TYPE_IJS
            note = (
                "Type IIS enzyme: it cleaves outside its recognition site and on both strands. "
                "This build reports the capability but does not confirm cut coordinates for it."
            )
        else:
            capability = CAPABILITY_SUPPORTED
            note = (
                "Conventional Type II enzyme; cut coordinates are cross-checked against the library."
            )
    return ResolvedEnzyme(
        name=_enzyme_name(enzyme),
        site=site,
        elucidate=str(enzyme.elucidate()) if not uncharacterised else "",
        overhang=int(enzyme.ovhg) if enzyme.ovhg is not None else 0,
        overhang_sequence=str(enzyme.ovhgseq) if enzyme.ovhgseq is not None else "",
        site_length=site_length,
        capability=capability,
        cuts_both_strands_separately=cuts_twice,
        cuts_outside_site=cuts_outside,
        note=note,
        enzyme=enzyme,
    )


def resolve_enzyme(name: str) -> ResolvedEnzyme:
    """Look an enzyme up by name; an unknown name is an error, not a no-op."""
    restriction = _restriction_module()
    key = name.strip()
    enzyme = getattr(restriction, key, None)
    if enzyme is None or not hasattr(enzyme, "site"):
        # The catalogue the user sees and Biopython's spelling differ for some
        # enzymes, so try one case-insensitive pass before giving up.
        for candidate in restriction.AllEnzymes:
            if _enzyme_name(candidate).lower() == key.lower():
                enzyme = candidate
                break
    if enzyme is None or not hasattr(enzyme, "site"):
        raise DigestUnavailableError(
            f"Unknown enzyme {name!r}; the cloning check will not substitute a similar enzyme."
        )
    return _describe(enzyme)


def plan_fragments(top_cuts: Sequence[int], topology: str, length: int) -> dict[str, Any]:
    """Fragment plan for a set of top-strand cut boundaries.

    `top_cuts` are 0-based half-open offsets: the number of bases before the
    cut. Linear molecules require interior cuts only, because 0 and `length`
    are the molecule ends and treating them as cuts would invent a zero-length
    fragment. Circular molecules use the canonical 0..length-1 range and derive
    one circular fragment for zero cuts, one full-length linear fragment for a
    single cut, and n fragments for n cuts.
    """
    if topology not in ("linear", "circular"):
        raise ValueError(f"unsupported topology: {topology!r}")
    if length < 1:
        raise ValueError("sequence length must be at least 1")
    cuts = sorted({int(cut) for cut in top_cuts})
    if topology == "linear":
        for cut in cuts:
            if not 0 < cut < length:
                raise ValueError(f"linear cut {cut} is outside the molecule interior (0, {length})")
        bounds = [0, *cuts, length]
        fragments = [
            {"index": index, "start": start, "end": end, "length": end - start, "topology": "linear"}
            for index, (start, end) in enumerate(zip(bounds, bounds[1:], strict=False))
        ]
        state = "linear"
    else:
        for cut in cuts:
            if not 0 <= cut < length:
                raise ValueError(
                    f"circular cut {cut} is outside the canonical range 0..{length - 1}"
                )
        if not cuts:
            fragments = [
                {"index": 0, "start": 0, "end": length, "length": length, "topology": "circular"}
            ]
            state = "circular"
        elif len(cuts) == 1:
            only = cuts[0]
            fragments = [
                {
                    "index": 0,
                    "start": only,
                    "end": only + length,
                    "length": length,
                    "topology": "linear",
                }
            ]
            state = "linearized"
        else:
            bounds = [*cuts, cuts[0] + length]
            fragments = [
                {
                    "index": index,
                    "start": start,
                    "end": end,
                    "length": end - start,
                    "topology": "linear",
                }
                for index, (start, end) in enumerate(zip(bounds, bounds[1:], strict=False))
            ]
            state = "linear"
    return {
        "topology": topology,
        "state": state,
        "fragment_count": len(fragments),
        "fragments": fragments,
        "lengths_sum": sum(fragment["length"] for fragment in fragments),
    }


def _library_digest(enzyme: Any, sequence: str, topology: str) -> dict[str, Any]:
    """What Biopython itself produces, used as the independent cross-check.

    `catalyse()` walks a different code path from the metadata, so its fragment
    boundaries are an oracle for the coordinates derived from `fst5`. On a
    linear template those boundaries are exact cut offsets; on a circle the
    library rotates its output, so only the two invariants that no rotation can
    change — fragment count and total length — are comparable.
    """
    from Bio.Seq import Seq

    linear = topology == "linear"
    fragments = enzyme.catalyse(Seq(sequence), linear=linear)
    lengths = [len(fragment) for fragment in fragments]
    boundaries: list[int] | None = None
    if linear:
        offsets: list[int] = []
        running = 0
        for length in lengths[:-1]:
            running += length
            offsets.append(running)
        boundaries = offsets
    return {
        "fragment_count": len(lengths),
        "lengths_sum": sum(lengths),
        "boundaries": boundaries,
        "lengths": lengths,
    }


def _derive_site_cuts(enzyme: Any, sequence: str, topology: str) -> list[dict[str, Any]]:
    """Per-site cut offsets derived from the enzyme metadata.

    For a forward site the cut sits `fst5` bases from the 5' end of the
    recognition site. A reverse site is read from the other strand, so its cut
    sits the same distance from the 5' end of the reverse-complemented site,
    which starts at `start + site_length - 1`.
    """
    site_length = len(str(enzyme.site))
    sites: list[dict[str, Any]] = []
    for match in enzyme.compsite.finditer(sequence):
        start = match.start()
        group = str(match.lastgroup or "")
        forward = not group.endswith("_as")
        raw = start + int(enzyme.fst5) if forward else start + site_length - 1 - int(enzyme.fst5)
        sites.append(
            {
                "recognition_start": start,
                "recognition_end": start + site_length,
                "orientation": "forward" if forward else "reverse",
                "raw_top_strand_cut": raw,
            }
        )
    if topology == "circular":
        for site in sites:
            site["raw_top_strand_cut"] %= len(sequence)
    return sites


class CloningService:
    """Digest a pasted sequence or one stored template with an enzyme set."""

    def _enzyme_library(self):
        return _restriction_module()

    def _resolve_template(self, request: DigestRequest) -> tuple[str, dict[str, Any]]:
        if request.sequence:
            cleaned = "".join(request.sequence.split()).upper()
            if not cleaned:
                raise ValueError("sequence is empty after removing whitespace")
            unexpected = sorted({base for base in cleaned if base not in "ACGTN"})
            if unexpected:
                raise ValueError(f"sequence contains bases outside ACGTN: {''.join(unexpected)}")
            return cleaned, {"source": "pasted", "template_id": None, "seqid": None}

        from ..genome.fasta_stream import stream_sequences
        from ..repositories.upload_repository import get_upload_repository
        from .genome_service import get_genome_service

        genome_id = request.template_id
        info = get_genome_service().get_genome_info(genome_id)
        path = get_upload_repository().get_path(info.get("file_hash") or genome_id)
        if path is None:
            raise NotFoundError("Genome", genome_id)
        seqids = list(info.get("seqids") or [])
        wanted = request.seqid
        if wanted and seqids and wanted not in seqids:
            raise NotFoundError("Sequence", wanted)
        if not wanted and len(seqids) > 1:
            # Digesting "the first contig of a 30-sequence genome" would be a
            # silent guess about which plasmid the user meant.
            raise ValueError(
                f"template {genome_id} holds {len(seqids)} sequences ({', '.join(seqids[:5])}"
                f"{'...' if len(seqids) > 5 else ''}); pass seqid to choose one"
            )
        for seqid, _description, chunks in stream_sequences(path):
            if wanted and seqid != wanted:
                # 共享文件句柄：必须读完被跳过的条目，不在内存中保留它。
                for _chunk in chunks:
                    pass
                continue
            parts = []
            length = 0
            for chunk in chunks:
                length += len(chunk)
                if length > MAX_DIGEST_SEQUENCE_LENGTH:
                    raise ValueError(f"Template sequence exceeds {MAX_DIGEST_SEQUENCE_LENGTH} bases")
                parts.append(chunk)
            sequence = b"".join(parts).decode("ascii", errors="replace").upper()
            return sequence, {
                "source": "template",
                "template_id": info.get("genome_id", genome_id),
                "seqid": seqid,
            }
        raise NotFoundError("Sequence", wanted or genome_id)

    def catalog(self) -> dict[str, Any]:
        """The enzyme catalogue offered to the cloning check."""
        restriction = self._enzyme_library()
        entries = sorted(
            (EnzymeCatalogEntry(**_describe(enzyme).public()).model_dump()
             for enzyme in restriction.AllEnzymes),
            key=lambda item: item["name"],
        )
        return {
            "engine": {"name": ENGINE_NAME, "available": True, "version": _biopython_version()},
            "coordinate_system": DIGEST_COORDINATE_SYSTEM,
            "enzymes": entries,
        }

    def digest(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = DigestRequest(**payload)
        try:
            self._enzyme_library()
        except DigestUnavailableError as exc:
            # An absent enzyme library is a capability state, not an empty
            # successful digestion.
            return {
                "status": "unavailable",
                "coordinate_system": DIGEST_COORDINATE_SYSTEM,
                "engine": {"name": ENGINE_NAME, "available": False, "error": str(exc)},
                "enzymes": [],
                "warnings": [str(exc), _COORDINATE_CONTRACT],
            }
        enzymes = [resolve_enzyme(name) for name in request.enzymes]
        sequence, source = self._resolve_template(request)
        ambiguous = len(_AMBIGUOUS_RE.findall(sequence))
        return {
            "status": "completed",
            "coordinate_system": DIGEST_COORDINATE_SYSTEM,
            "source": source,
            "topology": request.topology,
            "sequence_length": len(sequence),
            "ambiguous_bases": ambiguous,
            "engine": {
                "name": ENGINE_NAME,
                "available": True,
                "version": _biopython_version(),
            },
            "enzymes": [
                self._digest_one(resolved, sequence, request.topology, ambiguous_bases=ambiguous)
                for resolved in enzymes
            ],
            "warnings": _warnings(ambiguous),
        }

    def _digest_one(
        self,
        resolved: ResolvedEnzyme,
        sequence: str,
        topology: str,
        *,
        ambiguous_bases: int,
    ) -> dict[str, Any]:
        length = len(sequence)
        payload = resolved.public()
        payload.update(
            {
                "cut_count": 0,
                "unique_site": False,
                "cuts": [],
                "fragments": [],
                "messages": [],
            }
        )
        if resolved.capability != CAPABILITY_SUPPORTED:
            payload["messages"] = [resolved.note]
            return payload

        sites = _derive_site_cuts(resolved.enzyme, sequence, topology)
        offsets = [site["raw_top_strand_cut"] for site in sites]
        if topology == "linear" and any(not 0 < cut < length for cut in offsets):
            payload["capability"] = CAPABILITY_UNVERIFIED_GEOMETRY
            payload["messages"] = [
                "a recognition site resolves its cut outside this linear molecule; this build does "
                "not confirm out-of-range geometry"
            ]
            return payload

        library = _library_digest(resolved.enzyme, sequence, topology)
        if topology == "linear":
            agrees = sorted(set(offsets)) == sorted(set(library["boundaries"] or []))
        else:
            # The library rotates circular output, so compare the two invariants
            # no rotation can change. An uncut circle still comes back as one
            # full-length piece, which is why zero cuts expect one fragment.
            expected_fragments = len(offsets) if offsets else 1
            agrees = (
                library["fragment_count"] == expected_fragments
                and library["lengths_sum"] == length
            )
        if not agrees:
            payload["capability"] = CAPABILITY_UNVERIFIED_GEOMETRY
            payload["messages"] = [
                "the enzyme library's own fragment boundaries disagree with the metadata-derived "
                "cuts; coordinates withheld"
            ]
            return payload

        plan = plan_fragments(offsets, topology=topology, length=length)
        payload["cuts"] = [
            {
                "recognition_start": site["recognition_start"],
                "recognition_end": site["recognition_end"],
                "orientation": site["orientation"],
                "top_strand_cut": cut,
                "bottom_strand_cut": cut + resolved.overhang,
                "overhang_length": resolved.overhang,
            }
            for site, cut in zip(sites, offsets, strict=True)
        ]
        payload["cut_count"] = len(offsets)
        payload["fragments"] = plan["fragments"]
        payload["fragment_plan"] = {
            "fragment_count": plan["fragment_count"],
            "lengths_sum": plan["lengths_sum"],
            "state": plan["state"],
        }
        payload["unique_site"] = len(offsets) == 1 and ambiguous_bases == 0
        if ambiguous_bases:
            payload["messages"] = [
                f"the template carries {ambiguous_bases} non-ACGT base(s), so a match there is a "
                "possibility rather than a confirmed site"
            ]
        return payload


def _warnings(ambiguous_bases: int) -> list[str]:
    warnings = [_COORDINATE_CONTRACT]
    if ambiguous_bases:
        warnings.append(
            f"{ambiguous_bases} non-ACGT base(s) present: IUPAC/N matches are reported but never "
            "counted as confirmed"
        )
    return warnings
