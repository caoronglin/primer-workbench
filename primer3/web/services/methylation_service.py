"""Experimental MethPrimer-inspired bisulfite primer design service.

This module deliberately keeps the algorithm separate from the ordinary design
workflow. It reproduces the paper's documented high-level rules with Primer3
for thermodynamic candidate generation, while exposing every experimental
constraint in the response instead of presenting it as validated clinical
functionality.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any

from ..errors import AppError, InvalidSequenceError
from ..primer3_adapter import get_runner
from .design_service import (
    DEFAULT_GLOBAL_ARGS,
    _primer_results_to_pairs,
    clean_sequence_strict,
)

METHPRIMER_CITATION = (
    "Li LC, Dahiya R. MethPrimer: designing primers for methylation PCRs. "
    "Bioinformatics. 2002;18(11):1427-1431. "
    "doi:10.1093/bioinformatics/18.11.1427"
)


# ---------------------------------------------------------------------------
# Sequence conversion and CpG island prediction
# ---------------------------------------------------------------------------


def reverse_complement(sequence: str) -> str:
    table = str.maketrans("ACGTN", "TGCAN")
    return str(sequence).translate(table)[::-1]


def bisulfite_convert(sequence: str, methylated: bool) -> str:
    """Convert unmethylated C to T, preserving CpG C only in M mode.

    The paper describes two internal templates: a methylated template in which
    5mC/CpG is retained and an unmethylated template in which every C becomes
    T. This implementation uses the plus-strand representation; Primer3 then
    generates the reverse oligo from that converted template.
    """
    converted = []
    for index, base in enumerate(sequence):
        preserve_cpg = methylated and base == "C" and sequence[index:index + 2] == "CG"
        converted.append("C" if preserve_cpg else ("T" if base == "C" else base))
    return "".join(converted)


def _sliding_gc_percent(sequence: str, window_size: int, shift: int) -> list[float]:
    """GC percent for every window of `window_size` bases, stepping `shift`.

    Windows start at `0, shift, 2*shift, ...` while `start + window_size <= len`,
    so the final window is included whenever it fits.

    This is the CpG-island scan's hot loop: a whole-genome or long-amplicon
    template walks millions of windows. Counting each window from scratch is
    O(n*window); the rolling sum below is O(n), which keeps the scan linear
    without depending on any native extension.

    Returns the per-window GC percent in the same order and with the same
    rounding as [`_region_stats`], so the two can be substituted for one another.
    """
    if window_size <= 0 or shift <= 0 or len(sequence) < window_size:
        return []
    step = max(1, shift)

    def _is_gc(base: str) -> int:
        return 1 if base in ("G", "C") else 0

    gc = sum(_is_gc(base) for base in sequence[:window_size])
    percents = [round(gc / window_size * 100.0, 3)]
    for start in range(step, len(sequence) - window_size + 1, step):
        for index in range(start - step, start):
            gc -= _is_gc(sequence[index])
            gc += _is_gc(sequence[index + window_size])
        percents.append(round(gc / window_size * 100.0, 3))
    return percents


def _region_stats(sequence: str, start: int, end: int) -> dict[str, Any]:
    fragment = sequence[start:end]
    length = len(fragment)
    if length == 0:
        return {
            "start": start,
            "length": 0,
            "gc_percent": 0.0,
            "cpg_count": 0,
            "obs_exp": 0.0,
        }
    c_count = fragment.count("C")
    g_count = fragment.count("G")
    cpg_count = sum(1 for i in range(length - 1) if fragment[i:i + 2] == "CG")
    expected = (c_count * g_count) / length
    return {
        "start": start,
        "length": length,
        "gc_percent": round((c_count + g_count) / length * 100.0, 3),
        "cpg_count": cpg_count,
        "obs_exp": round(cpg_count / expected, 4) if expected else 0.0,
    }


def predict_cpg_islands(
    sequence: str,
    window_size: int = 200,
    shift: int = 1,
    min_gc: float = 50.0,
    min_obs_exp: float = 0.6,
) -> list[dict[str, Any]]:
    """Predict CpG islands using the paper's sliding-window defaults.

    Windows satisfying GC > min_gc and observed/expected CpG > min_obs_exp
    are merged when they overlap. The default values are the 2002
    Gardiner-Garden/Frommer-style defaults cited by MethPrimer.
    """
    if len(sequence) < window_size:
        return []
    step = max(1, shift)

    # Cheap pass: the rolling GC percent is O(n) instead of O(n*window), so use
    # it to discard windows that cannot clear `min_gc` before paying for the
    # CpG observed/expected count on the survivors. `gc_percent` is monotone in
    # the count of C+G, and the pre-filter uses the identical threshold, so this
    # rejects exactly the windows `_region_stats` would have rejected.
    gc_percents = _sliding_gc_percent(sequence, window_size, step)

    windows: list[tuple[int, int]] = []
    for index, start in enumerate(range(0, len(sequence) - window_size + 1, step)):
        if index < len(gc_percents) and gc_percents[index] <= min_gc:
            continue
        stats = _region_stats(sequence, start, start + window_size)
        if stats["gc_percent"] > min_gc and stats["obs_exp"] > min_obs_exp:
            windows.append((start, start + window_size))

    islands: list[dict[str, Any]] = []
    for start, end in windows:
        if islands and start <= islands[-1]["start"] + islands[-1]["length"]:
            merged_start = islands[-1]["start"]
            merged_end = max(merged_start + islands[-1]["length"], end)
            islands[-1] = _region_stats(sequence, merged_start, merged_end)
        else:
            islands.append(_region_stats(sequence, start, end))
    return islands


def _clean_region(region: Any) -> dict[str, int] | None:
    if isinstance(region, dict):
        return {"start": int(region["start"]), "length": int(region["length"])}
    if isinstance(region, (list, tuple)) and len(region) >= 2:
        return {"start": int(region[0]), "length": int(region[1])}
    return None


def _target_plans(
    sequence: str,
    islands: list[dict[str, Any]],
    explicit_target: Any,
    product_range: tuple[int, int],
    auto_cpg_island: bool,
    max_islands: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    low, high = product_range
    target = _clean_region(explicit_target)
    if target:
        return [{"target": target, "included": None, "product_range": [low, high], "island": None}], []
    if not auto_cpg_island:
        return [{"target": None, "included": None, "product_range": [low, high], "island": None}], []
    if not islands:
        return [{"target": None, "included": None, "product_range": [low, high], "island": None}], [
            "No CpG island passed the configured thresholds; design was attempted across the template."
        ]

    plans: list[dict[str, Any]] = []
    for island in islands[:max_islands]:
        start = int(island["start"])
        length = int(island["length"])
        if length > high:
            # The paper keeps the pair within a large island. Restrict the
            # included region and anchor Primer3 at the island midpoint.
            target_region = {"start": start + length // 2, "length": 1}
            included = {"start": start, "length": length}
            effective_low = low
        elif length >= low:
            # The paper asks an intermediate island to be covered by at least
            # two thirds of its length.
            target_region = {"start": start, "length": length}
            included = None
            effective_low = max(low, math.ceil(length * 2 / 3))
        else:
            # A short island becomes the target; Primer3 can place flanking
            # primers outside it while satisfying the requested product range.
            target_region = {"start": start, "length": length}
            included = None
            effective_low = low
        plans.append({
            "target": target_region,
            "included": included,
            "product_range": [effective_low, high],
            "island": island,
        })
    return plans, []


# ---------------------------------------------------------------------------
# Primer context and MethPrimer-specific filters
# ---------------------------------------------------------------------------


def _oriented_original_segment(sequence: str, start: int, length: int, side: str) -> str:
    segment = sequence[start:start + length]
    return segment if side == "left" else reverse_complement(segment)


def _primer_context(sequence: str, start: int, length: int, side: str, max_3prime_distance: int = 3) -> dict[str, Any]:
    oriented = _oriented_original_segment(sequence, start, length, side)
    sites: list[int] = []
    for index in range(max(0, len(oriented) - 1)):
        if oriented[index:index + 2] != "CG":
            continue
        coordinate = start + index if side == "left" else start + length - 1 - index
        sites.append(coordinate)
    non_cpg_c = sum(
        1 for index, base in enumerate(oriented)
        if base == "C" and oriented[index:index + 2] != "CG"
    )
    three_prime_cpg = any((len(oriented) - 1 - index) < max_3prime_distance for index in range(max(0, len(oriented) - 1)) if oriented[index:index + 2] == "CG")
    return {
        "cpg_sites": sorted(sites),
        "cpg_count": len(sites),
        "non_cpg_c_count": non_cpg_c,
        "three_prime_cpg": three_prime_cpg,
    }


def _annotate_pair(sequence: str, pair: dict[str, Any], max_3prime_distance: int) -> dict[str, Any]:
    annotated = dict(pair)
    # Primer3 reports a right primer as its 0-based 3' anchor in ``right_start``,
    # so the plus-strand binding window is [right_start - right_length + 1,
    # right_start + 1). ``left_start`` already is the left primer's 5' start and
    # is used as-is. Clamp at the template start the same way the context scanner
    # clamps its indexes; engine output always fits, so this only guards
    # degenerate synthetic pairs.
    right_binding_start = max(0, int(pair["right_start"]) - int(pair["right_length"]) + 1)
    annotated["methylation_context"] = {
        "left": _primer_context(sequence, pair["left_start"], pair["left_length"], "left", max_3prime_distance),
        "right": _primer_context(sequence, right_binding_start, pair["right_length"], "right", max_3prime_distance),
    }
    return annotated


def _bsp_allowed(pair: dict[str, Any]) -> bool:
    context = pair["methylation_context"]
    return context["left"]["cpg_count"] == 0 and context["right"]["cpg_count"] == 0


def _msp_allowed(pair: dict[str, Any]) -> bool:
    context = pair["methylation_context"]
    return all(
        context[side]["cpg_count"] >= 1 and context[side]["three_prime_cpg"]
        for side in ("left", "right")
    )


def _pair_penalty(pair: dict[str, Any]) -> float:
    try:
        return float(pair.get("pair_penalty", 0.0))
    except (TypeError, ValueError):
        return 0.0


def _design_candidates(
    runner: Any,
    template: str,
    sequence_id: str,
    plan: dict[str, Any],
    settings: dict[str, Any],
) -> list[dict[str, Any]]:
    seq_args: dict[str, Any] = {
        "SEQUENCE_ID": sequence_id,
        "SEQUENCE_TEMPLATE": template,
    }
    if plan["target"]:
        seq_args["SEQUENCE_TARGET"] = [plan["target"]["start"], plan["target"]["length"]]
    if plan["included"]:
        seq_args["SEQUENCE_INCLUDED_REGION"] = [plan["included"]["start"], plan["included"]["length"]]

    global_args = dict(DEFAULT_GLOBAL_ARGS)
    global_args.update({
        "PRIMER_TASK": "pick_pcr_primers",
        # Primer3 returns ranked candidates before the experimental BSP/MSP
        # filters run; request a wider pool so filtering does not make the
        # feature appear unavailable on otherwise designable templates.
        "PRIMER_NUM_RETURN": min(100, max(int(settings["num_return"]) * 10, 50)),
        "PRIMER_MIN_SIZE": settings["primer_size_min"],
        "PRIMER_OPT_SIZE": settings["primer_size_opt"],
        "PRIMER_MAX_SIZE": settings["primer_size_max"],
        "PRIMER_MIN_TM": settings["primer_tm_min"],
        "PRIMER_OPT_TM": settings["primer_tm_opt"],
        "PRIMER_MAX_TM": settings["primer_tm_max"],
        "PRIMER_MIN_GC": settings["primer_gc_min"],
        "PRIMER_MAX_GC": settings["primer_gc_max"],
        "PRIMER_PRODUCT_SIZE_RANGE": [plan["product_range"]],
        "PRIMER_PICK_LEFT_PRIMER": 1,
        "PRIMER_PICK_RIGHT_PRIMER": 1,
        "PRIMER_PICK_INTERNAL_OLIGO": 0,
    })
    try:
        raw = runner.design_primers(seq_args, global_args)
        return _primer_results_to_pairs(runner, raw)
    except Exception as exc:
        # Never downgrade an engine failure to 'no_primers': failed evidence
        # must stay visible instead of looking like an unscreenable template.
        raise AppError(
            "Methylation primer design engine failed; no candidate evidence was produced.",
            error_code="methylation_engine_error",
        ) from exc


def _conversion_summary(sequence: str, methylated: str, unmethylated: str) -> dict[str, Any]:
    cpg_count = sum(1 for i in range(max(0, len(sequence) - 1)) if sequence[i:i + 2] == "CG")
    return {
        "methylated_cpg_preserved": cpg_count,
        "methylated_c_to_t": sum(1 for a, b in zip(sequence, methylated) if a == "C" and b == "T"),
        "unmethylated_c_to_t": sum(1 for a, b in zip(sequence, unmethylated) if a == "C" and b == "T"),
        "methylated_template_sha256": hashlib.sha256(methylated.encode()).hexdigest(),
        "unmethylated_template_sha256": hashlib.sha256(unmethylated.encode()).hexdigest(),
    }


def _pair_match(m_pair: dict[str, Any], u_pair: dict[str, Any], tm_limit: float) -> dict[str, Any]:
    m_context = m_pair["methylation_context"]
    u_context = u_pair["methylation_context"]
    left_m = set(m_context["left"]["cpg_sites"])
    left_u = set(u_context["left"]["cpg_sites"])
    right_m = set(m_context["right"]["cpg_sites"])
    right_u = set(u_context["right"]["cpg_sites"])
    left_shared = sorted(left_m & left_u)
    right_shared = sorted(right_m & right_u)
    exact = left_m == left_u and right_m == right_u and bool(left_m) and bool(right_m)
    m_tm = (float(m_pair["left_tm"]) + float(m_pair["right_tm"])) / 2
    u_tm = (float(u_pair["left_tm"]) + float(u_pair["right_tm"])) / 2
    tm_difference = round(abs(m_tm - u_tm), 3)
    return {
        "matched_exactly": exact,
        "within_product_tm_limit": tm_difference <= tm_limit,
        "left_shared_cpg_sites": left_shared,
        "right_shared_cpg_sites": right_shared,
        "product_tm_difference": tm_difference,
        "shared_site_count": len(left_shared) + len(right_shared),
    }


# ---------------------------------------------------------------------------
# Public service
# ---------------------------------------------------------------------------


class MethylationDesignService:
    def design(self, request_data: dict[str, Any]) -> dict[str, Any]:
        original, removed = clean_sequence_strict(str(request_data.get("sequence", "")))
        if not original:
            raise InvalidSequenceError("Sequence is empty after cleaning; please provide a valid DNA sequence.")

        mode = request_data.get("mode", "bsp")
        methylated = bisulfite_convert(original, methylated=True)
        unmethylated = bisulfite_convert(original, methylated=False)
        cpg_count = sum(1 for i in range(max(0, len(original) - 1)) if original[i:i + 2] == "CG")
        islands = predict_cpg_islands(
            original,
            int(request_data.get("cpg_window_size", 200)),
            int(request_data.get("cpg_window_shift", 1)),
            float(request_data.get("cpg_min_gc", 50.0)),
            float(request_data.get("cpg_min_obs_exp", 0.6)),
        )
        product_range_raw = request_data.get("product_size_range", [80, 400])
        product_range = (int(product_range_raw[0]), int(product_range_raw[1]))
        plans, warnings = _target_plans(
            original,
            islands,
            request_data.get("target_region"),
            product_range,
            bool(request_data.get("auto_cpg_island", True)),
            int(request_data.get("max_islands", 5)),
        )
        if removed:
            warnings.append("Invalid input characters were removed before the experimental conversion: " + ", ".join(removed))

        settings = {
            key: request_data.get(key, default)
            for key, default in (
                ("num_return", 3),
                ("primer_size_min", 18),
                ("primer_size_opt", 20),
                ("primer_size_max", 27),
                ("primer_tm_min", 56.0),
                ("primer_tm_opt", 60.0),
                ("primer_tm_max", 64.0),
                ("primer_gc_min", 30.0),
                ("primer_gc_max", 70.0),
            )
        }
        runner = get_runner()
        selected_regions: list[dict[str, int]] = []
        all_pairs: list[dict[str, Any]] = []
        msp_pair_sets: list[dict[str, Any]] = []
        strict_msp_candidates: list[dict[str, Any]] = []
        relaxed_msp_candidates: list[dict[str, Any]] = []
        fallback_bsp_candidates: list[dict[str, Any]] = []
        max_distance = int(request_data.get("msp_max_3prime_distance", 3))
        tm_limit = float(request_data.get("msp_max_product_tm_difference", 5.0))

        for plan_index, plan in enumerate(plans):
            if plan["target"]:
                selected_regions.append(dict(plan["target"]))
            if mode == "bsp":
                candidates = _design_candidates(runner, unmethylated, f"{request_data.get('sequence_id') or 'bsp'}_{plan_index + 1}", plan, settings)
                for pair in candidates:
                    annotated = _annotate_pair(original, pair, max_distance)
                    annotated["methylation_mode"] = "bsp"
                    annotated["target_region"] = plan["target"]
                    annotated["cpg_preference_score"] = annotated["methylation_context"]["left"]["non_cpg_c_count"] + annotated["methylation_context"]["right"]["non_cpg_c_count"]
                    if len(fallback_bsp_candidates) < int(settings["num_return"]):
                        fallback_bsp_candidates.append(annotated)
                    if _bsp_allowed(annotated):
                        all_pairs.append(annotated)
            else:
                m_candidates = _design_candidates(runner, methylated, f"{request_data.get('sequence_id') or 'msp_m'}_{plan_index + 1}", plan, settings)
                u_candidates = _design_candidates(runner, unmethylated, f"{request_data.get('sequence_id') or 'msp_u'}_{plan_index + 1}", plan, settings)
                m_candidates = [_annotate_pair(original, pair, max_distance) for pair in m_candidates]
                u_candidates = [_annotate_pair(original, pair, max_distance) for pair in u_candidates]
                m_candidates = [pair for pair in m_candidates if _msp_allowed(pair)]
                u_candidates = [pair for pair in u_candidates if _msp_allowed(pair)]
                for m_pair in m_candidates:
                    for u_pair in u_candidates:
                        match = _pair_match(m_pair, u_pair, tm_limit)
                        item = {
                            "m_pair": {**m_pair, "methylation_mode": "msp_methylated", "target_region": plan["target"]},
                            "u_pair": {**u_pair, "methylation_mode": "msp_unmethylated", "target_region": plan["target"]},
                            **match,
                        }
                        if match["matched_exactly"] and match["within_product_tm_limit"]:
                            strict_msp_candidates.append(item)
                        elif bool(request_data.get("allow_relaxed_msp_matching", False)) and match["shared_site_count"] >= 2 and match["within_product_tm_limit"]:
                            relaxed_msp_candidates.append(item)

        if mode == "bsp":
            if not all_pairs and fallback_bsp_candidates:
                # Keep the strict rule first, but do not make the experiment
                # look broken when Primer3 only returns CpG-containing pairs.
                # The fallback is explicitly flagged and accompanied by a warning.
                all_pairs = fallback_bsp_candidates
                warnings.append("No strict BSP pair without CpG was returned by Primer3; showing flagged relaxed candidates for inspection.")
            all_pairs.sort(key=lambda pair: (-pair["cpg_preference_score"], _pair_penalty(pair)))
            all_pairs = all_pairs[: int(settings["num_return"])]
            for index, pair in enumerate(all_pairs):
                pair["pair_id"] = index
        else:
            candidates = strict_msp_candidates or relaxed_msp_candidates
            candidates.sort(key=lambda item: (-int(item["matched_exactly"]), -item["shared_site_count"], item["product_tm_difference"], _pair_penalty(item["m_pair"]) + _pair_penalty(item["u_pair"])))
            msp_pair_sets = candidates[: int(settings["num_return"])]
            if relaxed_msp_candidates and not strict_msp_candidates:
                warnings.append("No strict MSP M/U pair shared the same CpG sites; relaxed matching was used because it was enabled.")
            elif not strict_msp_candidates:
                warnings.append("No strict MSP M/U pair was found with identical CpG sites and the configured product-Tm difference.")
            all_pairs = [item["m_pair"] for item in msp_pair_sets]
            for index, item in enumerate(msp_pair_sets):
                item["pair_id"] = index
                item["m_pair"]["pair_id"] = index
                item["u_pair"]["pair_id"] = index

        notes = [
            "Experimental feature: candidate generation uses the installed Primer3 engine after in-memory bisulfite conversion.",
            "BSP rejects primer pairs containing CpG sites and ranks remaining candidates by original non-CpG C count, reflecting the paper's preference for conversion-informative Cs.",
            "MSP requires CpG sites in both primers near the 3′ end, requires M/U pairs to share CpG coordinates, and limits average primer-Tm difference by the configured threshold.",
            "The original paper's graphic interface and its complete historical implementation are not reproduced; this is an independently implemented, testable approximation.",
        ]
        if mode == "msp":
            notes.append("For MSP, M primers are generated from the CpG-preserving template and U primers from the all-C-to-T template; M/U products may have different coordinates or lengths.")
        status = "ok" if all_pairs else "no_primers"
        return {
            "status": status,
            "experimental": True,
            "source": METHPRIMER_CITATION,
            "algorithm": "MethPrimer-inspired bisulfite conversion workflow",
            "mode": mode,
            "sequence_length": len(original),
            "cpg_count": cpg_count,
            "islands": islands,
            "selected_regions": selected_regions,
            "conversion": _conversion_summary(original, methylated, unmethylated),
            "pairs": all_pairs,
            "msp_pair_sets": msp_pair_sets,
            "warnings": warnings,
            "notes": notes,
            "message": None if all_pairs else "No methylation primer candidates satisfied the experimental constraints.",
        }


_service: MethylationDesignService | None = None


def get_methylation_design_service() -> MethylationDesignService:
    global _service
    if _service is None:
        _service = MethylationDesignService()
    return _service
