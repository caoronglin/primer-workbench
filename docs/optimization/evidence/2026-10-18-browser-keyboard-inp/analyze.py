#!/usr/bin/env python3
"""Assemble result.json for the 2026-10-18 browser keyboard/INP evidence run.

Reads the raw agent-browser eval dumps written by flow.sh under ./logs/ and turns
them into one machine-readable record: keyboard-track states, per-round TRUSTED
interaction durations (P50/P95/max), wall-clock per trusted click, and the
repeat/TE track findings. No claim is produced for a step that did not run.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOGS = HERE / os.environ.get("ANALYZE_LOGS", "logs")
OUT = HERE / os.environ.get("ANALYZE_OUT", "result.json")
TZ = timezone(timedelta(hours=8))


def load(name: str, default=None):
    """Read one eval dump. agent-browser may print warnings around the JSON."""
    p = LOGS / name
    if not p.exists():
        return default
    raw = p.read_text(encoding="utf-8", errors="replace").strip()
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # Fall back to the outermost {...} span.
    i, j = raw.find("{"), raw.rfind("}")
    if i != -1 and j > i:
        try:
            return json.loads(raw[i : j + 1])
        except json.JSONDecodeError:
            pass
    return default


def load_wall() -> dict:
    out = {}
    p = LOGS / "wall.jsonl"
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        out[rec["tag"]] = rec
    return out


def pct(values: list[float], q: float):
    """Linear-interpolation percentile (numpy default)."""
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return round(s[0], 1)
    pos = (len(s) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (pos - lo), 1)


def summarize(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "min": round(min(values), 1),
        "p50": pct(values, 0.50),
        "p95": pct(values, 0.95),
        "max": round(max(values), 1),
        "all": [round(v, 1) for v in sorted(values)],
    }


def main() -> None:
    wall = load_wall()
    final = load("final.json", {}) or {}
    events = final.get("events") or []
    marks = final.get("marks") or []

    # ---------------------------------------------------------- keyboard track
    tab_result = load("tabresult.json", {}) or {}
    tab_prep = load("tab-prep.json", {}) or {}
    tab_steps = []
    for p in sorted(LOGS.glob("tab-*.json")):
        step = load(p.name)
        if isinstance(step, dict) and "tab" in step:
            tab_steps.append(step)
    tab_steps.sort(key=lambda s: s["tab"])
    reached_step = next((s for s in tab_steps if s.get("reached")), None)

    kbd_open = load("kbd-open.json", {}) or {}
    kbd_enter = load("kbd-enter.json", {}) or {}
    kbd_reopen = load("kbd-reopen.json", {}) or {}
    kbd_escape = load("kbd-escape.json", {}) or {}

    keyboard = {
        "tab_presses_to_reach_trigger": tab_result.get("tabCount"),
        "tab_limit_configured": tab_result.get("tabLimit"),
        "reached_trigger_by_trusted_tab": tab_result.get("reached"),
        "tab_stop_after_reaching": reached_step,
        "tab_walk_length": len(tab_steps),
        "tab_walk_full": tab_steps,
        "theoretical_dom_tab_index": tab_prep.get("typeComboboxDomTabIndex"),
        "focusable_elements_in_dom": tab_prep.get("focusableCount"),
        "focus_before_walk": tab_prep.get("activeAfterBlur"),
        "trigger_state_before_arrowdown": {
            "ariaExpanded": (reached_step or {}).get("ariaExpanded"),
            "optionCount": (reached_step or {}).get("optionCount"),
        },
        "after_trusted_arrowdown": {
            "ariaExpanded": kbd_open.get("ariaExpanded"),
            "listboxPresent": kbd_open.get("listboxPresent"),
            "optionCount": kbd_open.get("optionCount"),
            "options": kbd_open.get("options"),
            "triggerAriaActiveDescendant": kbd_open.get("triggerAriaActiveDescendant"),
            "activeElement": kbd_open.get("activeElement"),
            "activeOption": kbd_open.get("activeOption"),
            "wall_ms": (wall.get("press-arrowdown-open") or {}).get("wall_ms"),
        },
        "after_trusted_enter": {
            **kbd_enter,
            "wall_ms": (wall.get("press-enter") or {}).get("wall_ms"),
        },
        "after_reopen_arrowdown": {**kbd_reopen, "wall_ms": (wall.get("press-arrowdown-2") or {}).get("wall_ms")},
        "after_trusted_escape": {
            **kbd_escape,
            "wall_ms": (wall.get("press-escape") or {}).get("wall_ms"),
        },
        "verdict": None,
    }
    checks = {
        "trusted_tab_reaches_trigger": bool(tab_result.get("reached")),
        "arrowdown_opens_listbox": kbd_open.get("ariaExpanded") == "true" and bool(kbd_open.get("listboxPresent")),
        "arrowdown_exposes_options": (kbd_open.get("optionCount") or 0) > 0,
        # The active option on open is the CURRENT value. With the default
        # "全部" that is an empty-string value, which is a legitimately
        # committed selection -- so the check is "a selection was committed and
        # the menu closed", not "the value became non-empty".
        "enter_commits_a_selection": kbd_enter.get("selectedValue") is not None
        and kbd_enter.get("triggerText") is not None,
        "enter_closes_listbox": kbd_enter.get("ariaExpanded") == "false" and not kbd_enter.get("listboxOpen"),
        "enter_returns_focus_to_trigger": bool(kbd_enter.get("focusReturnedToTrigger")),
        "escape_closes_listbox": kbd_escape.get("ariaExpanded") == "false" and not kbd_escape.get("listboxOpen"),
        "escape_returns_focus_to_trigger": bool(kbd_escape.get("focusReturnedToTrigger")),
    }
    keyboard["checks"] = checks
    keyboard["verdict"] = "pass" if all(checks.values()) else "fail"
    keyboard["failed_checks"] = [k for k, v in checks.items() if not v]

    # ------------------------------------------------ optional extra probes
    open2, open3 = load("kbd-open-2.json", {}) or {}, load("kbd-open-3.json", {}) or {}
    enter2 = load("kbd-enter-2.json", {}) or {}
    help_state = load("help-state.json", {}) or {}
    esc2, esc3 = load("kbd-escape-2.json", {}) or {}, load("kbd-escape-3.json", {}) or {}
    typed, typed_enter = load("kbd-typed.json", {}) or {}, load("kbd-typed-enter.json", {}) or {}
    if enter2 or help_state or esc2 or typed:
        keyboard["extra_probes"] = {
            "non_default_type_via_keyboard": {
                "after_first_arrowdown": {
                    "optionCount": open2.get("optionCount"),
                    "focusIsSearchInput": open2.get("focusIsSearchInput"),
                    "searchAriaActiveDescendant": open2.get("searchAriaActiveDescendant"),
                    "activeOption": open2.get("activeOption"),
                },
                "after_second_arrowdown": open3,
                "after_enter": {
                    **enter2,
                    "wall_ms": (wall.get("press-enter-2") or {}).get("wall_ms"),
                },
                "committed_a_non_default_type": bool(enter2.get("selectedValue")),
                "applied_the_filter": bool(enter2.get("filterChip")),
            },
            "searchable_type_to_filter_then_enter": {
                "before_enter": typed,
                "after_enter": {
                    **typed_enter,
                    "wall_ms": (wall.get("press-enter-3") or {}).get("wall_ms"),
                },
                "committed": bool(typed_enter.get("selectedValue")),
            },
            "escape_focus_contention": {
                "open_dialogs_before": help_state.get("openDialogs"),
                "context_help_triggers": help_state.get("contextHelpTriggers"),
                "escape_with_popovers_open": {
                    **esc2, "wall_ms": (wall.get("press-escape-2") or {}).get("wall_ms")
                },
                "escape_after_closing_help": {
                    **esc3, "wall_ms": (wall.get("press-escape-3") or {}).get("wall_ms")
                },
            },
        }

    # ------------------------------------------------------- trusted INP proxy
    round_starts = [m["t"] for m in marks if m.get("k") == "round_start"]
    trusted = [e for e in events if (e.get("interactionId") or 0) > 0]
    phase_of = None
    if round_starts:
        def phase_of(t):
            idx = 0
            for i, s in enumerate(round_starts):
                if t >= s:
                    idx = i
                else:
                    break
            return idx

    rounds = []
    for i in range(1, len(round_starts) + 1):
        key = (load(f"round{i}-end.json", {}) or {}).get("key")
        start = load(f"round{i}-start.json", {}) or {}
        end = load(f"round{i}-end.json", {}) or {}
        tag = load(f"round{i}-tag.json", {}) or {}
        lo = round_starts[i - 1]
        hi = round_starts[i] if i < len(round_starts) else float("inf")
        mine = [e for e in trusted if lo <= e["startTime"] < hi]
        rounds.append({
            "round": i,
            "key": key,
            "rule_matched_a_known_key": tag.get("ruleFound"),
            "option_found": tag.get("found"),
            "option_label": tag.get("label"),
            "option_count_when_open": tag.get("optionCount"),
            "option_fully_inside_listbox_clip": tag.get("fully_inside_listbox_clip"),
            "listbox_rect": tag.get("listbox_rect"),
            "target_rect": tag.get("target_rect"),
            "menu_closed_before_open": (load(f"round{i}-closed-probe.json", {}) or {}).get("ariaExpanded") == "false",
            "selected_value": end.get("value"),
            "filter_chip": end.get("chip"),
            "feature_nodes_after": end.get("features"),
            "repeat_nodes_after": end.get("repeatFeatureNodes"),
            "listbox_closed_after_select": end.get("listboxOpen") is False,
            "focus_is_trigger_after_select": end.get("focusIsTrigger"),
            # Case-insensitive: the option VALUES are "CDS"/"mRNA" while the
            # round keys were written lower-case, and "全部" is the empty value.
            "committed": bool(tag.get("found")) and (
                str(end.get("value") or "").lower() == str(key).lower()
                if key != "all" else (end.get("value") in ("", None))
            ),
            "trusted_click_open_wall_ms": (wall.get(f"round{i}-click-open") or {}).get("wall_ms"),
            "trusted_click_select_wall_ms": (wall.get(f"round{i}-click-select") or {}).get("wall_ms"),
            "trusted_event_entries": mine,
            "max_event_duration_ms": round(max((e["duration"] for e in mine), default=0), 1) if mine else None,
        })

    per_round_max = [r["max_event_duration_ms"] for r in rounds if r["max_event_duration_ms"] is not None]
    all_durations = [e["duration"] for e in trusted]
    wall_open = [r["trusted_click_open_wall_ms"] for r in rounds if r["trusted_click_open_wall_ms"] is not None]
    wall_select = [r["trusted_click_select_wall_ms"] for r in rounds if r["trusted_click_select_wall_ms"] is not None]

    kbd_durations = [
        e["duration"] for e in trusted
        if round_starts and e["startTime"] < round_starts[0]
    ]

    inp = {
        "method": "Event Timing API via PerformanceObserver({type:'event', durationThreshold:16, buffered:true}); only TRUSTED (real CDP input) events are reported by Chromium.",
        "observer_supported": final.get("eventsSupported"),
        "longtask_observer_supported": final.get("longtaskSupported"),
        "trusted_interaction_entries_total": len(trusted),
        "rounds_requested": len(round_starts),
        "rounds_with_at_least_one_entry": len(per_round_max),        "per_round_max_ms": per_round_max,
        "per_round_max_summary": summarize(per_round_max),
        "all_trusted_entry_durations_summary": summarize(all_durations),
        "keyboard_phase_trusted_durations_summary": summarize(kbd_durations),
        "trusted_click_wall_clock_open_ms": summarize(wall_open),
        "trusted_click_wall_clock_select_ms": summarize(wall_select),
        "rounds_committed": sum(1 for r in rounds if r["committed"]),
        "longtask_summary": summarize([t["duration"] for t in final.get("longtasks") or []]),
        "longtask_count": len(final.get("longtasks") or []),
        "caveats": [
            "durationThreshold=16 ms: interactions faster than 16 ms are never reported, so this is an upper-tail proxy only and systematically misses fast interactions.",
            "Chromium quantizes Event Timing durations to 8 ms.",
            "Event Timing duration covers event timestamp -> next paint after processing, which is the INP definition for that interaction, but it is NOT the full lab-grade INP (no 50-interaction / 98th-percentile-per-page, no 4s-grouping, no mobile/CPU-throttling Lab tooling).",
            "Per-round 'max' over a single round is one interaction sample; n=5 rounds is below the web-vitals n>=50 requirement and must not be read as a page-level INP.",
            "trusted click wall-clock includes the agent-browser CDP round trip from Node, so it is an upper bound on the in-page interaction, not the interaction itself.",
        ],
        "rounds": rounds,
    }

    # ------------------------------------------------------------ repeat track
    rc = load("repeat-check.json", {}) or {}
    widened = load("after-widen.json", {}) or {}
    widen_step = load("widen-tag.json", {}) or load("window-widen.json", {}) or {}
    page2 = load("repeat-page2.json", {}) or {}
    repeat = {
        "type_option_count": rc.get("typeOptionCount"),
        "type_options": rc.get("typeOptions"),
        "repeat_listed_as_a_type_option": rc.get("repeatListedAsType"),
        "type_options_matching_repeat": rc.get("repeatTypeRows"),
        "repeat_page_summary_50kb_window": widened.get("repeatPageSummary"),
        "repeat_page_next_disabled_50kb_window": widened.get("repeatPageNextDisabled"),
        "repeat_feature_nodes_in_dom": widened.get("repeatNodesInDom"),
        "feature_nodes_in_dom": widened.get("allFeatureNodes"),
        "feature_page_summary": widened.get("featurePageSummary"),
        "context_window_widened_to_50kb": "widen-click-50" in wall,
        "context_window_before": widen_step.get("before"),
        "context_window_options": widen_step.get("options"),
        "pagination_probe": page2,
    }
    if page2.get("pagination") == "not_reachable_in_this_window":
        repeat["pagination"] = "not_reachable: repeat page count <= 1 in the widest (50 kb) window measured"
    else:
        repeat["pagination"] = {
            "attempted": True,
            "page2_summary": page2.get("repeatPageSummary"),
            "repeat_nodes_page2": page2.get("repeatNodesInDom"),
        }

    # ------------------------------------------------------------------ result
    setup = load("setup.json", {}) or {}
    extract = load("extract-wait.json", {}) or {}
    result = {
        "audit": "注释类型 combobox keyboard accessibility + multi-round TRUSTED interaction INP proxy (real B73, headless Chromium)",
        "round": 45,
        "date": "2026-10-18",
        "generated_at": datetime.now(TZ).isoformat(timespec="seconds"),
        "environment": load("env.json", {}),
        "dataset": {
            "data_dir": str((LOGS.parent.parent.parent.parent / ".tool-tmp/real-check/data").resolve())
            if (LOGS.parent.parent.parent.parent / ".tool-tmp/real-check/data").exists() else None,
            "genome": "real B73 v5 (primer-data/uploads)",
        },
        "page": {
            "url": final.get("url"),
            "template_matched": setup.get("templateMatched"),
            "template_option_count": setup.get("templateOptionCount"),
            "coordinate_position": setup.get("position"),
            "chr1_selected": setup.get("chr1Selected"),
            "extract_button_disabled": setup.get("extractDisabled"),
            "region_extracted": extract.get("ok"),
            "waited_ms": extract.get("waitedMs"),
            "design_sequence_length": extract.get("seqLen"),
            "feature_nodes_after_extract": extract.get("featuresNow"),
            "native_select_present": extract.get("nativeSelectPresent"),
            "type_combobox_present": extract.get("typeComboboxPresent"),
        },
        "keyboard": keyboard,
        "inp_proxy": inp,
        "repeat_track": repeat,
        "browser_errors": (LOGS / "page-errors.out").read_text(encoding="utf-8", errors="replace")[:4000]
        if (LOGS / "page-errors.out").exists() else None,
        "browser_console": (LOGS / "page-console.out").read_text(encoding="utf-8", errors="replace")[:4000]
        if (LOGS / "page-console.out").exists() else None,
        "wall_clock": wall,
        "failed_steps": [],
    }
    if not extract.get("ok"):
        result["failed_steps"].append("STEP 2b: region extraction did not produce #design-sequence>500 with [data-feature-id]")
    if keyboard["verdict"] != "pass":
        result["failed_steps"].append("STEP 3 keyboard track: " + ", ".join(keyboard["failed_checks"]))
    missing = [r["round"] for r in rounds if not r["option_found"] or r["max_event_duration_ms"] is None]
    if missing:
        result["failed_steps"].append(
            "STEP 4: rounds without an Event Timing entry at durationThreshold=16 or without a matched option: " + str(missing)
        )
    uncommitted = [r["round"] for r in rounds if not r["committed"]]
    if uncommitted:
        result["failed_steps"].append(
            "STEP 4: rounds whose trusted option click did not commit the requested type: " + str(uncommitted)
        )
    result["headline"] = {
        "keyboard_verdict": keyboard["verdict"],
        "tab_presses_to_trigger": tab_result.get("tabCount"),
        "tab_limit_configured": tab_result.get("tabLimit"),
        "theoretical_dom_tab_index": tab_prep.get("typeComboboxDomTabIndex"),
        "trusted_interaction_entries": len(trusted),
        "inp_proxy_per_round_max_p50_ms": inp["per_round_max_summary"].get("p50"),
        "inp_proxy_per_round_max_p95_ms": inp["per_round_max_summary"].get("p95"),
        "inp_proxy_per_round_max_max_ms": inp["per_round_max_summary"].get("max"),
        "repeat_is_a_type_option": rc.get("repeatListedAsType"),
        "repeat_pagination": repeat.get("pagination"),
    }
    (OUT).write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(result["headline"], ensure_ascii=False, indent=2))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
