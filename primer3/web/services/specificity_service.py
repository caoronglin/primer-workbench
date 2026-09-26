"""Primer specificity checking service."""
from __future__ import annotations

import logging
from typing import Any

from ..errors import ValidationError
from ..genome import (
    index_source_matches,
    load_index,
    read_sequence,
)
from ..repositories.upload_repository import UploadRepository, get_upload_repository
from .sequence_service import clean_sequence
from .sequence_service import reverse_complement as _rc

logger = logging.getLogger(__name__)

# Standard Tm fallback is only used when the Primer3 thermo engine is unavailable
# or when an ambiguous primer cannot receive an exact nearest-neighbor Tm.
def _estimate_tm(seq: str) -> float:
    """Conservative display fallback; exact results come from Primer3."""
    if not seq:
        return 0.0
    s = seq.upper()
    a, t, c, g = (s.count(base) for base in "ATCG")
    n = a + t + c + g
    if n == 0:
        return 0.0
    if n < 14:
        return float(2 * (a + t) + 4 * (c + g))
    return round(64.9 + 41.0 * ((c + g - 16.4) / n), 1)


IUPAC_BASES = {
    "A": set("A"), "C": set("C"), "G": set("G"), "T": set("T"),
    "R": set("AG"), "Y": set("CT"), "S": set("GC"), "W": set("AT"),
    "K": set("GT"), "M": set("AC"), "B": set("CGT"), "D": set("AGT"),
    "H": set("ACT"), "V": set("ACG"), "N": set("ACGT"),
}
VALID_IUPAC = set(IUPAC_BASES)
THERMO_BASES = set("ACGT")


def _base_matches(observed: str, expected: str) -> bool:
    """Match IUPAC primer/template symbols, with N as a wildcard."""
    return bool(IUPAC_BASES.get(observed, set()) & IUPAC_BASES.get(expected, set()))


def _mismatch_positions(window: str, primer: str, strand: str) -> list[int]:
    """Compare in the primer's 5′→3′ orientation for correct 3′ evidence."""
    if strand == "-":
        window = _rc(window)
        primer = _rc(primer)
    length = max(len(window), len(primer))
    return [
        index for index in range(length)
        if index >= len(window) or index >= len(primer) or not _base_matches(primer[index], window[index])
    ]


def _find_binding_sites(
    template: str,
    primer: str,
    max_mismatches: int = 0,
    strand: str = "+",
    limit: int | None = None,
    min_start: int = 0,
    max_start: int | None = None,
) -> list[dict[str, Any]]:
    """Find binding sites and preserve mismatch/3′-seed evidence."""
    sites: list[dict[str, Any]] = []
    plen = len(primer)
    tlen = len(template)
    if plen == 0 or tlen < plen:
        return sites
    p_up = primer.upper()
    seed_length = min(5, plen)
    first_start = max(0, int(min_start))
    last_start = tlen - plen + 1 if max_start is None else min(tlen - plen + 1, int(max_start))
    for i in range(first_start, max(first_start, last_start)):
        window = template[i:i + plen].upper()
        mismatch_positions = _mismatch_positions(window, p_up, strand)
        if len(mismatch_positions) > max_mismatches:
            continue
        # mismatch_positions are already in the primer 5′→3′ orientation,
        # including for a minus-strand binding window.
        seed_positions = [position for position in mismatch_positions if position >= plen - seed_length]
        sites.append({
            "start": i,
            "end": i + plen,
            "strand": strand,
            "mismatches": len(mismatch_positions),
            "mismatch_rate": round(len(mismatch_positions) / plen, 4),
            "mismatch_positions": mismatch_positions,
            "three_prime_seed_length": seed_length,
            "three_prime_seed_mismatches": len(seed_positions),
            "three_prime_terminal_mismatch": (
                plen - 1 in mismatch_positions
            ),
            "three_prime_seed_exact": not seed_positions,
            "seq": window,
        })
        if limit is not None and len(sites) >= limit:
            break
    return sites



def _find_all_occurrences(sequence: str, needle: str, limit: int = 200) -> list[int]:
    positions: list[int] = []
    if not needle:
        return positions
    start = 0
    while len(positions) < limit:
        idx = sequence.find(needle, start)
        if idx == -1:
            break
        positions.append(idx)
        start = idx + 1
    return positions


def _progress(job, **kwargs):
    if job is not None and hasattr(job, "progress"):
        job.progress.update(**kwargs)
    if job is not None and hasattr(job, "cancellation_token"):
        job.cancellation_token.check()


class SpecificityService:
    """Checks primer specificity against templates and genomes."""

    def __init__(self, upload_repo: UploadRepository | None = None, thermo_service=None):
        self._uploads = upload_repo or get_upload_repository()
        if thermo_service is None:
            from .thermo_service import get_thermo_service
            thermo_service = get_thermo_service()
        self._thermo = thermo_service

    def check_local_single(
        self,
        primer_seq: str,
        template_seq: str,
        max_mismatches: int = 0,
    ) -> dict[str, Any]:
        """Scan both strands and report exact 3′-seed mismatch evidence."""
        primer = clean_sequence(primer_seq)
        template = clean_sequence(template_seq)
        if not primer:
            raise ValidationError("Primer sequence is empty")
        if not template:
            raise ValidationError("Template sequence is empty")

        mismatch_limit = max(0, min(5, int(max_mismatches)))
        invalid_primer = sorted(set(primer) - VALID_IUPAC)
        invalid_template = sorted(set(template) - VALID_IUPAC)
        # Keep invalid symbols in place so coordinates and mismatch positions are
        # not shifted by silent deletion. They never match _base_matches.
        primer_safe = primer
        template_safe = template
        if len(primer_safe) < 4:
            raise ValidationError("Primer sequence must be at least 4 bases long")
        if not template_safe:
            raise ValidationError("Template contains no recognized DNA bases")

        def to_display_coordinates(sites: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [{**site, "start": site["start"] + 1, "end": site["end"]} for site in sites]

        # Forward strand: primer sequence is compared directly. Reverse strand
        # compares the reverse-complement binding sequence while preserving the
        # primer's own 5′→3′ coordinate for the seed metrics.
        forward_sites = to_display_coordinates(
            _find_binding_sites(template_safe, primer_safe, mismatch_limit, "+")
        )
        rc_primer = _rc(primer_safe)
        reverse_sites = to_display_coordinates(
            _find_binding_sites(template_safe, rc_primer, mismatch_limit, "-")
        )
        all_sites = forward_sites + reverse_sites

        thermo: dict[str, Any] = {}
        primer_tm = None
        tm_source = "unavailable_ambiguous"
        if not invalid_primer and set(primer_safe) <= THERMO_BASES:
            try:
                thermo = self._thermo.analyze_single(primer_safe)
                primer_tm = thermo.get("tm")
                tm_source = "primer3" if primer_tm is not None else "unavailable"
            except Exception as exc:
                logger.warning("Specificity Tm calculation failed: %s", exc)
        if primer_tm is None and not invalid_primer and set(primer_safe) <= THERMO_BASES:
            primer_tm = _estimate_tm(primer_safe)
            tm_source = "wallace_fallback"

        return {
            "binding_sites": all_sites,
            "total_sites": len(all_sites),
            "forward_sites": len(forward_sites),
            "reverse_sites": len(reverse_sites),
            "primer_tm": primer_tm,
            "primer_tm_source": tm_source,
            "primer_thermo": thermo or None,
            "primer_length": len(primer_safe),
            "template_length": len(template_safe),
            "max_mismatches": mismatch_limit,
            "three_prime_seed_length": min(5, len(primer_safe)),
            "invalid_primer_characters": invalid_primer,
            "invalid_template_characters": invalid_template,
            "removed_invalid_characters": sorted(set(invalid_primer + invalid_template)),
            "input_valid": not invalid_primer and not invalid_template,
            "matching_model": "IUPAC-compatible Hamming mismatch; N matches any base",
        }
    def local_check(
        self,
        template_sequence: str,
        pairs: list[dict[str, Any]],
        max_mismatches: int = 0,
    ) -> dict[str, Any]:
        """Check primer-pair binding sites with an explicit mismatch tolerance."""
        template = clean_sequence(template_sequence)
        if not template:
            raise ValidationError("Template sequence is empty")

        valid_bases = VALID_IUPAC
        invalid_template = sorted(set(template) - valid_bases)
        # Preserve invalid symbols in place so reported coordinates remain
        # faithful; unsupported symbols simply cannot match.
        safe_template = template
        mismatch_limit = max(0, min(5, int(max_mismatches)))

        reports = []
        for idx, pair in enumerate(pairs):
            left_seq = clean_sequence(str(pair.get("left_sequence") or pair.get("left_seq") or ""))
            right_seq = clean_sequence(str(pair.get("right_sequence") or pair.get("right_seq") or ""))

            invalid_left = sorted(set(left_seq) - valid_bases)
            invalid_right = sorted(set(right_seq) - valid_bases)
            left = left_seq
            right = right_seq

            left_sites_all = _find_binding_sites(safe_template, left, mismatch_limit, "+") if left else []
            right_binding = _rc(right) if right else ""
            right_sites_all = _find_binding_sites(safe_template, right_binding, mismatch_limit, "-") if right_binding else []
            left_sites = left_sites_all[:200]
            right_sites = right_sites_all[:200]
            left_positions = [site["start"] for site in left_sites]
            right_positions = [site["start"] for site in right_sites]

            products = []
            for lp in left_positions:
                for rp in right_positions:
                    product_size = rp + len(right_binding) - lp
                    # The reverse primer 3' end (rp) must be strictly downstream
                    # of the forward primer 3' end (lp + len(left)); overlapping
                    # or inverted primer pairs are not PCR products.
                    if rp >= lp + len(left) and product_size > 0:
                        products.append({
                            "left_start": lp,
                            "right_start": rp,
                            "product_size": product_size,
                        })
            products.sort(key=lambda p: p["product_size"])
            products = products[:200]

            warnings = []
            if invalid_template:
                warnings.append("Template contained unsupported characters; those positions cannot match.")
            if invalid_left or invalid_right:
                warnings.append("One or more primer characters are unsupported and cannot match.")
            if not left:
                warnings.append("Left primer sequence is empty.")
            if not right:
                warnings.append("Right primer sequence is empty.")
            if left and len(left_positions) == 0:
                warnings.append("Left primer not found in template.")
            if right and len(right_positions) == 0:
                warnings.append("Right primer binding site not found.")
            if len(left_positions) > 1:
                warnings.append("Left primer has multiple matches in template.")
            if len(right_positions) > 1:
                warnings.append("Right primer has multiple matches in template.")
            if left_positions and right_positions and not products:
                warnings.append("No forward-orientation amplicon found.")
            if len(products) > 1:
                warnings.append("Multiple amplicons possible.")

            status = "pass" if not warnings else "warning"
            reports.append({
                "pair_index": int(pair.get("pair_id", pair.get("pair_index", idx))),
                "left_sequence": left,
                "right_sequence": right,
                "left_match_count": len(left_sites_all),
                "right_match_count": len(right_sites_all),
                "left_positions": left_positions[:50],
                "right_positions": right_positions[:50],
                "left_sites": left_sites[:50],
                "right_sites": right_sites[:50],
                "left_sites_truncated": len(left_sites_all) > len(left_sites),
                "right_sites_truncated": len(right_sites_all) > len(right_sites),
                "left_best_three_prime_seed_mismatches": min((site["three_prime_seed_mismatches"] for site in left_sites_all), default=None),
                "right_best_three_prime_seed_mismatches": min((site["three_prime_seed_mismatches"] for site in right_sites_all), default=None),
                "invalid_template_characters": invalid_template,
                "invalid_left_characters": invalid_left,
                "invalid_right_characters": invalid_right,
                "input_valid": not invalid_template and not invalid_left and not invalid_right,
                "matching_model": "IUPAC-compatible Hamming mismatch; 5-base 3′ seed evidence",
                "max_mismatches": mismatch_limit,
                "product_count": len(products),
                "products": products[:50],
                "status": status,
                "warnings": warnings,
            })

        pass_count = sum(1 for r in reports if r["status"] == "pass")
        return {
            "status": "ok",
            "template_length": len(safe_template),
            "invalid_template_characters": invalid_template,
            "input_valid": not invalid_template and all(report.get("input_valid", True) for report in reports),
            "max_mismatches": mismatch_limit,
            "matching_model": "IUPAC-compatible Hamming mismatch; N matches any base",
            "pair_count": len(reports),
            "pass_count": pass_count,
            "warning_count": len(reports) - pass_count,
            "reports": reports,
        }

    # For backwards compat
    def check_local(
        self,
        template_sequence: str,
        pairs: list[dict[str, Any]],
        max_mismatches: int = 0,
    ) -> dict[str, Any]:
        return self.local_check(template_sequence, pairs, max_mismatches)

    def genome_check(
        self,
        genome_id: str,
        pairs: list[dict[str, Any]],
        params: dict[str, Any] | None = None,
        job=None,
    ) -> dict[str, Any]:
        """Check primer specificity against an indexed genome."""
        uploads = self._uploads
        resolver = getattr(uploads, "resolve_genome_id", None)
        if callable(resolver):
            genome_id = resolver(genome_id)

        params = params or {}
        require_unique = bool(params.get("require_unique", True))
        site_limit = max(1, int(params.get("site_limit", 500)))
        window_size = max(1, int(params.get("window_size", 1048576)))
        max_mismatches = max(0, min(5, int(params.get("max_mismatches", 0))))

        fasta_path = uploads.get_path(genome_id)
        if fasta_path is None:
            raise ValidationError(f"Genome file not found: {genome_id}")

        genome_dir = uploads.get_genome_dir(genome_id)
        index_path = genome_dir / "fasta_index.json"
        if not index_path.exists():
            raise ValidationError(f"Genome {genome_id} is not indexed. Index it first.")
        index = load_index(index_path, fasta_path)
        if not index_source_matches(index, fasta_path):
            raise ValidationError(
                f"Genome {genome_id} FASTA changed after indexing. Re-index before specificity scanning."
            )

        seqids = index.seqids()
        total_seq = len(seqids)

        pair_states = []
        for idx, pair in enumerate(pairs):
            left_seq = clean_sequence(str(pair.get("left_sequence") or pair.get("left_seq") or ""))
            right_seq = clean_sequence(str(pair.get("right_sequence") or pair.get("right_seq") or ""))
            valid = VALID_IUPAC
            left = "".join(b for b in left_seq if b in valid)
            right = "".join(b for b in right_seq if b in valid)
            pair_states.append({
                "pair_index": int(pair.get("pair_id", pair.get("pair_index", idx))),
                "left": left,
                "right": right,
                "left_rc": _rc(left) if left else "",
                "right_rc": _rc(right) if right else "",
                "left_sites": [],
                "right_sites": [],
                "left_site_count": 0,
                "right_site_count": 0,
                "products": [],
                "product_count": 0,
                "left_forward_positions": [],
                "left_forward_sites": [],
                "right_reverse_sites": [],
                "products_truncated": False,
            })

        if not pair_states:
            raise ValidationError("No primer pairs provided")

        _progress(job, percent=0, message=f"Scanning {total_seq} sequences...", stage="specificity",
                  items_total=total_seq, items_processed=0)

        max_primer_length = max(
            (len(state["left"]) for state in pair_states),
            default=1,
        )
        max_primer_length = max(
            max_primer_length,
            max((len(state["right"]) for state in pair_states), default=1),
        )
        chunk_size = max(1, min(64 * 1024 * 1024, window_size))
        overlap = max(0, max_primer_length - 1)
        total_length = 0
        for seq_i, sid in enumerate(seqids):
            entry = index.get_entry(sid)
            if entry is None:
                continue

            seq_len = entry.length
            total_length += seq_len
            for chunk_start in range(0, seq_len, chunk_size):
                chunk_end = min(seq_len, chunk_start + chunk_size)
                read_start = max(0, chunk_start - overlap)
                read_end = min(seq_len, chunk_end + overlap)
                seq_str = read_sequence(fasta_path, entry, start=read_start, end=read_end)
                _progress(job)

                for state in pair_states:
                    left = state["left"]
                    right = state["right"]

                    def scan_sites(primer: str, strand: str, remaining: int) -> list[dict[str, Any]]:
                        if not primer or remaining <= 0:
                            return []
                        local_min = chunk_start - read_start
                        local_max = chunk_end - read_start
                        sites = _find_binding_sites(
                            seq_str, primer, max_mismatches, strand,
                            limit=remaining, min_start=local_min, max_start=local_max,
                        )
                        return [
                            {**site, "start": site["start"] + read_start,
                             "end": site["end"] + read_start, "seqid": sid}
                            for site in sites
                        ]

                    def add_left_sites(sites: list[dict[str, Any]], forward: bool = False) -> None:
                        # A scan that returned exactly the number of sites it
                        # asked for hit the cap, so more sites may exist beyond
                        # it; the report must not call that evidence complete.
                        if sites and len(sites) >= site_limit - state["left_site_count"]:
                            state["left_scan_may_be_truncated"] = True
                        for site in sites:
                            if state["left_site_count"] >= site_limit:
                                state["left_scan_may_be_truncated"] = True
                                break
                            state["left_site_count"] += 1
                            if len(state["left_sites"]) < site_limit:
                                state["left_sites"].append(site)
                            if forward and len(state["left_forward_sites"]) < site_limit:
                                state["left_forward_sites"].append(site)

                    def add_right_sites(sites: list[dict[str, Any]], reverse: bool = False) -> None:
                        # See add_left_sites: a saturated scan means the site
                        # list is capped and the evidence may be incomplete.
                        if sites and len(sites) >= site_limit - state["right_site_count"]:
                            state["right_scan_may_be_truncated"] = True
                        for site in sites:
                            if state["right_site_count"] >= site_limit:
                                state["right_scan_may_be_truncated"] = True
                                break
                            state["right_site_count"] += 1
                            if len(state["right_sites"]) < site_limit:
                                state["right_sites"].append(site)
                            if reverse and len(state["right_reverse_sites"]) < site_limit:
                                state["right_reverse_sites"].append(site)

                    left_fwd_sites = scan_sites(left, "+", site_limit - state["left_site_count"])
                    add_left_sites(left_fwd_sites, forward=True)
                    left_rev_sites = scan_sites(state["left_rc"], "-", site_limit - state["left_site_count"])
                    add_left_sites(left_rev_sites)
                    right_fwd_sites = scan_sites(right, "+", site_limit - state["right_site_count"])
                    add_right_sites(right_fwd_sites)
                    right_rev_sites = scan_sites(state["right_rc"], "-", site_limit - state["right_site_count"])
                    add_right_sites(right_rev_sites, reverse=True)

            pct = min(99.0, (seq_i + 1) / total_seq * 100) if total_seq > 0 else 0
            _progress(job, percent=pct,
                      message=f"Scanned {seq_i + 1}/{total_seq} sequences ({total_length:,} bp)",
                      stage="specificity", items_processed=seq_i + 1, items_total=total_seq)

        # Pair retained forward/reverse sites after all chunks so products that
        # cross a chunk boundary are considered exactly once.
        for state in pair_states:
            left = state["left"]
            for ls in state["left_forward_sites"]:
                for rs in state["right_reverse_sites"]:
                    if state["product_count"] >= site_limit:
                        state["products_truncated"] = True
                        break
                    if rs["seqid"] != ls["seqid"] or rs["start"] < ls["start"] + len(left):
                        continue
                    product = {
                        "seqid": ls["seqid"],
                        "left_start": ls["start"],
                        "right_start": rs["start"],
                        "product_size": rs["end"] - ls["start"],
                    }
                    state["product_count"] += 1
                    state["products"].append(product)
                if state["products_truncated"]:
                    break

        reports = []
        for state in pair_states:
            warnings = []
            if not state["left"]:
                warnings.append("Left primer sequence is empty.")
            if not state["right"]:
                warnings.append("Right primer sequence is empty.")
            if state["left"] and state["left_site_count"] == 0:
                warnings.append("Left primer has no binding sites in genome.")
            if state["right"] and state["right_site_count"] == 0:
                warnings.append("Right primer has no binding sites in genome.")
            if require_unique:
                if state["left_site_count"] != 1:
                    warnings.append(f"Left primer has {state['left_site_count']} binding sites (not unique).")
                if state["right_site_count"] != 1:
                    warnings.append(f"Right primer has {state['right_site_count']} binding sites (not unique).")
                if state["product_count"] != 1:
                    warnings.append(f"Pair produces {state['product_count']} amplicons (not unique).")

            if (
                state.get("left_scan_may_be_truncated")
                or state.get("right_scan_may_be_truncated")
                or state.get("products_truncated")
            ):
                warnings.append(
                    "Specificity scan was truncated; evidence is incomplete and cannot be reported as pass."
                )
            status = "pass" if not warnings else "warning"
            reports.append({
                "pair_index": state["pair_index"],
                "left_sequence": state["left"],
                "right_sequence": state["right"],
                "max_mismatches": max_mismatches,
                "left_site_count": state["left_site_count"],
                "right_site_count": state["right_site_count"],
                "oriented_product_count": state["product_count"],
                "product_count": state["product_count"],
                "left_sites": state["left_sites"][:30],
                "right_sites": state["right_sites"][:30],
                "products": state["products"][:30],
                "left_sites_truncated": state["left_site_count"] > len(state["left_sites"]),
                "right_sites_truncated": state["right_site_count"] > len(state["right_sites"]),
                "left_sites_may_be_truncated": bool(state.get("left_scan_may_be_truncated")),
                "right_sites_may_be_truncated": bool(state.get("right_scan_may_be_truncated")),
                "products_truncated": state["product_count"] > len(state["products"]) or state.get("products_truncated", False),
                "status": status,
                "warnings": warnings,
            })

        pass_count = sum(1 for r in reports if r["status"] == "pass")

        _progress(job, percent=100, message="Specificity check complete", stage="specificity",
                  items_processed=total_seq, items_total=total_seq)

        return {
            "status": "ok",
            "genome_id": genome_id,
            "reference_count": total_seq,
            "reference_length": total_length,
            "pair_count": len(reports),
            "pass_count": pass_count,
            "warning_count": len(reports) - pass_count,
            "settings": {
                "require_unique": require_unique,
                "site_limit": site_limit,
                "max_mismatches": max_mismatches,
                "window_size": window_size,
                "chunk_size": chunk_size,
                "overlap": overlap,
            },
            "reports": reports,
        }


# Singleton
_service: SpecificityService | None = None


def get_specificity_service() -> SpecificityService:
    global _service
    if _service is None:
        _service = SpecificityService()
    return _service
