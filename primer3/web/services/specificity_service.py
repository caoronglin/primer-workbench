"""Primer specificity checking service."""
from __future__ import annotations

import logging
from typing import Any

from ..errors import ValidationError
from ..genome import (
    load_index, read_sequence,
)
from ..repositories.upload_repository import UploadRepository, get_upload_repository
from .sequence_service import clean_sequence, reverse_complement as _rc

logger = logging.getLogger(__name__)

# Standard nearest-neighbor Tm approximation (simple Wallace rule + %GC adjustment)
# For a more accurate Tm we'd use primer3 thermo, but a local estimate is fine for display.
def _estimate_tm(seq: str) -> float:
    """Rough Tm estimate using the nearest-neighbor approximation (SantaLucia).
    Uses a simplified formula: Tm = 64.9 + 41*(C+G-16.4)/len for len >= 13,
    otherwise Wallace rule: 2*(A+T) + 4*(C+G).
    """
    if not seq:
        return 0.0
    s = seq.upper()
    a = s.count("A")
    t = s.count("T")
    c = s.count("C")
    g = s.count("G")
    n = a + t + c + g
    if n == 0:
        return 0.0
    if n < 14:
        return float(2 * (a + t) + 4 * (c + g))
    return round(64.9 + 41.0 * ((c + g - 16.4) / n), 1)


def _hamming(s1: str, s2: str) -> int:
    if len(s1) != len(s2):
        return max(len(s1), len(s2))
    return sum(1 for a, b in zip(s1, s2) if a != b)


def _find_binding_sites(
    template: str,
    primer: str,
    max_mismatches: int = 0,
    strand: str = "+",
) -> list[dict[str, Any]]:
    """Find binding sites of primer on template allowing up to max_mismatches.

    Returns list of {start, end, strand, mismatches, seq} (0-based half-open).
    """
    sites: list[dict[str, Any]] = []
    plen = len(primer)
    tlen = len(template)
    if plen == 0 or tlen < plen:
        return sites
    p_up = primer.upper()
    for i in range(tlen - plen + 1):
        window = template[i:i + plen].upper()
        mm = _hamming(window, p_up)
        if mm <= max_mismatches:
            sites.append({
                "start": i,
                "end": i + plen,
                "strand": strand,
                "mismatches": mm,
                "seq": window,
            })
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

    def __init__(self, upload_repo: UploadRepository | None = None):
        self._uploads = upload_repo or get_upload_repository()

    def check_local_single(
        self,
        primer_seq: str,
        template_seq: str,
        max_mismatches: int = 0,
    ) -> dict[str, Any]:
        """Check a single primer against a template sequence with mismatch tolerance.

        Simplified local specificity as specified:
        - Scans both strands (forward and reverse-complement binding)
        - Returns all binding sites with Hamming mismatch count

        Returns:
            {binding_sites, total_sites, primer_tm, primer_length, template_length}
        """
        primer = clean_sequence(primer_seq)
        template = clean_sequence(template_seq)
        if not primer:
            raise ValidationError("Primer sequence is empty")
        if not template:
            raise ValidationError("Template sequence is empty")

        valid_bases = set("ACGTN")
        primer_safe = "".join(b for b in primer if b in valid_bases)
        template_safe = "".join(b for b in template if b in valid_bases)

        if len(primer_safe) < 4:
            raise ValidationError("Primer sequence must be at least 4 bases long")

        # Treat N as matching any base - convert primer N to wildcard
        # For simplicity, replace N in primer with a position that doesn't contribute to mismatches
        # by treating comparison carefully
        def flexible_hamming(a: str, b: str) -> int:
            mm = 0
            for x, y in zip(a, b):
                if x == "N" or y == "N":
                    continue
                if x != y:
                    mm += 1
            return mm

        def find_sites_flexible(tmpl: str, pr: str, strand: str) -> list[dict[str, Any]]:
            sites: list[dict[str, Any]] = []
            plen = len(pr)
            tlen = len(tmpl)
            if plen == 0 or tlen < plen:
                return sites
            for i in range(tlen - plen + 1):
                window = tmpl[i:i + plen]
                mm = flexible_hamming(window, pr)
                if mm <= max_mismatches:
                    sites.append({
                        "start": i + 1,  # 1-based
                        "end": i + plen,
                        "strand": strand,
                        "mismatches": mm,
                        "seq": window,
                    })
            return sites

        # Forward strand: primer matches template directly (primer binds reverse strand)
        forward_sites = find_sites_flexible(template_safe, primer_safe, "+")
        # Reverse strand: reverse-complement of primer matches template (primer binds forward strand)
        rc_primer = _rc(primer_safe)
        reverse_sites = find_sites_flexible(template_safe, rc_primer, "-")

        all_sites = forward_sites + reverse_sites

        return {
            "binding_sites": all_sites,
            "total_sites": len(all_sites),
            "forward_sites": len(forward_sites),
            "reverse_sites": len(reverse_sites),
            "primer_tm": _estimate_tm(primer_safe),
            "primer_length": len(primer_safe),
            "template_length": len(template_safe),
            "max_mismatches": max_mismatches,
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

        valid_bases = set("ACGTN")
        safe_template = "".join(b for b in template if b in valid_bases)

        reports = []
        for idx, pair in enumerate(pairs):
            left_seq = clean_sequence(str(pair.get("left_sequence") or pair.get("left_seq") or ""))
            right_seq = clean_sequence(str(pair.get("right_sequence") or pair.get("right_seq") or ""))

            left = "".join(b for b in left_seq if b in valid_bases)
            right = "".join(b for b in right_seq if b in valid_bases)

            mismatch_limit = max(0, min(5, int(max_mismatches)))
            left_sites = _find_binding_sites(safe_template, left, mismatch_limit, "+") if left else []
            right_binding = _rc(right) if right else ""
            right_sites = _find_binding_sites(safe_template, right_binding, mismatch_limit, "-") if right_binding else []
            left_sites = left_sites[:200]
            right_sites = right_sites[:200]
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
                "left_match_count": len(left_positions),
                "right_match_count": len(right_positions),
                "left_positions": left_positions[:50],
                "right_positions": right_positions[:50],
                "left_sites": left_sites[:50],
                "right_sites": right_sites[:50],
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

        seqids = index.seqids()
        total_seq = len(seqids)

        pair_states = []
        for idx, pair in enumerate(pairs):
            left_seq = clean_sequence(str(pair.get("left_sequence") or pair.get("left_seq") or ""))
            right_seq = clean_sequence(str(pair.get("right_sequence") or pair.get("right_seq") or ""))
            valid = set("ACGTN")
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
            })

        if not pair_states:
            raise ValidationError("No primer pairs provided")

        _progress(job, percent=0, message=f"Scanning {total_seq} sequences...", stage="specificity",
                  items_total=total_seq, items_processed=0)

        total_length = 0
        for seq_i, sid in enumerate(seqids):
            entry = index.get_entry(sid)
            if entry is None:
                continue

            seq_str = read_sequence(fasta_path, entry)
            seq_len = len(seq_str)
            total_length += seq_len

            for state in pair_states:
                left = state["left"]
                right = state["right"]
                right_rc = state["right_rc"]

                def scan_sites(primer: str, strand: str) -> list[dict[str, Any]]:
                    if not primer:
                        return []
                    if max_mismatches:
                        sites = _find_binding_sites(seq_str, primer, max_mismatches, strand)[:site_limit]
                        return [{**site, "seqid": sid} for site in sites]
                    return [
                        {"seqid": sid, "start": pos, "end": pos + len(primer), "strand": strand}
                        for pos in _find_all_occurrences(seq_str, primer, limit=site_limit)
                    ]

                left_fwd_sites = scan_sites(left, "+")
                left_rev_sites = scan_sites(state["left_rc"], "-")
                right_fwd_sites = scan_sites(right, "+")
                right_rev_sites = scan_sites(right_rc, "-")
                for site in [*left_fwd_sites, *left_rev_sites]:
                    state["left_site_count"] += 1
                    if len(state["left_sites"]) < site_limit:
                        state["left_sites"].append(site)
                for site in [*right_fwd_sites, *right_rev_sites]:
                    state["right_site_count"] += 1
                    if len(state["right_sites"]) < site_limit:
                        state["right_sites"].append(site)

                for ls in left_fwd_sites:
                    for rs in right_rev_sites:
                        if rs["start"] >= ls["start"] + len(left):
                            product = {
                                "seqid": sid,
                                "left_start": ls["start"],
                                "right_start": rs["start"],
                                "product_size": rs["end"] - ls["start"],
                            }
                            state["product_count"] += 1
                            if len(state["products"]) < site_limit:
                                state["products"].append(product)

            pct = min(99.0, (seq_i + 1) / total_seq * 100) if total_seq > 0 else 0
            _progress(job, percent=pct,
                      message=f"Scanned {seq_i + 1}/{total_seq} sequences ({total_length:,} bp)",
                      stage="specificity", items_processed=seq_i + 1, items_total=total_seq)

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
                "products_truncated": state["product_count"] > len(state["products"]),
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
