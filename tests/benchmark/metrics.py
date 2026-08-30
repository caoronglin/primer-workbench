from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any


def classification_metrics(expected: Iterable[str], observed: Iterable[bool]) -> dict[str, Any]:
    labels = [value == "will_amplify" for value in expected]
    predictions = [bool(value) for value in observed]
    if len(labels) != len(predictions):
        raise ValueError(f"expected/prediction length mismatch: {len(labels)} != {len(predictions)}")
    tp = sum(label and prediction for label, prediction in zip(labels, predictions, strict=True))
    tn = sum(not label and not prediction for label, prediction in zip(labels, predictions, strict=True))
    fp = sum(not label and prediction for label, prediction in zip(labels, predictions, strict=True))
    fn = sum(label and not prediction for label, prediction in zip(labels, predictions, strict=True))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    total = len(labels)
    return {
        "case_count": total,
        "positive_cases": sum(labels),
        "negative_cases": total - sum(labels),
        "true_positive": tp,
        "false_positive": fp,
        "true_negative": tn,
        "false_negative": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "accuracy": (tp + tn) / total if total else 0.0,
        "mae": (fp + fn) / total if total else 0.0,
    }


def category_metrics(cases: Iterable[Mapping[str, Any]], observed: Iterable[bool]) -> dict[str, dict[str, float]]:
    grouped: dict[str, list[tuple[bool, bool]]] = {}
    for case, prediction in zip(cases, observed, strict=True):
        category = str(case.get("category") or "uncategorized")
        grouped.setdefault(category, []).append((case.get("expected") == "will_amplify", bool(prediction)))

    result: dict[str, dict[str, float]] = {}
    for category, values in grouped.items():
        negatives = sum(not expected for expected, _ in values)
        positives = sum(expected for expected, _ in values)
        false_positives = sum(not expected and prediction for expected, prediction in values)
        false_negatives = sum(expected and not prediction for expected, prediction in values)
        result[category] = {
            "false_positive_rate": false_positives / negatives if negatives else 0.0,
            "false_negative_rate": false_negatives / positives if positives else 0.0,
        }
    return result


def fake_legacy_amplifies(case: Mapping[str, Any], *, max_mismatches: int = 2) -> bool:
    """Emulate the pre-P0 search/pairing layer over explicit synthetic hits.

    The legacy model counts mismatches but has no 3-prime terminal rule and no
    2000 bp product cap. Keeping observations in cases.yaml makes this a
    reproducible baseline rather than a category-name lookup.
    """
    observation = case.get("legacy_observation") or {}
    left_sites = observation.get("left_sites") or []
    right_sites = observation.get("right_sites") or []
    for left in left_sites:
        if int(left.get("mismatches", 0) or 0) > max_mismatches or int(left.get("gaps", 0) or 0):
            continue
        for right in right_sites:
            if int(right.get("mismatches", 0) or 0) > max_mismatches or int(right.get("gaps", 0) or 0):
                continue
            if str(left.get("seqid")) != str(right.get("seqid")):
                continue
            if int(right.get("start", 0) or 0) <= int(left.get("end", 0) or 0):
                continue
            return True
    return False
