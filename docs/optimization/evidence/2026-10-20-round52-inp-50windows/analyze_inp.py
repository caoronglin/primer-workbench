#!/usr/bin/env python3
"""Custom 4-second-window latency aggregation, NOT standard INP.

CORRECTION (2026-10-20): earlier versions mislabeled window P98 as INP.
The official definition https://web.dev/articles/inp excludes one highest interaction
per 50 interactions, with no 50-window requirement. Keep this custom statistic
for historical comparison only. Even the upstream-formula field is an estimate:
the 16 ms observer threshold can hide fast interactions from its denominator.
The historical INP ~= window-P98 assertion is withdrawn.

Measurement-only helper (no product code).  It reads the payloads written by
`lab_inp.py` and applies the aggregation specified for this evidence run:

  1. keep only Event Timing entries with ``interactionId > 0``.  Chromium only
     assigns an interactionId to TRUSTED pointer/key input, so synthetic
     clicks (``el.click()`` / ``dispatchEvent``) can never enter here.
  2. one interaction per ``interactionId``; its latency is the **max** duration
     among that interaction's entries (web-vitals' ``_latency``).
  3. interactions are grouped into windows: an idle gap of **more than 4 s**
     between two adjacent interactions starts a new window.
  4. a window's value is the longest interaction inside it.
  5. custom P98 of the window values (nearest-rank), not standard INP.

A cross-check computed with the formula upstream web-vitals actually uses
(`InteractionManager._estimateP98LongestInteraction`: the
``floor(nInteractions / 50)``-th longest interaction of the page, 0-based) is
reported only as an observed-ID estimate; it is not a second INP definition.

Nothing here decides whether a number is "good"; the script only labels what
kind of statistic each number is.  Reading the labels is part of the evidence.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WINDOW_GAP_MS = 4000.0
# Chromium quantises Event Timing durations to 8 ms.
QUANTUM_MS = 8.0
# Custom experiment sample gate only; not a minimum INP eligibility rule.
MIN_INTERACTIONS_FOR_P98 = 50


def nearest_rank(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile: rank = ceil(pct/100 * n), 1-based."""
    if not values:
        return None
    s = sorted(values)
    rank = max(1, min(len(s), math.ceil(pct / 100.0 * len(s))))
    return s[rank - 1]


def describe(values: list[float]) -> dict:
    s = sorted(values)
    if not s:
        return {"n": 0}
    q = [v / QUANTUM_MS for v in s]
    off = sum(1 for x in q if abs(x - round(x)) > 1e-9)
    return {
        "n": len(s),
        "min": s[0],
        "p50": nearest_rank(s, 50),
        "p95": nearest_rank(s, 95),
        "max": s[-1],
        "mean": round(statistics.fmean(s), 1),
        "stdev": round(statistics.pstdev(s), 1) if len(s) > 1 else 0.0,
        # Every duration that is not a multiple of 8 ms contradicts the claim
        # that Chromium quantised the whole sample.
        "non_multiple_of_8ms": off,
    }


def build_windows(interactions: list[dict], gap_ms: float = WINDOW_GAP_MS) -> list[dict]:
    """Group interactions: an idle gap > gap_ms starts a new window.

    `gap` is measured from the END of the previous interaction to the START of
    the next one, i.e. it is the quiet time between two adjacent interactions.
    The start-to-start variant is reported alongside because the two readings
    of "4 s apart" differ for very long interactions.
    """
    windows: list[dict] = []
    cur: list[dict] = []
    prev: dict | None = None
    for it in interactions:
        if prev is not None:
            idle = it["startTime"] - prev["endTime"]
            span = it["startTime"] - prev["startTime"]
            if idle > gap_ms or span > gap_ms:
                windows.append({"interactions": cur})
                cur = []
        cur.append(it)
        prev = it
    if cur:
        windows.append({"interactions": cur})
    for w in windows:
        w["firstStart"] = w["interactions"][0]["startTime"]
        w["lastStart"] = w["interactions"][-1]["startTime"]
        w["value"] = max(i["maxDuration"] for i in w["interactions"])
        w["nInteractions"] = len(w["interactions"])
    return windows


def build_windows_start_to_start(interactions: list[dict],
                                 gap_ms: float = WINDOW_GAP_MS) -> list[dict]:
    windows: list[dict] = []
    cur: list[dict] = []
    prev: dict | None = None
    for it in interactions:
        if prev is not None and it["startTime"] - prev["startTime"] > gap_ms:
            windows.append({"interactions": cur})
            cur = []
        cur.append(it)
        prev = it
    if cur:
        windows.append({"interactions": cur})
    for w in windows:
        w["value"] = max(i["maxDuration"] for i in w["interactions"])
    return windows


def upstream_v5_estimate(interactions: list[dict]) -> dict:
    """The formula in web-vitals `InteractionManager._estimateP98LongestInteraction`.

    Keeps the ten longest interactions, then returns index
    `min(len-1, floor(n / 50))` of that descending-sorted list.
    """
    longest = sorted((i["maxDuration"] for i in interactions), reverse=True)[:10]
    n = len(interactions)
    if not longest:
        return {"nInteractions": 0, "value": None}
    idx = min(len(longest) - 1, n // 50)
    return {
        "nInteractions": n,
        "value": longest[idx],
        "index_used": idx,
        "tenLongest": longest,
    }


def analyse(payload: dict) -> dict:
    events: list[dict] = (payload.get("observer") or {}).get("events") or []
    longtasks: list[dict] = (payload.get("observer") or {}).get("longtasks") or []

    trusted = [e for e in events if (e.get("interactionId") or 0) > 0]
    dropped_no_id = len(events) - len(trusted)

    # 2. one interaction per interactionId
    by_id: dict[int, dict] = {}
    for e in trusted:
        iid = int(e["interactionId"])
        it = by_id.get(iid)
        if it is None:
            by_id[iid] = {
                "id": iid,
                "startTime": e["startTime"],
                "endTime": e["startTime"] + e["duration"],
                "maxDuration": e["duration"],
                "maxDurationEntry": e["name"],
                "target": e.get("target"),
                "entryNames": [e["name"]],
                "nEntries": 1,
            }
            continue
        it["nEntries"] += 1
        it["entryNames"].append(e["name"])
        if e["duration"] > it["maxDuration"]:
            it["maxDuration"] = e["duration"]
            it["maxDurationEntry"] = e["name"]
            it["target"] = e.get("target")
        it["startTime"] = min(it["startTime"], e["startTime"])
        it["endTime"] = max(it["endTime"], e["startTime"] + e["duration"])

    interactions = sorted(by_id.values(), key=lambda x: x["startTime"])

    # 3+4. windows
    windows = build_windows(interactions)
    window_values = [w["value"] for w in windows]
    windows_s2s = build_windows_start_to_start(interactions)

    # 5. P98 over window values
    p98 = nearest_rank(window_values, 98)
    p98_s2s = nearest_rank([w["value"] for w in windows_s2s], 98)

    rounds = payload.get("rounds") or []
    valid = [r for r in rounds if r.get("valid")]
    invalid = [r for r in rounds if not r.get("valid")]

    n_int = len(interactions)
    n_win = len(window_values)
    rank = max(1, min(n_win, math.ceil(0.98 * n_win))) if n_win else 0
    # With few windows the nearest-rank 98th percentile lands on the last
    # element, i.e. the run's single worst interaction.  Saying "P98 = max"
    # without saying this is exactly how a lab number gets over-read.
    p98_is_the_max = bool(window_values) and rank == n_win
    custom_sampling_gate_met = (n_int >= MIN_INTERACTIONS_FOR_P98
                                and n_win >= MIN_INTERACTIONS_FOR_P98)
    # Sample size cannot turn a custom window statistic into standard INP.
    constitutes_inp = False

    return {
        "scenario": payload.get("scenario"),
        "throttle": payload.get("throttle"),
        "interaction_phase_wall_s": payload.get("interaction_phase_wall_s"),
        "entries": {
            "raw_event_entries": len(events),
            "trusted_entries_interactionId_gt_0": len(trusted),
            "dropped_entries_without_interaction_id": dropped_no_id,
            "longtasks": len(longtasks),
            "longtask_max_ms": max([t["duration"] for t in longtasks], default=None),
        },
        "interactions": {
            "count": n_int,
            "duration_ms": describe([i["maxDuration"] for i in interactions]),
            "first_start_ms": interactions[0]["startTime"] if interactions else None,
            "last_start_ms": interactions[-1]["startTime"] if interactions else None,
            "active_span_s": round(
                (interactions[-1]["startTime"] - interactions[0]["startTime"]) / 1000.0, 1
            ) if interactions else None,
            "mean_gap_ms": round(
                statistics.fmean([
                    b["startTime"] - a["startTime"]
                    for a, b in zip(interactions, interactions[1:])
                ]), 1
            ) if n_int > 1 else None,
        },
        "windows_idle_gap_rule": {
            "rule": "new window when idle time (prev end -> next start) > 4000 ms",
            "count": len(windows),
            "values_ms": window_values,
            "interactions_per_window": [w["nInteractions"] for w in windows],
            "p98_nearest_rank_ms": p98,
            "p50_nearest_rank_ms": nearest_rank(window_values, 50),
            "p95_nearest_rank_ms": nearest_rank(window_values, 95),
            "max_ms": max(window_values) if window_values else None,
            "details": [
                {
                    "i": k,
                    "firstStart": w["firstStart"],
                    "lastStart": w["lastStart"],
                    "nInteractions": w["nInteractions"],
                    "value_ms": w["value"],
                }
                for k, w in enumerate(windows)
            ],
        },
        "windows_start_to_start_rule": {
            "note": "cross-check only; treats 4 s as start-to-start distance",
            "count": len(windows_s2s),
            "p98_nearest_rank_ms": p98_s2s,
            "max_ms": max((w["value"] for w in windows_s2s), default=None),
        },
        "single_burst_reference": {
            "note": "what the number would be with no idle gap at all (one window)",
            "p98_nearest_rank_ms": max((i["maxDuration"] for i in interactions), default=None),
            "max_ms": max((i["maxDuration"] for i in interactions), default=None),
        },
        "upstream_web_vitals_v5_formula": upstream_v5_estimate(interactions),
        "rounds": {
            "total": len(rounds),
            "valid": len(valid),
            "invalid": len(invalid),
            # Two trusted clicks per round (open the control, then commit the
            # choice / close the popover); a zoom round is a single click.
            "expected_trusted_clicks": sum(
                1 if r.get("kind") == "context-zoom" else 2 for r in rounds),
            "by_kind": {
                k: sum(1 for r in rounds if r.get("kind") == k)
                for k in sorted({r.get("kind") for r in rounds if r.get("kind")})
            },
            "invalid_reasons": [
                {"i": r.get("i"), "kind": r.get("kind"), "why": r.get("why")}
                for r in invalid
            ],
            "kinds": sorted({r.get("kind") for r in rounds if r.get("kind")}),
        },
        "verdict": {
            "p98_of_windows_ms": p98,
            "n_windows": n_win,
            "n_interactions": n_int,
            "p98_rank": rank,
            "p98_collapsed_onto_the_max": p98_is_the_max,
            "statistic_label": (
                f"nearest-rank P98 of {n_win} window value(s) from {n_int} trusted "
                f"interactions"
                + (" — rank lands on the last element, so this number IS the run's "
                   "worst interaction, not a tail percentile" if p98_is_the_max else "")
            ),
            "constitutes_inp": constitutes_inp,
            "custom_sampling_gate_met": custom_sampling_gate_met,
            "why": (
                "P98 of idle-separated window maxima is a custom statistic, not "
                "standard INP. Meeting the custom 50-interaction/50-window gate "
                "does not change that. Standard INP has no 50-window requirement."
            ),
            "how_to_read": (
                "Lab-only custom statistic. The upstream-formula estimate uses "
                "observed IDs, not a verified total page interaction count; "
                "durationThreshold=16 hides fast interactions. No field INP claim."
            ),
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--entries", action="append", required=True,
                    help="lab_inp.py payload (repeatable, one per scenario)")
    ap.add_argument("--env", default=os.path.join(HERE, "raw", "env.json"))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    scenarios = []
    skipped = []
    for path in args.entries:
        if not os.path.exists(path):
            skipped.append({"path": path, "why": "file missing"})
            continue
        with open(path, encoding="utf-8") as fh:
            payload = json.load(fh)
        scenarios.append(analyse(payload))
    if not scenarios:
        raise SystemExit("no readable payload given; nothing to aggregate")

    env = {}
    if os.path.exists(args.env):
        try:
            with open(args.env, encoding="utf-8") as fh:
                env = json.load(fh)
        except (ValueError, OSError) as exc:
            skipped.append({"path": args.env, "why": f"unreadable env file: {exc}"})
    if skipped:
        env = dict(env)
        env["skipped_payloads"] = skipped

    out = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "generator": "analyze_inp.py",
        "algorithm": {
            "step_1": "keep Event Timing entries with interactionId > 0 (trusted input only)",
            "step_2": "one interaction per interactionId, latency = max entry duration",
            "step_3": f"windows: new window when idle time between adjacent interactions > {WINDOW_GAP_MS:.0f} ms",
            "step_4": "window value = longest interaction in the window",
            "step_5": "CUSTOM window P98, NOT INP; nearest-rank ceil(0.98*n)",
            "cross_check": "web-vitals v5 InteractionManager: min(len(ten longest)-1, floor(n/50)) index",
        },
        "environment": env,
        "scenarios": scenarios,
    }

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    for s in scenarios:
        v = s["verdict"]
        print(json.dumps({
            "scenario": s["scenario"],
            "raw_entries": s["entries"]["raw_event_entries"],
            "trusted_entries": s["entries"]["trusted_entries_interactionId_gt_0"],
            "interactions": v["n_interactions"],
            "windows": v["n_windows"],
            "p98_rank": v["p98_rank"],
            "p98_windows_ms": v["p98_of_windows_ms"],
            "p98_is_the_max": v["p98_collapsed_onto_the_max"],
            "upstream_v5_ms": s["upstream_web_vitals_v5_formula"].get("value"),
            "longtasks": s["entries"]["longtasks"],
            "rounds": s["rounds"]["total"],
            "valid_rounds": s["rounds"]["valid"],
            "constitutes_inp": v["constitutes_inp"],
        }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
