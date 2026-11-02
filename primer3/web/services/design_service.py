"""Primer design business logic."""
from __future__ import annotations

import logging
import math
import re
from collections import OrderedDict
from typing import Any

from ..errors import InvalidSequenceError, Primer3Error, ValidationError
from ..primer3_adapter import get_runner
from ..primer3_args import validate_raw_primer3_args
from ..repositories.preset_repository import PresetRepository, get_preset_repository
from ..schemas.design import VALIDATION_STATUSES as _VALIDATION_STATUSES
from .bowtie_service import MAX_SYNC_PAIRS, get_bowtie_service
from .sequence_service import reverse_complement
from .thermo_service import THERMO_THRESHOLDS as PRIMER3_THERMO_THRESHOLDS

logger = logging.getLogger(__name__)

# Re-export the response status contract for service-level callers.
VALIDATION_STATUSES = _VALIDATION_STATUSES

# Valid DNA bases (uppercase)
VALID_BASES = set("ACGTN")
CANDIDATE_MULTIPLIER = 100
MAX_CANDIDATES = 10_000
# Specificity is deliberately run on a smaller, quality-screened pool. This
# keeps whole-genome Bowtie/BLAST work bounded without hiding Primer3's raw pool.
SPECIFICITY_PREFILTER_MIN_PRIMER3_SCORE = 60.0
SPECIFICITY_PREFILTER_MIN_VALIDATION_SCORE = 60.0
SPECIFICITY_CANDIDATE_MULTIPLIER = 10
MAX_SPECIFICITY_CANDIDATES = 200

# Default global args (mirrors analysis.DEFAULT_GLOBAL_ARGS)
DEFAULT_GLOBAL_ARGS: dict[str, Any] = {
    "PRIMER_NUM_RETURN": 3,
    "PRIMER_PRODUCT_SIZE_RANGE": [[80, 400]],
    "PRIMER_MIN_SIZE": 18,
    "PRIMER_OPT_SIZE": 20,
    "PRIMER_MAX_SIZE": 27,
    "PRIMER_MIN_TM": 56.0,
    "PRIMER_OPT_TM": 60.0,
    "PRIMER_MAX_TM": 64.0,
    "PRIMER_MIN_GC": 30.0,
    "PRIMER_MAX_GC": 70.0,
}

# Thermodynamic thresholds
THERMO_THRESHOLDS = dict(PRIMER3_THERMO_THRESHOLDS)


# A single design request ranks thousands of candidate primer pairs, but the
# Primer3 pool is built from a handful of distinct left/right primers. The
# single-primer thermo report (Tm, hairpin, homodimer) is a pure function of
# the primer sequence, so it is memoised per request. The cache is bounded and
# discarded when the service instance goes away, so no sequence data outlives
# the request that produced it.
_THERMO_REPORT_CACHE_MAX = 4096
_THERMO_REPORT_CACHE: OrderedDict[tuple[int, str], dict[str, Any]] = OrderedDict()

# Pair-level thermo reports (heterodimer + directional end stability) are keyed
# by the ordered primer pair. The same pair is re-scored by the prefilter and
# the validation passes, so it is memoised alongside the single-primer report.
_PAIR_THERMO_REPORT_CACHE: OrderedDict[tuple[int, str, str], dict[str, Any]] = OrderedDict()

# Directional 3' end stability as a function of (sequence, complement).
_END_STABILITY_CACHE: OrderedDict[tuple[str, str], tuple] = OrderedDict()  # value: (dg, status, error, runner)

# The repeated per-primer thermo triple is the dominant cost on large
# candidate pools. Respect the configured amplification target while keeping a
# smaller search space for the internal structures that are only reported as a
# risk hint. Full-string Tm keeps its exact 60 nt nearest-neighbour window.
_THERMO_STRUCTURE_MAX_NN_LENGTH = 30


# Detects input that still needs normalisation (FASTA headers, whitespace, or
# lowercase bases). Avoids a full re-scan for already-clean candidate primers.
_FASTA_OR_LOWER_RE = re.compile(r"[>\s]|[acgtn]")

# Matches the bulky per-candidate payload inside a raw Primer3 result:
# positional arrays (``PRIMER_LEFT``, ``PRIMER_PAIR``), their scalar fields
# (``PRIMER_LEFT_0_SEQUENCE``, ``PRIMER_PAIR_12_PENALTY``) and their aggregate
# summaries. Scalars such as ``PRIMER_LEFT_NUM_RETURNED``, ``PRIMER_LEFT_EXPLAIN``
# or ``PRIMER_ERROR`` are preserved.
_INDEXED_RAW_KEY_RE = re.compile(
    r"^PRIMER_(?:LEFT|RIGHT|INTERNAL|PAIR)(?:_\d+(?:_\w+)?|_[A-Z]+\d*_EXPLAIN)?$"
)


def _reset_thermo_report_cache() -> None:
    """Drop the memoised thermo reports (called once per design request)."""
    _THERMO_REPORT_CACHE.clear()
    _PAIR_THERMO_REPORT_CACHE.clear()
    _END_STABILITY_CACHE.clear()


def reset_thermo_report_cache() -> None:
    """Public hook used by tests and long-running processes."""
    _reset_thermo_report_cache()


def _summarise_raw_result(result: dict[str, Any]) -> dict[str, Any]:
    """Reduce the Primer3 result dump to the fields callers actually inspect.

    Primer3 returns its whole candidate pool as positional ``PRIMER_LEFT_n`` /
    ``PRIMER_RIGHT_n`` / ``PRIMER_PAIR_n`` tuples. For a 500-pair pool that is
    ~780 KB of JSON per response, which dominates both serialisation time and
    transfer size while duplicating data already exposed as structured ``pairs``.
    Scalar summary fields and the per-index ``*_NUM_RETURNED`` /
    ``*_EXPLAIN`` keys are preserved verbatim; the bulky indexed arrays are
    omitted and can be requested explicitly with ``include_raw_result=True``.
    """
    summary: dict[str, Any] = {}
    for key, value in result.items():
        if _INDEXED_RAW_KEY_RE.match(key):
            continue
        summary[key] = value
    return summary


def clean_sequence(sequence: str) -> str:
    """Normalize FASTA/plain DNA input into uppercase sequence without whitespace or headers."""
    lines = []
    for line in str(sequence).splitlines():
        if line.lstrip().startswith(">"):
            continue
        lines.append(line)
    return "".join("".join(lines).split()).upper()


def first_fasta_record(sequence: str) -> tuple[str, str | None, str | None]:
    """Return first FASTA sequence plus stable id and full header name."""
    lines = [line.strip() for line in str(sequence).splitlines() if line.strip()]
    if not lines or not lines[0].startswith(">"):
        return clean_sequence(sequence), None, None
    header = lines[0][1:].strip()
    sequence_lines: list[str] = []
    for line in lines[1:]:
        if line.startswith(">"):
            break
        sequence_lines.append(line)
    sequence_value = clean_sequence("".join(sequence_lines))
    sequence_id = header.split()[0] if header else None
    return sequence_value, sequence_id, header or sequence_id


def clean_sequence_strict(sequence: str) -> tuple[str, list[str]]:
    """Return Primer3-safe sequence plus sorted list of removed invalid characters."""
    cleaned = clean_sequence(sequence)
    removed = sorted(set(cleaned) - VALID_BASES)
    safe = "".join(b for b in cleaned if b in VALID_BASES)
    return safe, removed


def _gc_percent(seq: str) -> float:
    if not seq:
        return 0.0
    gc = seq.count("G") + seq.count("C")
    return gc / len(seq) * 100.0


def _count_invalid(seq: str) -> int:
    return sum(1 for b in seq if b not in VALID_BASES)


def _region_pairs(regions: Any) -> list[list[int]]:
    """Normalize typed region input to the nested [start, length] pair list the
    Primer3 bindings require for appendable and interval-list tags."""
    pairs: list[list[int]] = []
    for region in regions or []:
        if isinstance(region, dict):
            start, length = region.get("start", 0), region.get("length", 0)
        elif isinstance(region, (list, tuple)) and len(region) == 2:
            start, length = region[0], region[1]
        else:
            raise ValidationError(
                f"region entries must be {{start, length}} objects or [start, length] pairs: {region!r}"
            )
        pairs.append([int(start), int(length)])
    return pairs


def _dg_kcal(dg: Any) -> float | None:
    try:
        if dg is None:
            return None
        return round(float(dg) / 1000.0, 3)
    except (TypeError, ValueError):
        return None


def _dg_risk(dg_kcal: float | None) -> str:
    if dg_kcal is None:
        return "unknown"
    if dg_kcal < THERMO_THRESHOLDS["fail_dg_kcal_per_mol"]:
        return "high"
    if dg_kcal < THERMO_THRESHOLDS["warning_dg_kcal_per_mol"]:
        return "warning"
    return "pass"


def _terminal_gc_score(pair: dict[str, Any]) -> int:
    """Score C/G at both 5′ and 3′ termini of both oligos."""
    score = 0
    for sequence in (pair.get("left_seq") or "", pair.get("right_seq") or ""):
        if sequence:
            score += int(sequence[0].upper() in "CG")
            score += int(sequence[-1].upper() in "CG")
    return score


def _validation_bucket(pair: dict[str, Any]) -> int:
    status = str(pair.get("validation_status") or (pair.get("validation") or {}).get("status") or "not_screened")
    return VALIDATION_STATUS_BUCKET.get(status, VALIDATION_STATUS_BUCKET["not_screened"])


def _prioritize_diverse_candidates(pairs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Prefer sequence diversity only within the same safety/evidence tier."""
    ordered: list[dict[str, Any]] = []
    repeated_count = 0
    for bucket in sorted({_validation_bucket(pair) for pair in pairs}):
        used_left: set[str] = set()
        used_right: set[str] = set()
        diverse: list[dict[str, Any]] = []
        repeated: list[dict[str, Any]] = []
        for pair in (item for item in pairs if _validation_bucket(item) == bucket):
            left = clean_sequence(pair.get("left_seq") or "")
            right = clean_sequence(pair.get("right_seq") or "")
            shares_primer = (bool(left) and left in used_left) or (bool(right) and right in used_right)
            if shares_primer:
                repeated.append(pair)
                continue
            diverse.append(pair)
            if left:
                used_left.add(left)
            if right:
                used_right.add(right)
        ordered.extend(diverse)
        ordered.extend(repeated)
        repeated_count += len(repeated)
    return ordered, repeated_count


def _specificity_count(
    report: dict[str, Any], count_keys: tuple[str, ...], list_key: str
) -> int | None:
    """Read a BLAST hit/product count while preserving missing versus zero."""
    for key in count_keys:
        value = report.get(key)
        if value is not None:
            try:
                return max(0, int(value))
            except (TypeError, ValueError):
                return None
    values = report.get(list_key)
    return len(values) if isinstance(values, list) else None


def _specificity_amplicon_class_count(
    report: dict[str, Any], field: str, target_class: str, product_count: int
) -> int | None:
    value = report.get(field)
    if value is not None:
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return None
    amplicons = report.get("amplicons")
    if (
        not isinstance(amplicons, list)
        or len(amplicons) != product_count
        or any(
            not isinstance(amplicon, dict)
            or amplicon.get("target_class") not in {"on_target", "off_target"}
            for amplicon in amplicons
        )
    ):
        return None
    return sum(1 for amplicon in amplicons if isinstance(amplicon, dict) and amplicon.get("target_class") == target_class)


def _specificity_evidence_score(specificity: dict[str, Any]) -> float | None:
    """Score complete BLAST pair evidence as a ranking heuristic, not PCR probability.

    A unique intended product with one hit on each primer scores 100. Each
    unpaired extra primer binding site contributes 0.25 penalty units and each
    off-target amplicon contributes 2 units. Each off-target amplicon accounts
    for at most one extra hit on each primer side, avoiding a second penalty
    for its contributing sites. When an expected target is declared, complete
    and consistent on/off-target classification must be present. Missing,
    failed, and truncated reports stay unscored so incomplete evidence can
    never look like a pass.
    """
    status = str(specificity.get("status") or "").lower()
    incomplete_statuses = {
        "not_screened", "unavailable", "failed", "error", "missing", "skipped",
        "cancelled", "canceled", "running", "queued", "pending",
    }
    screening_status = str(specificity.get("specificity_status") or "").lower()
    if status in incomplete_statuses or screening_status in incomplete_statuses:
        return None
    truncation_keys = (
        "truncated", "hits_truncated", "left_hits_truncated", "right_hits_truncated", "amplicons_truncated",
        "hits_may_be_truncated", "left_hits_may_be_truncated", "right_hits_may_be_truncated",
        "amplicons_may_be_truncated",
    )
    if any(specificity.get(key) is True or specificity.get(key) == 1 or specificity.get(key) == "true" for key in truncation_keys):
        return None

    left_matches = _specificity_count(specificity, ("left_match_count", "left_hit_count"), "left_hits")
    right_matches = _specificity_count(specificity, ("right_match_count", "right_hit_count"), "right_hits")
    product_count = _specificity_count(specificity, ("product_count",), "amplicons")
    if left_matches is None or right_matches is None or product_count is None:
        return None
    if not left_matches or not right_matches or not product_count:
        return 0.0

    expected_target = specificity.get("expected_target") is not None
    on_target = _specificity_amplicon_class_count(
        specificity, "on_target_amplicon_count", "on_target", product_count
    )
    off_target = _specificity_amplicon_class_count(
        specificity, "off_target_amplicon_count", "off_target", product_count
    )
    if expected_target and on_target is None:
        return None
    if expected_target and on_target > product_count:
        return None
    if expected_target and off_target is not None and on_target + off_target != product_count:
        return None
    if expected_target and on_target == 0:
        return 0.0
    if expected_target:
        off_target_products = off_target if off_target is not None else max(0, product_count - (on_target or 0))
    else:
        off_target_products = max(0, product_count - 1)
    unpaired_extra_binding_sites = (
        max(0, left_matches - 1 - off_target_products)
        + max(0, right_matches - 1 - off_target_products)
    )
    score = 100.0 / (1.0 + 2.0 * off_target_products + 0.25 * unpaired_extra_binding_sites)
    # Contradictory legacy reports are unscored rather than allowed to pass.
    if specificity.get("specific") is False and score == 100.0:
        return None
    return round(score, 2)


def _bowtie_target_score(bowtie: dict[str, Any]) -> float | None:
    """Legacy diagnostic score; Bowtie no longer contributes to validation."""
    target_status = str(bowtie.get("target_status") or "unclassified")
    if target_status == "on_target":
        return 100.0
    if target_status == "on_target_with_off_targets":
        return 45.0
    if target_status in {"off_target_only", "no_expected_amplicon", "expected_size_not_found"}:
        return 20.0
    if target_status == "expected_size_match":
        return 80.0
    return None


def _quality_label(penalty: Any) -> str:
    try:
        score = max(0.0, 100.0 - float(penalty))
    except (TypeError, ValueError):
        return "poor"
    if score >= 95.0:
        return "excellent"
    if score >= 85.0:
        return "good"
    if score >= 70.0:
        return "acceptable"
    return "poor"


def _template_mismatch_metrics(
    primer: str, template: str | None, start: int, length: int, reverse: bool = False
) -> tuple[int, float]:
    """Return mismatch count and rate against the primer's template window."""
    try:
        start = int(start)
        length = int(length)
    except (TypeError, ValueError):
        return 0, 0.0
    if not primer or not template or start < 0 or length <= 0:
        return 0, 0.0
    target = template[start:start + length]
    if reverse:
        target = reverse_complement(target)
    primer = clean_sequence(primer)
    target = clean_sequence(target)
    compared = max(len(primer), len(target))
    if compared == 0:
        return 0, 0.0
    mismatches = sum(
        1
        for index in range(compared)
        if index >= len(primer)
        or index >= len(target)
        or (target[index] != "N" and primer[index] != target[index])
    )
    return mismatches, round(mismatches / compared, 6)


def _as_float(value: Any, default: float | None = None) -> float | None:
    try:
        return float(value) if value is not None else default
    except (TypeError, ValueError):
        return default


def _clamp_score(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


def _normalise_specificity_prefilter_options(
    requested_count: int,
    min_primer3_score: Any = SPECIFICITY_PREFILTER_MIN_PRIMER3_SCORE,
    min_validation_score: Any = SPECIFICITY_PREFILTER_MIN_VALIDATION_SCORE,
    candidate_multiplier: Any = SPECIFICITY_CANDIDATE_MULTIPLIER,
    candidate_cap: Any = MAX_SPECIFICITY_CANDIDATES,
) -> dict[str, float | int]:
    """Normalize user-controlled screening settings with safe bounded defaults."""
    requested = max(1, int(requested_count or 1))
    primer3_threshold = _as_float(min_primer3_score)
    validation_threshold = _as_float(min_validation_score)
    primer3_threshold = _clamp_score(
        primer3_threshold if primer3_threshold is not None else SPECIFICITY_PREFILTER_MIN_PRIMER3_SCORE
    )
    validation_threshold = _clamp_score(
        validation_threshold if validation_threshold is not None else SPECIFICITY_PREFILTER_MIN_VALIDATION_SCORE
    )
    try:
        multiplier = max(1, min(20, int(candidate_multiplier)))
    except (TypeError, ValueError):
        multiplier = SPECIFICITY_CANDIDATE_MULTIPLIER
    try:
        cap = max(1, min(MAX_SPECIFICITY_CANDIDATES, int(candidate_cap)))
    except (TypeError, ValueError):
        cap = MAX_SPECIFICITY_CANDIDATES
    return {
        "min_primer3_score": primer3_threshold,
        "min_validation_score": validation_threshold,
        "candidate_multiplier": multiplier,
        "candidate_cap": max(cap, requested),
    }


def _range_score(value: Any, low: Any, optimum: Any, high: Any) -> float:
    """Score a value against a low/optimum/high constraint on a 0-100 scale."""
    value_f = _as_float(value)
    low_f = _as_float(low)
    high_f = _as_float(high)
    optimum_f = _as_float(optimum)
    if value_f is None or low_f is None or high_f is None:
        return 50.0
    if optimum_f is None:
        optimum_f = (low_f + high_f) / 2.0
    span = max(abs(high_f - low_f), 1.0)
    if low_f <= value_f <= high_f:
        # Values inside the Primer3 constraints are all valid; prefer the optimum
        # without making a small deviation look like a hard failure.
        return _clamp_score(100.0 - abs(value_f - optimum_f) / span * 20.0)
    distance = low_f - value_f if value_f < low_f else value_f - high_f
    return _clamp_score(100.0 - distance / span * 100.0)


def _risk_score(risk: Any) -> float:
    return {
        "pass": 100.0,
        "good": 100.0,
        "warning": 65.0,
        "moderate": 65.0,
        "high": 0.0,
        "fail": 0.0,
        "unknown": 50.0,
        "unavailable": 50.0,
    }.get(str(risk or "unknown").lower(), 50.0)


def _longest_homopolymer(sequence: str) -> int:
    # Candidate primers are already normalised by _primer_results_to_pairs;
    # clean_sequence is only applied when a raw caller passes unpurified input.
    cleaned = sequence if _FASTA_OR_LOWER_RE.search(sequence or "") is None else clean_sequence(sequence)
    if not cleaned:
        return 0
    longest = current = 1
    for index in range(1, len(cleaned)):
        current = current + 1 if cleaned[index] == cleaned[index - 1] else 1
        longest = max(longest, current)
    return longest


def _end_stability_score(dg: Any) -> float:
    """Score positive end-disruption energy (legacy inputs may be negative dG)."""
    value = _as_float(dg)
    if value is None:
        return 50.0
    value = abs(value)
    if value <= THERMO_THRESHOLDS["warning_end_stability_kcal_per_mol"]:
        return 100.0
    if value <= THERMO_THRESHOLDS["max_end_stability_kcal_per_mol"]:
        return 65.0
    return 0.0


VALIDATION_WEIGHTS: dict[str, float] = {
    "primer3": 0.23,
    "template_match": 0.18,
    "tm": 0.14,
    "gc": 0.09,
    "product_size": 0.09,
    "thermodynamics": 0.14,
    "sequence_complexity": 0.03,
    "terminal_gc": 0.02,
    "specificity": 0.08,
}
COMPUTATIONAL_WEIGHTS: dict[str, float] = {
    key: weight
    for key, weight in VALIDATION_WEIGHTS.items()
    if key != "specificity"
}
VALIDATION_STATUS_BUCKET = {"pass": 0, "warning": 1, "not_screened": 2, "fail": 3}
RECOMMENDATION_TIERS = {
    "pass": "recommended",
    "warning": "review",
    "not_screened": "pending",
    "fail": "rejected",
}


def _weighted_component_score(components: dict[str, float | None], weights: dict[str, float]) -> float:
    """Return a weighted score after dropping unavailable components."""
    available = [(components[name], weight) for name, weight in weights.items() if components.get(name) is not None]
    total_weight = sum(weight for _, weight in available)
    if not total_weight:
        return 0.0
    return sum(float(value) * weight for value, weight in available) / total_weight


def _multi_factor_validation(pair: dict[str, Any], constraints: dict[str, Any] | None = None) -> dict[str, Any]:
    """Score one candidate across Primer3, sequence, thermo, and specificity checks."""
    constraints = constraints or {}
    primer3_score = _as_float(pair.get("primer3_score"))
    if primer3_score is None:
        penalty = _as_float(pair.get("pair_penalty"), 100.0) or 100.0
        primer3_score = max(0.0, 100.0 - penalty)
    mismatch_score = _clamp_score(100.0 * (1.0 - float(pair.get("mismatch_rate", 0.0) or 0.0)))

    tm_min = constraints.get("PRIMER_MIN_TM", 56.0)
    tm_opt = constraints.get("PRIMER_OPT_TM", 60.0)
    tm_max = constraints.get("PRIMER_MAX_TM", 64.0)
    tm_score = sum(
        _range_score(pair.get(key), tm_min, tm_opt, tm_max)
        for key in ("left_tm", "right_tm")
    ) / 2.0

    gc_min = _as_float(constraints.get("PRIMER_MIN_GC"), 30.0)
    gc_max = _as_float(constraints.get("PRIMER_MAX_GC"), 70.0)
    gc_opt = _as_float(constraints.get("PRIMER_OPT_GC_PERCENT"))
    if gc_opt is None:
        gc_opt = (gc_min + gc_max) / 2.0
    gc_score = sum(
        _range_score(pair.get(key), gc_min, gc_opt, gc_max)
        for key in ("left_gc", "right_gc")
    ) / 2.0

    product_ranges = constraints.get("PRIMER_PRODUCT_SIZE_RANGE") or []
    product_size = _as_float(pair.get("product_size"))
    product_score = 50.0
    if product_size is not None and product_ranges:
        range_scores = []
        for item in product_ranges:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                low, high = _as_float(item[0]), _as_float(item[1])
                if low is not None and high is not None:
                    range_scores.append(_range_score(product_size, low, (low + high) / 2.0, high))
        if range_scores:
            product_score = max(range_scores)

    left_thermo = pair.get("left_thermo") or {}
    right_thermo = pair.get("right_thermo") or {}
    pair_thermo = pair.get("pair_thermo") or {}
    primer_thermo_score = (
        _risk_score(left_thermo.get("hairpin_risk"))
        + _risk_score(left_thermo.get("homodimer_risk"))
        + _risk_score(right_thermo.get("hairpin_risk"))
        + _risk_score(right_thermo.get("homodimer_risk"))
    ) / 4.0
    pair_thermo_score = (
        _risk_score(pair_thermo.get("heterodimer_risk"))
        + _risk_score(pair_thermo.get("tm_diff_risk"))
    ) / 2.0
    end_stability_score = sum(
        _end_stability_score(pair_thermo.get(key))
        for key in ("end_stability_left", "end_stability_right")
    ) / 2.0
    thermo_score = (primer_thermo_score + pair_thermo_score + end_stability_score) / 3.0

    sequences = [pair.get("left_seq", "") or "", pair.get("right_seq", "") or ""]
    complexity_scores = []
    for sequence in sequences:
        run_length = _longest_homopolymer(sequence)
        if run_length <= 4:
            complexity_scores.append(100.0)
        elif run_length == 5:
            complexity_scores.append(60.0)
        else:
            complexity_scores.append(0.0)
    complexity_score = sum(complexity_scores) / len(complexity_scores) if complexity_scores else 50.0
    terminal_score = _terminal_gc_score(pair) / 4.0 * 100.0 if any(sequences) else 50.0

    # Specificity is optional. No evidence is represented as None, never as a
    # medium-confidence score. Whole-genome verification may arrive later.
    specificity_score: float | None = None
    specificity = pair.get("specificity")
    # The batch endpoint can also attach a local-template specificity report.
    # It remains useful evidence, but only whole-genome BLAST may contribute
    # to the specificity score or recommendation.
    local_template_report = isinstance(specificity, dict) and str(specificity.get("matching_model") or "").startswith(
        "IUPAC-compatible Hamming mismatch"
    )
    genome_score = (
        _specificity_evidence_score(specificity)
        if isinstance(specificity, dict) and not local_template_report
        else None
    )
    specificity_score = genome_score
    specificity_evidence_missing = isinstance(specificity, dict) and not local_template_report and genome_score is None
    specificity_conflict = False

    components: dict[str, float | None] = {
        "primer3": round(_clamp_score(primer3_score), 2),
        "template_match": round(mismatch_score, 2),
        "tm": round(tm_score, 2),
        "gc": round(gc_score, 2),
        "product_size": round(product_score, 2),
        "thermodynamics": round(thermo_score, 2),
        "sequence_complexity": round(complexity_score, 2),
        "terminal_gc": round(terminal_score, 2),
        "specificity": round(specificity_score, 2) if specificity_score is not None else None,
    }
    weights = VALIDATION_WEIGHTS
    validation_score = _weighted_component_score(components, weights)
    computational_score = _weighted_component_score(components, COMPUTATIONAL_WEIGHTS)
    verification_score = genome_score if genome_score is not None and not specificity_evidence_missing else None

    risks = [
        left_thermo.get("hairpin_risk"), left_thermo.get("homodimer_risk"),
        right_thermo.get("hairpin_risk"), right_thermo.get("homodimer_risk"),
        pair_thermo.get("heterodimer_risk"), pair_thermo.get("tm_diff_risk"),
    ]
    hard_fail_reasons: list[str] = []
    product_count = (
        _specificity_count(specificity, ("product_count",), "amplicons") or 0
        if isinstance(specificity, dict) and not local_template_report else 0
    )
    if product_count > 1:
        hard_fail_reasons.append("product_count_gt_one")
    if genome_score == 0.0:
        hard_fail_reasons.append("blast_no_valid_amplicon")
    elif genome_score is not None and genome_score < 45.0:
        hard_fail_reasons.append("blast_specificity_below_45")
    if "high" in risks:
        hard_fail_reasons.append("high_risk")
    hard_fail = bool(hard_fail_reasons)
    status_risks = [*risks, "warning"] if genome_score is not None and 45.0 <= genome_score < 70.0 else risks
    missing_component = any(value is None for value in components.values()) or specificity_evidence_missing
    if hard_fail:
        status = "fail"
    elif missing_component:
        status = "not_screened"
    elif validation_score < 45.0:
        status = "fail"
    elif "warning" in status_risks or validation_score < 70.0:
        status = "warning"
    else:
        status = "pass"
    recommendation_score = (
        0.65 * computational_score + 0.35 * verification_score
        if verification_score is not None
        else None
    )
    exclusion_reasons = list(hard_fail_reasons)
    if status == "not_screened":
        exclusion_reasons.append("verification_incomplete")
    elif status == "fail" and not hard_fail_reasons:
        exclusion_reasons.append("low_validation_score")

    pair["primer3_score"] = round(_clamp_score(primer3_score), 2)
    pair["specificity_conflict"] = specificity_conflict
    pair["computational_score"] = round(computational_score, 2)
    pair["verification_score"] = round(verification_score, 2) if verification_score is not None else None
    pair["recommendation_score"] = round(recommendation_score, 2) if recommendation_score is not None else None
    pair["recommendation_eligible"] = status in {"pass", "warning"}
    pair["recommendation_tier"] = RECOMMENDATION_TIERS[status]
    pair["exclusion_reasons"] = exclusion_reasons
    pair["validation_score"] = round(validation_score, 2)
    pair["validation_status"] = status
    pair["validation"] = {
        "status": status,
        "score": pair["validation_score"],
        "computational_score": pair["computational_score"],
        "verification_score": pair["verification_score"],
        "recommendation_score": pair["recommendation_score"],
        "recommendation_tier": pair["recommendation_tier"],
        "recommendation_eligible": pair["recommendation_eligible"],
        "exclusion_reasons": exclusion_reasons,
        "components": components,
        "checks": {
            "mismatch_count": pair.get("mismatch_count", 0),
            "mismatch_rate": pair.get("mismatch_rate", 0.0),
            "thermo_risks": risks,
            "hard_fail": hard_fail,
            "hard_fail_reasons": hard_fail_reasons,
            "specificity_evidence": {
                "genome_score": genome_score,
                "blast_score": genome_score,
                "bowtie_score": None,
                "score": specificity_score,
                "missing": specificity_evidence_missing,
                "conflict": False,
            },
        },
    }
    return pair


def _apply_pair_score(
    pair: dict[str, Any], template: str | None, *, validate: bool = True
) -> dict[str, Any]:
    """Attach mismatch-aware and multi-factor score fields to one Primer3 candidate.

    ``validate=False`` lets the design pipeline skip the default-constraint
    validation pass for a pool that is immediately ranked (and validated) with
    the real constraints; every other caller keeps the eager behaviour.
    """
    left_count, left_rate = _template_mismatch_metrics(
        pair.get("left_seq", ""), template, pair.get("left_start", 0), pair.get("left_length", 0)
    )
    right_length = pair.get("right_length", 0)
    right_start = pair.get("right_start", 0)
    try:
        right_window_start = int(right_start) - int(right_length) + 1
    except (TypeError, ValueError):
        right_window_start = -1
    right_count, right_rate = _template_mismatch_metrics(
        pair.get("right_seq", ""), template, right_window_start, right_length, True
    )
    internal_count, internal_rate = _template_mismatch_metrics(
        pair.get("internal_seq", ""), template, pair.get("internal_start", 0), pair.get("internal_length", 0)
    )
    mismatch_count = left_count + right_count + internal_count
    primer_bases = sum(
        len(clean_sequence(pair.get(key, "") or ""))
        for key in ("left_seq", "right_seq", "internal_seq")
    )
    mismatch_rate = round(mismatch_count / primer_bases, 6) if primer_bases else 0.0
    try:
        primer3_score = max(0.0, 100.0 - float(pair.get("pair_penalty", 0) or 0))
    except (TypeError, ValueError):
        primer3_score = 0.0
    pair["left_mismatch_count"] = left_count
    pair["right_mismatch_count"] = right_count
    pair["internal_mismatch_count"] = internal_count
    pair["left_mismatch_rate"] = left_rate
    pair["right_mismatch_rate"] = right_rate
    pair["internal_mismatch_rate"] = internal_rate
    pair["mismatch_count"] = mismatch_count
    pair["mismatch_rate"] = mismatch_rate
    pair["primer3_score"] = round(primer3_score, 2)
    pair["quality_score"] = round(primer3_score * (1.0 - mismatch_rate), 2)
    pair["quality"] = _quality_label(100.0 - pair["quality_score"] if pair.get("pair_penalty") is not None else None)
    if not validate:
        return pair
    return _multi_factor_validation(pair)


def _rank_pairs(
    pairs: list[dict[str, Any]],
    prefer_terminal_gc: bool = False,
    constraints: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Sort by safety/evidence tier first, then deterministic quality scores."""
    for pair in pairs:
        _multi_factor_validation(pair, constraints)
    ranked = sorted(
        pairs,
        key=lambda pair: (
            _validation_bucket(pair),
            -float(pair.get("recommendation_score") or pair.get("computational_score") or 0),
            -float(pair.get("validation_score", 0) or 0),
            -float(pair.get("quality_score", 0) or 0),
            -int(pair.get("terminal_gc_score", 0) or 0) if prefer_terminal_gc else 0,
            float(pair["pair_penalty"]) if pair.get("pair_penalty") is not None else float("inf"),
        ),
    )
    recommendation_rank = 0
    for rank, pair in enumerate(ranked, start=1):
        pair["rank"] = rank
        if pair.get("recommendation_eligible"):
            recommendation_rank += 1
            pair["recommendation_rank"] = recommendation_rank
        else:
            pair["recommendation_rank"] = None
    return ranked


def _prefilter_specificity_candidates(
    pairs: list[dict[str, Any]],
    requested_count: int,
    constraints: dict[str, Any] | None = None,
    prefer_terminal_gc: bool = False,
    already_ranked: bool = False,
    min_primer3_score: float = SPECIFICITY_PREFILTER_MIN_PRIMER3_SCORE,
    min_validation_score: float = SPECIFICITY_PREFILTER_MIN_VALIDATION_SCORE,
    candidate_multiplier: int = SPECIFICITY_CANDIDATE_MULTIPLIER,
    candidate_cap: int = MAX_SPECIFICITY_CANDIDATES,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Keep only quality candidates before expensive genome-wide screening.

    Primer3 already applies hard design constraints, but a large candidate pool
    still contains low-ranking pairs and thermodynamically risky pairs.  This
    stage removes those candidates, then caps the remaining pool for Bowtie/BLAST.
    A small fallback can keep the requested result count available when a
    candidate is only low-scoring; high thermodynamic-risk pairs are never
    reintroduced, and any shortfall is reported in the audit metadata.
    """
    ranked = list(pairs) if already_ranked else (_rank_pairs(list(pairs), prefer_terminal_gc=prefer_terminal_gc, constraints=constraints) if pairs else [])
    options = _normalise_specificity_prefilter_options(
        requested_count,
        min_primer3_score=min_primer3_score,
        min_validation_score=min_validation_score,
        candidate_multiplier=candidate_multiplier,
        candidate_cap=candidate_cap,
    )
    requested = max(1, int(requested_count or 1))
    min_primer3_score = float(options["min_primer3_score"])
    min_validation_score = float(options["min_validation_score"])
    candidate_multiplier = int(options["candidate_multiplier"])
    candidate_cap = int(options["candidate_cap"])
    screening_cap = min(candidate_cap, max(requested, requested * candidate_multiplier))
    eligible: list[dict[str, Any]] = []
    high_thermo_rejected = 0
    hard_fail_rejected = 0
    low_score_rejected = 0
    hard_fail_ids: set[int] = set()

    for pair in ranked:
        primer3_score = _as_float(pair.get("primer3_score"), 0.0) or 0.0
        validation_score = _as_float(pair.get("validation_score"), 0.0) or 0.0
        reasons: list[str] = []
        if primer3_score < min_primer3_score:
            reasons.append("low_primer3_score")
        if validation_score < min_validation_score:
            reasons.append("low_validation_score")
        thermo_risks = [
            (pair.get("left_thermo") or {}).get("hairpin_risk"),
            (pair.get("left_thermo") or {}).get("homodimer_risk"),
            (pair.get("right_thermo") or {}).get("hairpin_risk"),
            (pair.get("right_thermo") or {}).get("homodimer_risk"),
            (pair.get("pair_thermo") or {}).get("heterodimer_risk"),
            (pair.get("pair_thermo") or {}).get("tm_diff_risk"),
            (pair.get("pair_thermo") or {}).get("end_stability_left_risk"),
            (pair.get("pair_thermo") or {}).get("end_stability_right_risk"),
        ]
        hard_fail = bool(((pair.get("validation") or {}).get("checks") or {}).get("hard_fail"))
        if "high" in thermo_risks:
            reasons.append("high_thermodynamic_risk")
        if hard_fail:
            reasons.append("hard_failure")
            hard_fail_rejected += 1
            hard_fail_ids.add(id(pair))
        if any(reason in {"low_primer3_score", "low_validation_score"} for reason in reasons):
            low_score_rejected += 1
        if "high_thermodynamic_risk" in reasons:
            high_thermo_rejected += 1
        if not reasons:
            eligible.append(pair)

    ordered_eligible, redundant_count = _prioritize_diverse_candidates(eligible)
    selected = ordered_eligible[:screening_cap]
    selected_ids = {id(pair) for pair in selected}
    fallback_count = 0
    minimum_keep = min(len(ranked), requested)
    if len(selected) < minimum_keep:
        for pair in ranked:
            if id(pair) in selected_ids or id(pair) in hard_fail_ids:
                continue
            selected.append(pair)
            selected_ids.add(id(pair))
            fallback_count += 1
            if len(selected) >= minimum_keep:
                break

    metadata = {
        "method": "evidence_tier_score_thermodynamics_and_diversity",
        "min_primer3_score": min_primer3_score,
        "min_validation_score": min_validation_score,
        "candidate_multiplier": candidate_multiplier,
        "candidate_cap": candidate_cap,
        "input_count": len(ranked),
        "eligible_count": len(eligible),
        "selected_count": len(selected),
        "filtered_count": max(0, len(ranked) - len(selected)),
        "low_score_rejected_count": low_score_rejected,
        "high_thermo_rejected_count": high_thermo_rejected,
        "hard_fail_rejected_count": hard_fail_rejected,
        "fallback_count": fallback_count,
        "fallback_shortfall": max(0, minimum_keep - len(selected)),
        "diverse_count": max(0, len(eligible) - redundant_count),
        "repeated_primer_count": redundant_count,
        "screening_cap": screening_cap,
    }
    return selected, metadata


def _thermo_result_to_dict(result: Any) -> dict[str, Any]:
    """Convert a Primer3 ThermoResult-like object to auditable risk fields."""
    if isinstance(result, dict):
        getter = result.get
    else:
        def getter(key, default=None):
            return getattr(result, key, default)
    dg = getter("dg")
    dg_kcal = _dg_kcal(dg)
    structure_found = bool(getter("structure_found", False))
    tm = _as_float(getter("tm"))
    if not structure_found:
        risk = "pass"
    elif tm is None:
        risk = "unknown"
    elif tm > THERMO_THRESHOLDS["max_structure_tm_c"]:
        risk = "high"
    elif tm >= THERMO_THRESHOLDS["warning_structure_tm_c"]:
        risk = "warning"
    else:
        risk = "pass"
    return {
        "structure_found": structure_found,
        "tm": tm,
        "dg": dg,
        "dg_kcal_per_mol": dg_kcal,
        "dh": getter("dh"),
        "ds": getter("ds"),
        "risk": risk,
        "tm_risk": risk,
        "dg_risk": _dg_risk(dg_kcal),
        "threshold_tm_c": THERMO_THRESHOLDS["max_structure_tm_c"],
    }


def _thermo_failure(operation: str, exc: Exception) -> tuple[str, dict[str, str]]:
    """Map a thermo exception to an explicit, safe caller-facing status."""
    details = getattr(exc, "details", {}) or {}
    if isinstance(exc, Primer3Error) and details.get("capability") == "thermodynamics":
        return "unavailable", {
            "code": str(details.get("reason", "thermodynamics_unavailable")),
            "message": getattr(exc, "message", str(exc)),
        }

    logger.warning("Thermodynamic operation %s failed", operation, exc_info=True)
    return "error", {
        "code": f"{operation}_calculation_failed",
        "message": f"{operation.replace('_', ' ').capitalize()} calculation failed.",
    }


def _end_stability_measurement(
    runner, seq1: str, seq2: str, side: str
) -> tuple[float | None, str, dict[str, str] | None]:
    """Calculate one directional 3' end-stability measurement."""
    if not seq1 or not seq2:
        return None, "unavailable", {
            "code": "missing_primer_sequence",
            "message": f"{side.capitalize()} primer end stability requires both primer sequences.",
        }

    operation = f"end_stability_{side}"
    endpoint_key = (seq1, seq2)
    cached_endpoint = _END_STABILITY_CACHE.get(endpoint_key)
    if cached_endpoint is not None and cached_endpoint[3] is runner:
        return cached_endpoint[:3]
    try:
        result = runner.calc_end_stability(seq1, seq2)
    except Exception as exc:
        status, error = _thermo_failure(operation, exc)
        return None, status, error

    raw_dg = result.get("dg") if isinstance(result, dict) else getattr(result, "dg", None)
    dg_kcal = _dg_kcal(raw_dg)
    if dg_kcal is None:
        # Values are cacheable, failures are not: a capability probe may
        # legitimately fail once and succeed after the engine is provisioned.
        return None, "unavailable", {
            "code": "end_stability_value_unavailable",
            "message": f"{side.capitalize()} primer end stability did not return a usable dG value.",
        }
    outcome = (dg_kcal, "available", None)
    if len(_END_STABILITY_CACHE) >= _THERMO_REPORT_CACHE_MAX:
        _END_STABILITY_CACHE.popitem(last=False)
    _END_STABILITY_CACHE[endpoint_key] = (*outcome, runner)
    return outcome


def _primer_thermo_report(runner, sequence: str) -> dict[str, Any]:
    """Compute (and memoise) the single-primer thermo report for a sequence.

    A candidate pool of *n* pairs resolves to only a few distinct primers, so
    the same hairpin/homodimer/Tm triple is requested dozens of times per
    design. The report is a pure function of the cleaned sequence within one
    design request, therefore it is cached.
    """
    cleaned = clean_sequence(sequence)
    cache_key = (id(runner), cleaned)
    cached = _THERMO_REPORT_CACHE.get(cache_key)
    if cached is not None:
        return cached

    # Structure searches only need the amplification-relevant window; keeping
    # this separate from calc_tm preserves the exact Primer3 Tm calculation.
    structure_seq = cleaned[:_THERMO_STRUCTURE_MAX_NN_LENGTH]
    try:
        hairpin = _thermo_result_to_dict(runner.calc_hairpin(structure_seq))
    except Exception:
        hairpin = {"structure_found": False, "tm": None, "dg": None,
                   "dg_kcal_per_mol": None, "dh": None, "ds": None, "risk": "unknown"}
    try:
        homodimer = _thermo_result_to_dict(runner.calc_homodimer(structure_seq))
    except Exception:
        homodimer = {"structure_found": False, "tm": None, "dg": None,
                     "dg_kcal_per_mol": None, "dh": None, "ds": None, "risk": "unknown"}
    try:
        tm = runner.calc_tm(cleaned)
    except Exception:
        tm = None

    risks = [hairpin["risk"], homodimer["risk"]]
    if "high" in risks:
        risk_level = "high"
    elif "warning" in risks:
        risk_level = "warning"
    elif all(r == "pass" for r in risks):
        risk_level = "pass"
    else:
        risk_level = "unknown"

    report = {
        "sequence": cleaned,
        "tm": tm,
        "hairpin_dg": hairpin.get("dg_kcal_per_mol"),
        "hairpin_tm": hairpin.get("tm"),
        "homodimer_dg": homodimer.get("dg_kcal_per_mol"),
        "homodimer_tm": homodimer.get("tm"),
        "hairpin_risk": hairpin["risk"],
        "homodimer_risk": homodimer["risk"],
        "risk_level": risk_level,
    }
    if len(_THERMO_REPORT_CACHE) >= _THERMO_REPORT_CACHE_MAX:
        _THERMO_REPORT_CACHE.popitem(last=False)
    _THERMO_REPORT_CACHE[cache_key] = report
    return report


def _pair_thermo_report(runner, left_seq: str, right_seq: str,
                        left_tm: float | None, right_tm: float | None) -> dict[str, Any]:
    """Compute (and memoise) the primer-pair thermo report.

    The pair report depends only on the two primer sequences; the Tm values are
    derived from them, so the cache key is the ordered pair. Repeated scoring
    passes over the same candidate pool reuse the first computation.
    """
    pair_key = (id(runner), left_seq, right_seq)
    cached_pair = _PAIR_THERMO_REPORT_CACHE.get(pair_key)
    if cached_pair is not None:
        return cached_pair

    report = _compute_pair_thermo_report(runner, left_seq, right_seq, left_tm, right_tm)
    # Only fully resolved reports are cacheable. A report carrying an
    # `unavailable` / `error` status may reflect a transient engine state, so
    # retrying it on the next call keeps capability probing honest.
    statuses = (
        report.get("end_stability_left_status"),
        report.get("end_stability_right_status"),
    )
    if all(status == "available" for status in statuses):
        if len(_PAIR_THERMO_REPORT_CACHE) >= _THERMO_REPORT_CACHE_MAX:
            _PAIR_THERMO_REPORT_CACHE.popitem(last=False)
        _PAIR_THERMO_REPORT_CACHE[pair_key] = report
    return report


def _compute_pair_thermo_report(runner, left_seq: str, right_seq: str,
                                left_tm: float | None, right_tm: float | None) -> dict[str, Any]:
    """Uncached primer-pair thermo computation."""
    if not left_seq or not right_seq:
        _, left_status, left_error = _end_stability_measurement(
            runner, left_seq, right_seq, "left"
        )
        _, right_status, right_error = _end_stability_measurement(
            runner, right_seq, left_seq, "right"
        )
        return {
            "heterodimer_dg": None,
            "heterodimer_tm": None,
            "heterodimer_risk": "unknown",
            "tm_diff": None,
            "tm_diff_risk": "unknown",
            "end_stability_left": None,
            "end_stability_right": None,
            "end_stability_left_status": left_status,
            "end_stability_right_status": right_status,
            "end_stability_left_error": left_error,
            "end_stability_right_error": right_error,
        }
    try:
        heterodimer = _thermo_result_to_dict(runner.calc_heterodimer(left_seq, right_seq))
    except Exception:
        heterodimer = {"dg_kcal_per_mol": None, "tm": None, "risk": "unknown"}

    tm_diff = None
    tm_diff_risk = "unknown"
    if left_tm is not None and right_tm is not None:
        tm_diff = round(abs(float(left_tm) - float(right_tm)), 3)
        if tm_diff <= THERMO_THRESHOLDS["max_tm_difference_c"]:
            tm_diff_risk = "pass"
        elif tm_diff <= THERMO_THRESHOLDS["max_tm_difference_c"] + 3.0:
            tm_diff_risk = "warning"
        else:
            tm_diff_risk = "high"

    # End stability is directional: reverse the arguments for the right
    # primer so both 3' ends are measured independently.
    end_stab_left, left_status, left_error = _end_stability_measurement(
        runner, left_seq, right_seq, "left"
    )
    end_stab_right, right_status, right_error = _end_stability_measurement(
        runner, right_seq, left_seq, "right"
    )

    left_end_value = abs(end_stab_left) if end_stab_left is not None else None
    right_end_value = abs(end_stab_right) if end_stab_right is not None else None
    def end_risk(value, status):
        if status != "available":
            return "unknown"
        if value is None:
            return "unknown"
        if value > THERMO_THRESHOLDS["max_end_stability_kcal_per_mol"]:
            return "high"
        if value > THERMO_THRESHOLDS["warning_end_stability_kcal_per_mol"]:
            return "warning"
        return "pass"

    return {
        "heterodimer": heterodimer,
        "heterodimer_dg": heterodimer.get("dg_kcal_per_mol"),
        "heterodimer_tm": heterodimer.get("tm"),
        "heterodimer_risk": heterodimer.get("risk", "unknown"),
        "tm_diff": tm_diff,
        "tm_diff_risk": tm_diff_risk,
        # Existing negative dG fields remain stable for exports and callers.
        "end_stability_left": end_stab_left,
        "end_stability_right": end_stab_right,
        "end_stability_left_kcal_per_mol": left_end_value,
        "end_stability_right_kcal_per_mol": right_end_value,
        "end_stability_left_risk": end_risk(left_end_value, left_status),
        "end_stability_right_risk": end_risk(right_end_value, right_status),
        "end_stability_threshold_kcal_per_mol": THERMO_THRESHOLDS["max_end_stability_kcal_per_mol"],
        "end_stability_left_status": left_status,
        "end_stability_right_status": right_status,
        "end_stability_left_error": left_error,
        "end_stability_right_error": right_error,
    }


def _strict_span_to_display(index_map: list[int], start: int, length: int) -> tuple[int, int]:
    """Map a 0-based half-open span on the strict template to display coordinates.

    ``index_map[i]`` is the 0-based index, in the original (display) template, of
    the i-th Primer3-safe base.  Both the start and the exclusive end are
    converted so the returned span bounds exactly the same bases.
    """
    return index_map[start], index_map[start + length - 1] + 1


def _attach_reference_interval(
    pair: dict[str, Any],
    template: str | None,
    seqid: str | None = None,
    offset: int = 0,
    index_map: list[int] | None = None,
) -> dict[str, Any]:
    """Attach export-ready interval, strand, and amplicon template fields.

    Coordinates are reported in the *display* (original) template system: the
    same sequence exposed as the response-level ``template_sequence`` and
    measured by ``metrics.sequence_length``.  When ``strict_bases_only`` removed
    degenerate characters before Primer3 ran, ``index_map`` translates the
    Primer3 (strict) positions back onto that original template so genomic
    coordinates never drift.  Components that Primer3 did not pick get ``None``
    coordinates instead of a fabricated ``(0, 0)`` (which inverted right/probe
    intervals in single-oligo modes).
    """
    if not template:
        return pair
    template = clean_sequence(template)

    def _opt_int(value: Any) -> int | None:
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    left_start = _opt_int(pair.get("left_start"))
    left_length = _opt_int(pair.get("left_length"))
    right_start = _opt_int(pair.get("right_start"))
    right_length = _opt_int(pair.get("right_length"))
    internal_start = _opt_int(pair.get("internal_start"))
    internal_length = _opt_int(pair.get("internal_length"))
    offset = _opt_int(offset) or 0

    left_present = left_start is not None and left_length is not None and left_length > 0
    right_present = right_start is not None and right_length is not None and right_length > 0
    internal_present = internal_start is not None and internal_length is not None and internal_length > 0

    def _to_display(start: int, length: int) -> tuple[int, int]:
        if index_map is None:
            return start, start + length
        return _strict_span_to_display(index_map, start, length)

    if left_present:
        left_display_start, left_end = _to_display(left_start, left_length)
    else:
        left_display_start = left_end = None

    if right_present:
        # Primer3 reports the right primer's 3' end; its binding window starts
        # ``right_length`` bases earlier.
        right_binding_start, right_end = _to_display(
            right_start - right_length + 1, right_length
        )
    else:
        right_binding_start = right_end = None

    if internal_present:
        internal_display_start, internal_end = _to_display(internal_start, internal_length)
    else:
        internal_display_start = internal_end = None

    pair["left_start"] = left_display_start
    pair["left_length"] = left_length if left_present else None
    pair["left_end"] = left_end
    pair["right_start"] = (right_end - 1) if right_present else None
    pair["right_length"] = right_length if right_present else None
    pair["right_binding_start"] = right_binding_start
    pair["right_end"] = right_end
    pair["internal_start"] = internal_display_start if internal_present else None
    pair["internal_length"] = internal_length if internal_present else None
    pair["left_strand"] = "+"
    pair["right_strand"] = "-"

    # Amplicon span in display coordinates: both oligos when available, else the
    # single selected component (probe-only runs use the probe).
    if left_present and right_present:
        product_start, product_end = left_display_start, right_end
    elif left_present:
        product_start, product_end = left_display_start, left_end
    elif right_present:
        product_start, product_end = right_binding_start, right_end
    elif internal_present:
        product_start, product_end = internal_display_start, internal_end
    else:
        product_start = product_end = None
    if (
        product_start is not None
        and product_end is not None
        and 0 <= product_start < product_end <= len(template)
    ):
        product_sequence = template[product_start:product_end]
        pair["product_sequence"] = product_sequence
        # This is the reference template sequence for the amplicon interval.
        pair["template_sequence"] = product_sequence
        pair["template_start"] = product_start
        pair["template_end"] = product_end

    if seqid:
        pair["genome_seqid"] = seqid
        pair["coordinate_system"] = "chromosome"
        pair["left_genomic_start"] = offset + left_display_start + 1 if left_present else None
        pair["left_genomic_end"] = offset + left_end if left_present else None
        pair["right_genomic_start"] = offset + right_binding_start + 1 if right_present else None
        pair["right_genomic_end"] = offset + right_end if right_present else None
        pair["internal_genomic_start"] = offset + internal_display_start + 1 if internal_present else None
        pair["internal_genomic_end"] = offset + internal_end if internal_present else None
    else:
        pair["coordinate_system"] = "template"
    return pair



def _primer_results_to_pairs(
    runner,
    result: dict[str, Any],
    template_sequence: str | None = None,
    *,
    validate: bool = True,
) -> list[dict[str, Any]]:
    """Convert Primer3 raw result dict into list of PrimerPair dicts matching schema."""
    pair_count = int(result.get("PRIMER_PAIR_NUM_RETURNED", 0) or 0)
    pairs = []
    if pair_count == 0:
        left_count = int(result.get("PRIMER_LEFT_NUM_RETURNED", 0) or 0)
        right_count = int(result.get("PRIMER_RIGHT_NUM_RETURNED", 0) or 0)
        internal_count = int(result.get("PRIMER_INTERNAL_NUM_RETURNED", 0) or 0)
        single_count = max(left_count, right_count, internal_count)
        for idx in range(single_count):
            left_loc = result.get(f"PRIMER_LEFT_{idx}")
            right_loc = result.get(f"PRIMER_RIGHT_{idx}")
            internal_loc = result.get(f"PRIMER_INTERNAL_{idx}")
            left_seq = result.get(f"PRIMER_LEFT_{idx}_SEQUENCE", "")
            right_seq = result.get(f"PRIMER_RIGHT_{idx}_SEQUENCE", "")
            internal_seq = result.get(f"PRIMER_INTERNAL_{idx}_SEQUENCE", "")
            left_start, left_len = (left_loc[0], left_loc[1]) if isinstance(left_loc, (list, tuple)) and len(left_loc) >= 2 else (0, 0)
            right_start, right_len = (right_loc[0], right_loc[1]) if isinstance(right_loc, (list, tuple)) and len(right_loc) >= 2 else (0, 0)
            internal_start, internal_len = (internal_loc[0], internal_loc[1]) if isinstance(internal_loc, (list, tuple)) and len(internal_loc) >= 2 else (0, 0)
            left_thermo = _primer_thermo_report(runner, left_seq) if left_seq else None
            right_thermo = _primer_thermo_report(runner, right_seq) if right_seq else None
            penalty = result.get(f"PRIMER_LEFT_{idx}_PENALTY") or result.get(f"PRIMER_RIGHT_{idx}_PENALTY") or result.get(f"PRIMER_INTERNAL_{idx}_PENALTY")
            pairs.append({
                "pair_id": idx,
                "left_seq": left_seq,
                "right_seq": right_seq,
                "internal_seq": internal_seq,
                "internal_start": internal_start,
                "internal_length": internal_len,
                "left_start": left_start,
                "left_length": left_len,
                "right_start": right_start,
                "right_length": right_len,
                "product_size": result.get(f"PRIMER_PAIR_{idx}_PRODUCT_SIZE") or 0,
                "left_tm": result.get(f"PRIMER_LEFT_{idx}_TM"),
                "right_tm": result.get(f"PRIMER_RIGHT_{idx}_TM"),
                "left_gc": result.get(f"PRIMER_LEFT_{idx}_GC_PERCENT"),
                "right_gc": result.get(f"PRIMER_RIGHT_{idx}_GC_PERCENT"),
                "internal_tm": result.get(f"PRIMER_INTERNAL_{idx}_TM"),
                "internal_gc": result.get(f"PRIMER_INTERNAL_{idx}_GC_PERCENT"),
                "pair_penalty": penalty or 0,
                "quality": _quality_label(penalty),
                "left_thermo": left_thermo,
                "right_thermo": right_thermo,
                "pair_thermo": None,
                "compl_any": 0,
                "compl_end": 0,
            })
            pairs[-1] = _attach_reference_interval(pairs[-1], template_sequence)
            pairs[-1] = _apply_pair_score(pairs[-1], template_sequence, validate=validate)
        if pairs:
            return _rank_pairs(pairs)
    for idx in range(pair_count):
        left_loc = result.get(f"PRIMER_LEFT_{idx}")
        right_loc = result.get(f"PRIMER_RIGHT_{idx}")
        left_start, left_len = (left_loc[0], left_loc[1]) if isinstance(left_loc, (list, tuple)) and len(left_loc) >= 2 else (0, 0)
        right_start, right_len = (right_loc[0], right_loc[1]) if isinstance(right_loc, (list, tuple)) and len(right_loc) >= 2 else (0, 0)

        left_seq = result.get(f"PRIMER_LEFT_{idx}_SEQUENCE", "")
        right_seq = result.get(f"PRIMER_RIGHT_{idx}_SEQUENCE", "")
        left_tm = result.get(f"PRIMER_LEFT_{idx}_TM")
        right_tm = result.get(f"PRIMER_RIGHT_{idx}_TM")
        left_gc = result.get(f"PRIMER_LEFT_{idx}_GC_PERCENT")
        right_gc = result.get(f"PRIMER_RIGHT_{idx}_GC_PERCENT")
        product_size = result.get(f"PRIMER_PAIR_{idx}_PRODUCT_SIZE")
        penalty = result.get(f"PRIMER_PAIR_{idx}_PENALTY")
        compl_any = result.get(f"PRIMER_PAIR_{idx}_COMPL_ANY_TH", 0)
        compl_end = result.get(f"PRIMER_PAIR_{idx}_COMPL_END_TH", 0)

        left_thermo = _primer_thermo_report(runner, left_seq) if left_seq else None
        right_thermo = _primer_thermo_report(runner, right_seq) if right_seq else None
        pair_thermo = _pair_thermo_report(runner, left_seq, right_seq,
                                          left_thermo["tm"] if left_thermo else left_tm,
                                          right_thermo["tm"] if right_thermo else right_tm)

        pairs.append({
            "pair_id": idx,
            "left_seq": left_seq,
            "right_seq": right_seq,
            "left_start": left_start,
            "left_length": left_len,
            "right_start": right_start,
            "right_length": right_len,
            "product_size": product_size,
            "left_tm": left_tm,
            "right_tm": right_tm,
            "left_gc": left_gc,
            "right_gc": right_gc,
            "pair_penalty": penalty,
            "quality": _quality_label(penalty),
            "left_thermo": {
                "sequence": left_seq,
                "tm": left_thermo["tm"] if left_thermo else None,
                "hairpin_dg": left_thermo["hairpin_dg"] if left_thermo else None,
                "hairpin_tm": left_thermo["hairpin_tm"] if left_thermo else None,
                "homodimer_dg": left_thermo["homodimer_dg"] if left_thermo else None,
                "homodimer_tm": left_thermo["homodimer_tm"] if left_thermo else None,
                "hairpin_risk": left_thermo["hairpin_risk"] if left_thermo else "unknown",
                "homodimer_risk": left_thermo["homodimer_risk"] if left_thermo else "unknown",
            } if left_thermo else None,
            "right_thermo": {
                "sequence": right_seq,
                "tm": right_thermo["tm"] if right_thermo else None,
                "hairpin_dg": right_thermo["hairpin_dg"] if right_thermo else None,
                "hairpin_tm": right_thermo["hairpin_tm"] if right_thermo else None,
                "homodimer_dg": right_thermo["homodimer_dg"] if right_thermo else None,
                "homodimer_tm": right_thermo["homodimer_tm"] if right_thermo else None,
                "hairpin_risk": right_thermo["hairpin_risk"] if right_thermo else "unknown",
                "homodimer_risk": right_thermo["homodimer_risk"] if right_thermo else "unknown",
            } if right_thermo else None,
            "pair_thermo": pair_thermo,
            "compl_any": compl_any or 0,
            "compl_end": compl_end or 0,
        })
        pairs[-1] = _attach_reference_interval(pairs[-1], template_sequence)
        pairs[-1] = _apply_pair_score(pairs[-1], template_sequence, validate=validate)
    return _rank_pairs(pairs)


def _optimization_attempts(base_args: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Generate progressively relaxed parameter sets for auto-optimize."""
    relaxed = dict(base_args)
    relaxed.update({
        "PRIMER_MIN_TM": min(float(relaxed.get("PRIMER_MIN_TM", 56.0)), 54.0),
        "PRIMER_MAX_TM": max(float(relaxed.get("PRIMER_MAX_TM", 64.0)), 68.0),
        "PRIMER_MIN_GC": min(float(relaxed.get("PRIMER_MIN_GC", 30.0)), 20.0),
        "PRIMER_MAX_GC": max(float(relaxed.get("PRIMER_MAX_GC", 70.0)), 80.0),
        "PRIMER_MIN_SIZE": min(int(relaxed.get("PRIMER_MIN_SIZE", 18)), 16),
        "PRIMER_MAX_SIZE": max(int(relaxed.get("PRIMER_MAX_SIZE", 27)), 32),
    })

    wider_product = dict(relaxed)
    existing_ranges = base_args.get("PRIMER_PRODUCT_SIZE_RANGE", [[80, 400]])
    widened = []
    ranges = existing_ranges if isinstance(existing_ranges, list) else [[80, 400]]
    for item in ranges:
        if isinstance(item, (list, tuple)) and len(item) == 2:
            low = max(40, int(item[0]) - 100)
            high = max(low + 40, int(item[1]) + 500)
            widened.append([low, high])
    wider_product["PRIMER_PRODUCT_SIZE_RANGE"] = widened or [[60, 1200]]

    broad = dict(wider_product)
    broad["PRIMER_PRODUCT_SIZE_RANGE"] = [[60, 1200]]

    return [
        ("Relax Tm/GC/Size", relaxed),
        ("Widen product range", wider_product),
        ("Broad fallback", broad),
    ]


def _diff_args(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    changes = []
    for key in sorted(set(before) | set(after)):
        old = before.get(key)
        new = after.get(key)
        if old != new:
            changes.append({"key": key, "before": old, "after": new})
    return changes


def _apply_boundary_protection(seq_args: dict[str, Any], config: dict[str, Any] | bool | None,
                                template_length: int,
                                product_max: int | None = None) -> dict[str, Any]:
    """Apply boundary protection: constrain primers to windows flanking targets.

    When the caller does not pass an explicit window size, the window is
    widened so it never silently caps the requested PCR product size.  A
    product spanning both flanking windows is at most 2*size + target; using
    at least ceil(product_max/2) guarantees the expressed product range stays
    reachable.

    ``config`` accepts the shapes the request schema allows:

    * ``None`` -- the client omitted the field (legacy API clients).  Retained
      as "enabled" for backward compatibility; only the web UI ever sends an
      explicit off value.
    * ``False`` / ``True`` -- an explicit whole-feature toggle.
    * ``dict`` -- ``{"enabled": bool, "size": int}; ``enabled`` defaults to
      ``True`` when the key is absent, and an explicit ``False`` disables the
      feature.
    """
    if isinstance(config, dict):
        settings = config
        enabled = bool(settings.get("enabled", True))
    elif config is None:
        settings = {}
        enabled = True
    else:
        settings = {}
        enabled = bool(config)
    explicit_size = settings.get("size")
    size = int(explicit_size) if explicit_size else 100
    if not explicit_size and product_max:
        size = max(size, math.ceil(product_max / 2))
    size = max(1, int(size))
    if not enabled:
        return {"enabled": False, "size": size, "targets": [],
                "pair_ok_regions": [], "included_region": None,
                "message": "Boundary protection disabled."}

    target_val = seq_args.get("SEQUENCE_TARGET")
    targets = []
    if target_val is None:
        return {"enabled": True, "size": size, "targets": [],
                "pair_ok_regions": [], "included_region": None,
                "message": "Boundary protection enabled but no target specified."}
    if isinstance(target_val, (list, tuple)):
        if len(target_val) == 2 and all(isinstance(v, (int, float)) for v in target_val):
            targets = [[int(target_val[0]), int(target_val[1])]]
        else:
            for item in target_val:
                if isinstance(item, (list, tuple)) and len(item) == 2:
                    targets.append([int(item[0]), int(item[1])])

    pair_ok_regions = []
    included_ranges = []
    for start, length in targets:
        target_end = start + length
        if start < 0 or length <= 0 or target_end > template_length:
            raise ValidationError(
                f"Target region [{start}, {length}] is outside template bounds",
                details={"target": [start, length], "template_length": template_length},
            )
        left_start = max(0, start - size)
        left_len = start - left_start
        right_start = target_end
        right_len = min(size, template_length - right_start)
        if left_len <= 0 or right_len <= 0:
            raise ValidationError(
                "Target is too close to sequence edge for boundary protection",
                details={"target": [start, length], "size": size},
            )
        pair_ok_regions.append([left_start, left_len, right_start, right_len])
        included_ranges.append((left_start, right_start + right_len))

    if included_ranges:
        inc_start = min(s for s, _ in included_ranges)
        inc_end = max(e for _, e in included_ranges)
        existing = seq_args.get("SEQUENCE_INCLUDED_REGION")
        if existing:
            ex_list = list(existing) if isinstance(existing, (list, tuple)) else None
            if ex_list and len(ex_list) == 2:
                ex_start = int(ex_list[0])
                ex_end = ex_start + int(ex_list[1])
                if ex_start <= inc_start and ex_end >= inc_end:
                    pass  # existing is larger, keep it
                else:
                    seq_args["SEQUENCE_INCLUDED_REGION"] = [inc_start, inc_end - inc_start]
            else:
                seq_args["SEQUENCE_INCLUDED_REGION"] = [inc_start, inc_end - inc_start]
        else:
            seq_args["SEQUENCE_INCLUDED_REGION"] = [inc_start, inc_end - inc_start]

    seq_args["SEQUENCE_PRIMER_PAIR_OK_REGION_LIST"] = pair_ok_regions
    return {
        "enabled": True,
        "size": size,
        "targets": targets,
        "pair_ok_regions": pair_ok_regions,
        "included_region": seq_args.get("SEQUENCE_INCLUDED_REGION"),
        "message": f"Boundary protection: {size} bp flanking windows.",
    }


class DesignService:
    """Primer3 design service - orchestrates primer design with preset merging,
    auto-optimization, and thermodynamic analysis."""

    def __init__(self, preset_repo: PresetRepository | None = None):
        self._presets = preset_repo or get_preset_repository()

    def _score_with_bowtie(self, pairs: list[dict[str, Any]], request_data: dict[str, Any]) -> dict[str, Any]:
        """Run the opt-in legacy 10 KB Bowtie candidate scoring.

        Automatic design verification is queued as a whole-genome job by the API.
        This path remains available for explicit legacy API clients, while a
        missing executable or failed local index never makes Primer3 unavailable.
        """
        skipped = {"status": "skipped", "scope": None, "summary": None, "message": None, "error": None}
        if not bool(request_data.get("bowtie_window_scoring", False)):
            skipped["message"] = "Synchronous 10 KB Bowtie scoring is disabled; automatic verification runs genome-wide."
            return skipped
        genome_id = request_data.get("genome_id")
        seqid = request_data.get("coordinate_seqid")
        start = request_data.get("context_window_start")
        end = request_data.get("context_window_end")
        if not genome_id or not seqid or start is None or end is None:
            skipped["message"] = "A genomic coordinate and 10 KB context window are required for synchronous Bowtie scoring."
            return skipped
        if not all(pair.get("left_seq") and pair.get("right_seq") for pair in pairs):
            skipped["message"] = "Bowtie pair scoring requires both forward and reverse primer sequences."
            return skipped
        if len(pairs) > MAX_SYNC_PAIRS:
            skipped["message"] = f"Bowtie scoring skipped for candidate pools larger than {MAX_SYNC_PAIRS} pairs."
            return skipped
        try:
            result = get_bowtie_service().score_window(
                str(genome_id),
                str(seqid),
                int(start),
                int(end),
                pairs,
                params={
                    "max_mismatches": request_data.get("bowtie_max_mismatches", 2),
                    "site_limit": request_data.get("bowtie_site_limit", 100),
                },
            )
            reports = {
                str(report.get("pair_id", report.get("pair_index", index))): report
                for index, report in enumerate(result.get("reports", []))
            }
            for index, pair in enumerate(pairs):
                pair_id = pair.get("pair_id", index)
                report = reports.get(str(pair_id))
                if report is None:
                    continue
                pair["bowtie"] = {
                    "scope": result.get("scope", "10kb_window"),
                    "seqid": result.get("seqid"),
                    "window_start": result.get("window_start"),
                    "window_end": result.get("window_end"),
                    "left_score": report.get("left_score", 0.0),
                    "right_score": report.get("right_score", 0.0),
                    "pair_score": report.get("pair_score", 0.0),
                    "left_mismatch_rate": report.get("left_mismatch_rate", 1.0),
                    "right_mismatch_rate": report.get("right_mismatch_rate", 1.0),
                    "left": report.get("left", {}),
                    "right": report.get("right", {}),
                    "left_hits": report.get("left_hits", []),
                    "right_hits": report.get("right_hits", []),
                    "amplicons": report.get("amplicons", []),
                    "amplicon_count": report.get("amplicon_count", 0),
                    "on_target_amplicon_count": report.get("on_target_amplicon_count", 0),
                    "off_target_amplicon_count": report.get("off_target_amplicon_count", 0),
                    "size_match_amplicon_count": report.get("size_match_amplicon_count", 0),
                    "unclassified_amplicon_count": report.get("unclassified_amplicon_count", 0),
                    "target_status": report.get("target_status", "unclassified"),
                    "expected_target": report.get("expected_target", {}),
                    "status": report.get("status", "warning"),
                }
            return {
                "status": "completed",
                "scope": result.get("scope", "10kb_window"),
                "summary": result.get("summary"),
                "message": "Bowtie 10 KB mismatch scoring completed.",
                "error": None,
            }
        except Exception as exc:
            logger.warning("Bowtie candidate scoring skipped after failure", exc_info=True)
            message = str(exc)
            status = "unavailable" if "unavailable" in message.lower() else "failed"
            return {"status": status, "scope": "10kb_window", "summary": None, "message": message, "error": message}

    def design(self, request_data: dict[str, Any]) -> dict[str, Any]:
        """Run primer design.

        Args:
            request_data: Dict matching PrimerDesignRequest schema fields.

        Returns:
            Dict matching PrimerDesignResponse schema.
        """
        # Candidate primers repeat heavily across the Primer3 pool; scope the
        # memoised thermo reports to this request so caching never straddles
        # two different design inputs.
        _reset_thermo_report_cache()

        # Extract and clean sequence
        original_sequence = str(request_data.get("sequence", ""))
        fasta_sequence, fasta_id, fasta_name = first_fasta_record(original_sequence)
        sequence_id = str(request_data.get("sequence_id") or fasta_id or "primer")
        sequence_name = str(request_data.get("sequence_name") or fasta_name or sequence_id)
        coordinate_seqid = request_data.get("coordinate_seqid")
        coordinate_offset = int(request_data.get("coordinate_offset", 0) or 0)
        coordinate_position = request_data.get("coordinate_position")
        coordinate_start = request_data.get("coordinate_start")
        coordinate_end = request_data.get("coordinate_end")
        display_sequence = fasta_sequence
        strict_bases = request_data.get("strict_bases_only", True)

        if strict_bases:
            # Derive the Primer3-safe template from the display (first-record)
            # sequence so the strict->display index map below is exact.
            # clean_sequence_strict keeps its existing cleaning contract; the
            # only change is that it runs on the same record that metrics and
            # the response-level template_sequence describe.
            sequence, _ = clean_sequence_strict(display_sequence)
            strict_index_to_display = [
                index for index, base in enumerate(display_sequence) if base in VALID_BASES
            ]
        else:
            sequence = display_sequence
            strict_index_to_display = None

        if not sequence:
            raise InvalidSequenceError("Sequence is empty after cleaning; please provide a valid DNA sequence.")

        # Build global args from preset + defaults + request overrides
        preset_id = request_data.get("preset_id") or "qpcr"
        try:
            preset = self._presets.get_preset(preset_id)
        except Exception:
            preset = self._presets.get_preset("qpcr")
            preset_id = "qpcr"

        global_args: dict[str, Any] = {}
        global_args.update(DEFAULT_GLOBAL_ARGS)
        preset_global_args = preset.get("global_args", {}) or {}
        try:
            validate_raw_primer3_args(preset_global_args, context="preset global_args")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        global_args.update(preset_global_args)

        # The UI count is the number of final pairs; Primer3 evaluates a broad
        # 100x pool so the service can select the best candidates after validation.
        num_return = int(request_data.get("num_return", 3))
        candidate_count = min(num_return * CANDIDATE_MULTIPLIER, MAX_CANDIDATES)
        prefilter_options = _normalise_specificity_prefilter_options(
            num_return,
            min_primer3_score=request_data.get(
                "specificity_prefilter_min_primer3_score", SPECIFICITY_PREFILTER_MIN_PRIMER3_SCORE
            ),
            min_validation_score=request_data.get(
                "specificity_prefilter_min_validation_score", SPECIFICITY_PREFILTER_MIN_VALIDATION_SCORE
            ),
            candidate_multiplier=request_data.get(
                "specificity_candidate_multiplier", SPECIFICITY_CANDIDATE_MULTIPLIER
            ),
            candidate_cap=request_data.get("specificity_candidate_cap", MAX_SPECIFICITY_CANDIDATES),
        )
        global_args["PRIMER_NUM_RETURN"] = candidate_count
        global_args["PRIMER_MIN_SIZE"] = int(request_data.get("primer_size_min", global_args.get("PRIMER_MIN_SIZE", 18)))
        global_args["PRIMER_OPT_SIZE"] = int(request_data.get("primer_size_opt", global_args.get("PRIMER_OPT_SIZE", 20)))
        global_args["PRIMER_MAX_SIZE"] = int(request_data.get("primer_size_max", global_args.get("PRIMER_MAX_SIZE", 27)))
        global_args["PRIMER_MIN_TM"] = float(request_data.get("primer_tm_min", global_args.get("PRIMER_MIN_TM", 56.0)))
        global_args["PRIMER_OPT_TM"] = float(request_data.get("primer_tm_opt", global_args.get("PRIMER_OPT_TM", 60.0)))
        global_args["PRIMER_MAX_TM"] = float(request_data.get("primer_tm_max", global_args.get("PRIMER_MAX_TM", 64.0)))
        global_args["PRIMER_MIN_GC"] = float(request_data.get("primer_gc_min", global_args.get("PRIMER_MIN_GC", 30.0)))
        global_args["PRIMER_MAX_GC"] = float(request_data.get("primer_gc_max", global_args.get("PRIMER_MAX_GC", 70.0)))

        product_ranges = request_data.get("product_size_ranges") or [[80, 400]]
        global_args["PRIMER_PRODUCT_SIZE_RANGE"] = [list(r) for r in product_ranges]

        # Overlay raw global_args first; structured workflow controls below remain canonical.
        raw_global = request_data.get("global_args") or {}
        if isinstance(raw_global, dict):
            try:
                validate_raw_primer3_args(raw_global, context="global_args")
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
            global_args.update(raw_global)
        # The API and downstream _attach_reference_interval always interpret
        # Primer3 locations as zero-based template coordinates. Custom presets
        # bypass Pydantic's request validator, so enforce this after merging.
        first_base = global_args.get("PRIMER_FIRST_BASE_INDEX", 0)
        if str(first_base) not in {"0", "0.0"}:
            raise ValidationError(
                "PRIMER_FIRST_BASE_INDEX must be 0 in structured design; "
                "use the low-level Primer3 interface for other indexing modes"
            )
        # Keep the structured request count canonical even when raw arguments
        # contain a stale PRIMER_NUM_RETURN value.
        global_args["PRIMER_NUM_RETURN"] = candidate_count
        # Primer3 bindings require integer flags; Python bools stringify to
        # True/False and are rejected by the native argument parser.
        global_args = {
            key: int(value) if isinstance(value, bool) else value
            for key, value in global_args.items()
        }

        task_mode = request_data.get("task_mode") or "pick_pcr_primers"
        primer_type = request_data.get("primer_type") or "pair"
        global_args["PRIMER_TASK"] = task_mode
        # Primer3 bindings accept 0/1 for pick flags, not Python booleans.
        pick_flags = {
            "pair": (1, 1, 0),
            "left": (1, 0, 0),
            "right": (0, 1, 0),
            "probe": (1, 1, 1),
        }.get(primer_type, (1, 1, 0))
        global_args["PRIMER_PICK_LEFT_PRIMER"] = pick_flags[0]
        global_args["PRIMER_PICK_RIGHT_PRIMER"] = pick_flags[1]
        global_args["PRIMER_PICK_INTERNAL_OLIGO"] = pick_flags[2]

        # Build seq_args
        seq_args: dict[str, Any] = {}
        seq_args.update(request_data.get("seq_args") or {})
        seq_args.setdefault("SEQUENCE_ID", sequence_id)
        seq_args["SEQUENCE_TEMPLATE"] = sequence

        # Regions
        included = _region_pairs(request_data.get("included_regions"))
        if len(included) == 1:
            seq_args["SEQUENCE_INCLUDED_REGION"] = included[0]
        elif len(included) > 1:
            # libprimer3 accepts exactly one SEQUENCE_INCLUDED_REGION per
            # record; fail fast instead of letting the engine error surface as
            # an opaque empty design result.
            raise ValidationError(
                "multiple included_regions are not supported by the Primer3 engine"
            )

        targets = _region_pairs(request_data.get("target_regions"))
        if targets:
            # SEQUENCE_TARGET accepts space-separated pairs only when each pair
            # is a nested list; a flat [start, length, ...] list is rejected.
            seq_args["SEQUENCE_TARGET"] = targets

        excluded = _region_pairs(request_data.get("excluded_regions"))
        if excluded:
            # SEQUENCE_EXCLUDED_REGION is an appendable tag: the bindings emit
            # one tag per pair, so the value must be a list of [start, length]
            # pairs. A flat pair is re-emitted as two single-value tags, which
            # libprimer3 rejects.
            seq_args["SEQUENCE_EXCLUDED_REGION"] = excluded

        # Boundary protection: widen the flanking window when no explicit size
        # is given so a requested PCR product range (e.g. 300-1000 bp) is not
        # silently capped by a too-small default window.
        boundary_product_max = None
        for _range in global_args.get("PRIMER_PRODUCT_SIZE_RANGE", []) or []:
            if isinstance(_range, (list, tuple)) and len(_range) >= 2:
                try:
                    hi = int(_range[1])
                    boundary_product_max = hi if boundary_product_max is None else max(boundary_product_max, hi)
                except (TypeError, ValueError):
                    continue
        boundary_summary = _apply_boundary_protection(
            seq_args, request_data.get("boundary_protection"), len(sequence), boundary_product_max
        )

        runner = get_runner()
        engine_info = runner.capabilities()

        # Metrics
        metrics = {
            "sequence_length": len(display_sequence),
            "gc_content": round(_gc_percent(display_sequence), 2),
            "invalid_characters": _count_invalid(display_sequence),
            "n_count": display_sequence.count("N"),
            "engine": engine_info.get("backend", "unknown"),
        }

        # Auto-optimize
        auto_optimize = bool(request_data.get("auto_optimize", False))
        result, pairs, optimization, error = self._design_with_optimization(
            runner, seq_args, global_args, auto_optimize
        )

        candidate_pool_count = len(pairs)
        if not candidate_pool_count:
            candidate_pool_count = int(result.get("PRIMER_PAIR_NUM_RETURNED", 0) or 0)
        screening_candidates: list[dict[str, Any]] = []
        screening_meta: dict[str, Any] = {
            "method": "evidence_tier_score_thermodynamics_and_diversity",
            "min_primer3_score": prefilter_options["min_primer3_score"],
            "min_validation_score": prefilter_options["min_validation_score"],
            "candidate_multiplier": prefilter_options["candidate_multiplier"],
            "candidate_cap": prefilter_options["candidate_cap"],
            "input_count": 0,
            "eligible_count": 0,
            "selected_count": 0,
            "filtered_count": 0,
            "low_score_rejected_count": 0,
            "high_thermo_rejected_count": 0,
            "hard_fail_rejected_count": 0,
            "fallback_count": 0,
            "fallback_shortfall": 0,
            "diverse_count": 0,
            "repeated_primer_count": 0,
            "screening_cap": 0,
        }
        bowtie_meta = {
            "status": "skipped",
            "scope": None,
            "summary": None,
            "message": None,
            "error": None,
        }
        if pairs:
            for pair in pairs:
                _attach_reference_interval(
                    pair,
                    display_sequence,
                    request_data.get("coordinate_seqid"),
                    request_data.get("coordinate_offset", 0),
                    index_map=strict_index_to_display,
                )
                pair["template_id"] = sequence_id
                pair["template_name"] = sequence_name
                pair["terminal_gc_score"] = _terminal_gc_score(pair)

            prefer_terminal_gc = bool(request_data.get("prefer_terminal_gc", False))
            ranked_pairs = _rank_pairs(
                pairs,
                prefer_terminal_gc=prefer_terminal_gc,
                constraints=global_args,
            )
            for pair in ranked_pairs:
                pair["candidate_rank"] = pair.get("rank")

            # Filter weak Primer3/thermodynamic candidates before any expensive
            # specificity engine runs. The remaining pool is capped for the job.
            screening_candidates, screening_meta = _prefilter_specificity_candidates(
                ranked_pairs,
                num_return,
                constraints=global_args,
                prefer_terminal_gc=prefer_terminal_gc,
                already_ranked=True,
                min_primer3_score=prefilter_options["min_primer3_score"],
                min_validation_score=prefilter_options["min_validation_score"],
                candidate_multiplier=prefilter_options["candidate_multiplier"],
                candidate_cap=prefilter_options["candidate_cap"],
            )

            # Legacy synchronous 10 KB Bowtie scoring is also restricted to the
            # quality-screened pool; normal whole-genome checks are queued by API.
            bowtie_meta = self._score_with_bowtie(screening_candidates, request_data)
            if bowtie_meta.get("status") == "completed":
                screening_candidates = _rank_pairs(
                    screening_candidates,
                    prefer_terminal_gc=prefer_terminal_gc,
                    constraints=global_args,
                )
            pairs = screening_candidates[:num_return]
            for rank, pair in enumerate(pairs, start=1):
                pair["rank"] = rank

        screening_response = {
            "screening_candidate_count": len(screening_candidates),
            "screening_filtered_count": screening_meta.get("filtered_count", 0),
            "screening_prefilter": screening_meta,
            "screening_candidates": screening_candidates,
        }

        # The full Primer3 pool is only materialised on request; the default
        # response carries a compact summary instead of ~780 KB of positional
        # arrays that duplicate the structured ``pairs`` list.
        include_raw_result = bool(request_data.get("include_raw_result", False))
        raw_result: dict[str, Any] = result if include_raw_result else _summarise_raw_result(result)

        if error is not None:
            return {
                "status": "no_primers",
                "pair_count": 0,
                "pairs": [],
                "requested_pair_count": num_return,
                "candidate_count": candidate_pool_count,
                "candidate_multiplier": CANDIDATE_MULTIPLIER,
                **screening_response,
                "ranking_method": "evidence_tier_recommendation_v2",
                "sequence_id": sequence_id,
                "sequence_name": sequence_name,
                "genome_seqid": coordinate_seqid,
                "coordinate_offset": coordinate_offset,
                "coordinate_position": coordinate_position,
                "coordinate_start": coordinate_start,
                "coordinate_end": coordinate_end,
                "raw": {"error": error},
                "template_sequence": display_sequence,
                "metrics": metrics,
                "preset_id": preset_id,
                "optimization": optimization,
                "boundary_protection": boundary_summary,
                "bowtie_status": bowtie_meta.get("status"),
                "bowtie_scope": bowtie_meta.get("scope"),
                "bowtie_summary": bowtie_meta.get("summary"),
                "bowtie_message": bowtie_meta.get("message"),
                "bowtie_error": bowtie_meta.get("error"),
                "engine": engine_info,
                "message": "No primers found. Try relaxing parameters or extending the template.",
            }

        if not pairs:
            suggestions = self._no_primer_suggestions(sequence, result)
            return {
                "status": "no_primers",
                "pair_count": 0,
                "pairs": [],
                "requested_pair_count": num_return,
                "candidate_count": candidate_pool_count,
                "candidate_multiplier": CANDIDATE_MULTIPLIER,
                **screening_response,
                "ranking_method": "evidence_tier_recommendation_v2",
                "sequence_id": sequence_id,
                "sequence_name": sequence_name,
                "genome_seqid": coordinate_seqid,
                "coordinate_offset": coordinate_offset,
                "coordinate_position": coordinate_position,
                "coordinate_start": coordinate_start,
                "coordinate_end": coordinate_end,
                "raw": raw_result,
                "template_sequence": display_sequence,
                "metrics": metrics,
                "preset_id": preset_id,
                "optimization": optimization,
                "boundary_protection": boundary_summary,
                "bowtie_status": bowtie_meta.get("status"),
                "bowtie_scope": bowtie_meta.get("scope"),
                "bowtie_summary": bowtie_meta.get("summary"),
                "bowtie_message": bowtie_meta.get("message"),
                "bowtie_error": bowtie_meta.get("error"),
                "engine": engine_info,
                "message": "No primers found with current parameters.",
                "suggestions": suggestions,
            }

        return {
            "status": "ok",
            "pair_count": len(pairs),
            "pairs": pairs,
            "requested_pair_count": num_return,
            "candidate_count": candidate_pool_count,
            "candidate_multiplier": CANDIDATE_MULTIPLIER,
            **screening_response,
            "ranking_method": "evidence_tier_recommendation_v2",
            "sequence_id": sequence_id,
            "sequence_name": sequence_name,
            "genome_seqid": coordinate_seqid,
            "coordinate_offset": coordinate_offset,
            "coordinate_position": coordinate_position,
            "coordinate_start": coordinate_start,
            "coordinate_end": coordinate_end,
            "raw": raw_result,
            "template_sequence": display_sequence,
            "metrics": metrics,
            "preset_id": preset_id,
            "optimization": optimization,
            "boundary_protection": boundary_summary,
            "bowtie_status": bowtie_meta.get("status"),
            "bowtie_scope": bowtie_meta.get("scope"),
            "bowtie_summary": bowtie_meta.get("summary"),
            "bowtie_message": bowtie_meta.get("message"),
            "bowtie_error": bowtie_meta.get("error"),
            "engine": engine_info,
        }

    def _design_with_optimization(
        self,
        runner,
        seq_args: dict[str, Any],
        global_args: dict[str, Any],
        auto_optimize: bool,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any], str | None]:
        base_args = dict(global_args)
        attempts: list[tuple[str, dict[str, Any]]] = [("current", base_args)]
        if auto_optimize:
            attempts.extend(_optimization_attempts(base_args))

        attempt_results = []
        last_result: dict[str, Any] = {}
        last_error: str | None = None

        for label, args in attempts:
            try:
                result = runner.design_primers(seq_args, args)
                pairs = _primer_results_to_pairs(
                    runner,
                    result,
                    template_sequence=seq_args.get("SEQUENCE_TEMPLATE"),
                    # The pipeline ranks the whole pool with the real constraints
                    # immediately below; the default-constraint validation pass
                    # here would be repeated work with overwritten results.
                    validate=False,
                )
                last_result = result
                last_error = None
                attempt_results.append({
                    "label": label,
                    "pair_count": len(pairs),
                    "changes": _diff_args(base_args, args),
                })
                if pairs:
                    return result, pairs, {
                        "used": label != "current",
                        "attempts": attempt_results,
                        "selected_label": label,
                        "changes": _diff_args(base_args, args),
                    }, None
            except Exception as exc:
                last_error = str(exc)
                attempt_results.append({
                    "label": label,
                    "pair_count": 0,
                    "error": last_error,
                    "changes": _diff_args(base_args, args),
                })

        return last_result, [], {
            "used": False,
            "attempts": attempt_results,
            "selected_label": None,
            "changes": [],
        }, last_error

    def _no_primer_suggestions(self, sequence: str, raw: dict[str, Any]) -> list[str]:
        suggestions = []
        if len(sequence) < 80:
            suggestions.append("Template is very short; provide at least 80-120 bp of flanking sequence.")
        raw_text = str(raw)
        if "PRODUCT_SIZE_RANGE" in raw_text or "product size" in raw_text.lower():
            suggestions.append("Product size range may not fit the template; try a smaller range.")
        suggestions.extend([
            "Widen the Tm range (e.g., 56-64°C).",
            "Widen the GC range (e.g., 30-70%).",
            "Check that included/target/excluded regions are within template coordinates.",
            "Enable auto_optimize to progressively relax parameters.",
        ])
        return suggestions


# Singleton
_service: DesignService | None = None


def get_design_service() -> DesignService:
    global _service
    if _service is None:
        _service = DesignService()
    return _service
