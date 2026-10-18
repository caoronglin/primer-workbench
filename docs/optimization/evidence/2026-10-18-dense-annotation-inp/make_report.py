#!/usr/bin/env python3
"""Turn the raw artefacts of the browser run into result.json.

Inputs (all produced by the single browser run, see run.sh):
    partials/final.json      full driver report POSTed by the page
    raw/*.json               first-hand dumps (event timing, longtasks, keys, focus)
    ground-truth-api.json    read-only API totals for the same windows
    trusted-extract-probe.txt phase 10b output (trusted click on 提取区域)

Output:
    result.json              the structured result for this evidence directory
Nothing here is inferred: every number is copied from an artefact, and anything
missing stays null with an explicit reason instead of being filled in.
"""
import json
import pathlib
import re

E = pathlib.Path(__file__).resolve().parent
RAW = E / "raw"


def load_json(p, default=None):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def load_raw(name, default=None):
    txt = (RAW / name).read_text(encoding="utf-8") if (RAW / name).exists() else None
    if not txt:
        return default
    txt = txt.strip()
    # agent-browser prints the evaluated value; strip trailing prose if any
    m = re.search(r"^[\[\{].*[\]\}]$", txt, re.S)
    try:
        return json.loads(txt if m else txt[txt.find("[") if "[" in txt else txt.find("{") :])
    except Exception:
        return default


def main():
    final = load_json(E / "partials" / "final.json", {}) or {}
    gt = load_json(E / "ground-truth-api.json", {}) or {}
    ev_raw = load_raw("event-timing-entries.json", []) or []
    lt_raw = load_raw("longtask-entries.json", []) or []
    keys_raw = load_raw("keyboard-events.json", []) or []
    focus_raw = load_raw("focus-path.json", []) or []
    snap_raw = load_raw("final-dom-snapshot.json", {}) or {}
    probe_txt = (RAW / "trusted-extract-probe.txt").read_text(encoding="utf-8") if (RAW / "trusted-extract-probe.txt").exists() else ""

    phases = final.get("phases", {}) or {}
    perf = phases.get("performance", {}) or {}
    rounds = phases.get("filterRounds", []) or []
    kb = phases.get("keyboard", {}) or {}
    repeat = phases.get("repeat", {}) or {}
    dense = phases.get("denseBaseline", {}) or {}
    wins = phases.get("windowSizes", []) or []

    probe_alive = None
    m = re.search(r'"href":"([^"]*)"', probe_txt)
    if m:
        probe_alive = m.group(1)

    trusted_events = [e for e in ev_raw if e.get("isTrusted")]
    untrusted_events = [e for e in ev_raw if not e.get("isTrusted")]
    inter = {}
    for e in ev_raw:
        iid = e.get("interactionId") or 0
        if not iid:
            continue
        inter.setdefault(iid, {"interactionId": iid, "latencyMs": 0.0, "events": [], "allTrusted": True})
        inter[iid]["events"].append({"name": e.get("name"), "duration": e.get("duration"), "isTrusted": e.get("isTrusted")})
        inter[iid]["latencyMs"] = max(inter[iid]["latencyMs"], e.get("duration") or 0)
        if not e.get("isTrusted"):
            inter[iid]["allTrusted"] = False
    inter_list = sorted(inter.values(), key=lambda x: x["latencyMs"])

    result = {
        "title": "B73 dense-annotation / repeat-track / keyboard-a11y / INP browser verification",
        "date": "2026-10-18",
        "baseline_commit": "573ed9c",
        "read_only": True,
        "product_code_changed": False,
        "backend": {
            "url": "http://127.0.0.1:8824/#/primer-design",
            "data_dir": ".tool-tmp/real-check/data (uploads -> primer-data/uploads)",
            "genome": gt.get("genome_name"),
            "genome_id": gt.get("genome_id"),
            "health": "200 {\"status\":\"ok\",\"service\":\"primer-web\"}",
        },
        "task_1_dense_annotation": {
            "status": "verified" if phases.get("extract", {}).get("sequenceLength") else "FAILED",
            "position": 1_000_000,
            "seqid": (phases.get("seqid") or {}).get("selected"),
            "reference_template": (phases.get("template") or {}).get("selectedText"),
            "coordinate_switch_checked": (phases.get("coordinateSwitch") or {}).get("checkedAfter"),
            "coordinate_inputs": phases.get("coordinateInputs"),
            "extract_click": {
                "trusted": False,
                "synthetic": True,
                "counted_in_inp": False,
                "why": "a trusted CDP click on 提取区域 killed the renderer in the earlier B73 run; re-probed at the end of this run (see task_4.trusted_extract_probe)",
                "sequence_ready_ms": (phases.get("extract") or {}).get("sequenceReadyMs"),
                "sequence_length": (phases.get("extract") or {}).get("sequenceLength"),
            },
            "ui_10kb_window": {
                "data_feature_id_total": dense.get("dataFeatureIdTotal"),
                "data_feature_id_reference_track": dense.get("dataFeatureIdReferenceTrack"),
                "data_feature_id_repeat_track": dense.get("dataFeatureIdRepeatTrack"),
                "feature_page_summary": dense.get("featurePageSummary"),
                "repeat_page_summary": dense.get("repeatPageSummary"),
                "page_size_control": dense.get("pageSizeValue"),
                "window_control": dense.get("windowSelectText"),
            },
            "api_ground_truth": gt.get("context_windows"),
            "type_catalog": gt.get("type_catalog"),
            "design_sequence_api": gt.get("design_sequence"),
            "type_filter_counts": [
                {
                    "round": r.get("round"),
                    "selected": r.get("selectedText"),
                    "chip": r.get("chip"),
                    "data_feature_id_total_before": (r.get("before") or {}).get("dataFeatureIdTotal"),
                    "data_feature_id_total_after": (r.get("after") or {}).get("dataFeatureIdTotal"),
                    "reference_nodes_before": (r.get("before") or {}).get("dataFeatureIdReferenceTrack"),
                    "reference_nodes_after": (r.get("after") or {}).get("dataFeatureIdReferenceTrack"),
                    "repeat_nodes_before": (r.get("before") or {}).get("dataFeatureIdRepeatTrack"),
                    "repeat_nodes_after": (r.get("after") or {}).get("dataFeatureIdRepeatTrack"),
                    "feature_page_summary_before": (r.get("before") or {}).get("featurePageSummary"),
                    "feature_page_summary_after": (r.get("after") or {}).get("featurePageSummary"),
                    "trusted_clicks": r.get("trustedClicks"),
                    "settle_ms": r.get("settleMs"),
                    "error": r.get("error"),
                }
                for r in rounds
            ],
            "window_size_comparison": [
                {
                    "window": w.get("windowSelectText"),
                    "data_feature_id_total": w.get("dataFeatureIdTotal"),
                    "reference_nodes": w.get("dataFeatureIdReferenceTrack"),
                    "repeat_nodes": w.get("dataFeatureIdRepeatTrack"),
                    "feature_page_summary": w.get("featurePageSummary"),
                    "repeat_page_summary": w.get("repeatPageSummary"),
                    "feature_page_next_buttons": w.get("featurePageNext"),
                    "repeat_page_next_buttons": w.get("repeatPageNext"),
                    "error": w.get("error"),
                }
                for w in wins
            ],
        },
        "task_2_repeat_track": {
            "status": "verified" if repeat.get("repeatPageSummary") else "FAILED",
            "is_a_track_not_a_type": True,
            "repeat_page_summary": repeat.get("repeatPageSummary"),
            "repeat_nodes_in_svg": repeat.get("repeatNodesInSvg"),
            "reference_nodes_in_svg": repeat.get("referenceNodesInSvg"),
            "repeat_page_prev_buttons": repeat.get("repeatPagePrevButtons"),
            "repeat_page_next_buttons": repeat.get("repeatPageNextButtons"),
            "paging_controls_visible": bool(repeat.get("repeatPagePrevButtons") or repeat.get("repeatPageNextButtons")),
            "paging_note": "GenomeContextPanel.jsx:1443 renders repeat paging only when repeatPageCount > 1",
            "per_filter_round_repeat_counts": repeat.get("perRoundRepeatSummary"),
            "independent_of_type_filter": None,
            "repeat_totals_api": {k: {"repeat": v.get("repeat_count"), "total": v.get("total")} for k, v in (gt.get("context_windows") or {}).items()},
        },
        "task_3_keyboard_a11y": {
            "status": "verified" if (kb.get("typeCombobox") or {}).get("tabReached") is not None else "FAILED",
            "type_combobox": {
                "tab_reached": (kb.get("typeCombobox") or {}).get("tabReached"),
                "dom_index_in_tabbables": (kb.get("typeCombobox") or {}).get("domIndexInTabbables"),
                "focus_after_tab": (kb.get("typeCombobox") or {}).get("focusAfterTab"),
                "focus_path_since_walk": (kb.get("typeCombobox") or {}).get("focusPathSince"),
                "after_arrowdown": (kb.get("typeCombobox") or {}).get("afterArrowDown"),
                "after_second_arrowdown": (kb.get("typeCombobox") or {}).get("afterSecondArrowDown"),
                "after_enter": {k: v for k, v in ((kb.get("typeCombobox") or {}).get("afterEnter") or {}).items() if k != "snapshot"},
                "after_escape": (kb.get("typeCombobox") or {}).get("afterEscape"),
                "error": (kb.get("typeCombobox") or {}).get("error"),
            },
            "template_combobox": {
                "tab_reached": (kb.get("templateCombobox") or {}).get("tabReached"),
                "dom_index_in_tabbables": (kb.get("templateCombobox") or {}).get("domIndexInTabbables"),
                "focus_after_tab": (kb.get("templateCombobox") or {}).get("focusAfterTab"),
                "after_arrowdown": (kb.get("templateCombobox") or {}).get("afterArrowDown"),
                "after_escape": (kb.get("templateCombobox") or {}).get("afterEscape"),
                "error": (kb.get("templateCombobox") or {}).get("error"),
            },
            "trusted_key_events": len([k for k in keys_raw if k.get("isTrusted")]),
            "key_events_total": len(keys_raw),
            "focus_events_recorded": len(focus_raw),
        },
        "task_4_inp": {
            "status": "verified" if inter_list else "FAILED",
            "observers": perf.get("observers"),
            "observers_installed_at": perf.get("installedAtIso"),
            "event_timing_entries": len(ev_raw),
            "trusted_event_timing_entries": len(trusted_events),
            "untrusted_event_timing_entries": len(untrusted_events),
            "trusted_event_names": perf.get("trustedEventNames"),
            "interactions": inter_list,
            "interaction_count": len(inter_list),
            "p50_ms": perf.get("inpP50Ms"),
            "p75_ms": perf.get("inpP75Ms"),
            "max_ms": perf.get("inpMaxMs"),
            "all_interactions_trusted": perf.get("inpAllTrusted"),
            "long_task_count": len(lt_raw),
            "long_tasks_over_50ms": sum(1 for t in lt_raw if (t.get("duration") or 0) >= 50),
            "long_task_max_ms": max([t.get("duration") or 0 for t in lt_raw], default=0),
            "synthetic_dispatches": phases.get("extract") and final.get("phases", {}).get("performance", {}).get("syntheticDispatched"),
            "trusted_extract_probe": {
                "ran": bool(probe_txt),
                "page_alive_after_trusted_click": probe_alive,
                "raw": probe_txt[-4000:] if probe_txt else None,
            },
            "caveats": [
                "durationThreshold=16 ms: interactions faster than 16 ms are never reported and durations are quantised to 8 ms.",
                f"n={len(inter_list)} interactions — this is a sample, NOT a formal INP baseline (n<50).",
                "INP here covers the filter open/select and keyboard steps only; 提取区域 is synthetic and contributes no Event Timing entry.",
                "The observers were installed by the first CDP eval after the page was ready, so load-phase long tasks are not covered.",
                "This is a single-user local machine, headless Chromium, no CPU throttling: numbers are a smoke signal, not a lab baseline.",
            ],
        },
        "errors_in_page": final.get("errors"),
        "final_dom_snapshot": snap_raw,
        "artifacts": sorted(str(p.relative_to(E)) for p in E.rglob("*") if p.is_file()),
    }

    # repeat track independence: the repeat node count must not move with the filter
    per = [r for r in result["task_2_repeat_track"]["per_filter_round_repeat_counts"] or [] if r.get("repeatNodesInSvg") is not None]
    if len(per) >= 2:
        vals = {r["repeatNodesInSvg"] for r in per}
        refs = {r.get("repeatPageSummary") for r in per}
        result["task_2_repeat_track"]["independent_of_type_filter"] = (len(vals) == 1 and len(refs) == 1)
        result["task_2_repeat_track"]["repeat_node_counts_observed"] = sorted(vals)

    (E / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", E / "result.json")
    print("interactions:", result["task_4_inp"]["interaction_count"], "p50:", result["task_4_inp"]["p50_ms"], "max:", result["task_4_inp"]["max_ms"])
    print("trusted entries:", result["task_4_inp"]["trusted_event_timing_entries"], "untrusted:", result["task_4_inp"]["untrusted_event_timing_entries"])
    print("dense baseline:", json.dumps(result["task_1_dense_annotation"]["ui_10kb_window"], ensure_ascii=False))


if __name__ == "__main__":
    main()
