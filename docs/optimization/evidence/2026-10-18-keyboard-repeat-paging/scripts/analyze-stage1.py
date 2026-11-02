#!/usr/bin/env python3
"""Analyse the stage-1 Escape probes.

Input : raw/stage1-keyprobes.json  (the page's W.keyProbes, dumped verbatim)
Output: raw/stage1-summary.json    (per-sequence counts + every non-trigger landing)

A probe is one TRUSTED keydown. `before` is sampled in the capture phase, i.e.
before the app's own handler ran; `after.settle2` is sampled 150 ms later. Both
carry a full description of document.activeElement plus the comboboxes' own
aria-expanded / disabled state and whether a [role=listbox] is still open.
"""
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE.parent / "raw"
SRC = RAW / (sys.argv[1] if len(sys.argv) > 1 else "stage1-keyprobes.json")
OUT = RAW / "stage1-summary.json"

probes = json.loads(SRC.read_text(encoding="utf-8"))
if isinstance(probes, str):  # a raw dump can come back JSON-quoted
    probes = json.loads(probes)


def active_of(sample):
    return (sample or {}).get("active") or {}


def classify(sample):
    a = active_of(sample)
    cbs = {c.get("ariaLabel"): c for c in ((sample or {}).get("comboboxes") or [])}
    trig = cbs.get("注释类型")
    return {
        "tag": a.get("tag"),
        "id": a.get("id"),
        "role": a.get("role"),
        "ariaLabel": a.get("ariaLabel"),
        "type": a.get("type"),
        "testid": a.get("testid"),
        "classFragment": a.get("classFragment"),
        "text": a.get("text"),
        "selectionStart": a.get("selectionStart"),
        "onTrigger": a.get("role") == "combobox" and a.get("ariaLabel") == "注释类型",
        "onSearchInput": a.get("tag") == "INPUT" and a.get("type") == "search",
        "isBody": (sample or {}).get("activeIsBody") is True,
        "listboxOpen": (sample or {}).get("listboxPresent") is True,
        "triggerExpanded": (trig or {}).get("expanded"),
        "triggerDisabled": (trig or {}).get("disabled"),
        "triggerValue": (trig or {}).get("value"),
        "comboboxesExpanded": {k: v.get("expanded") for k, v in cbs.items()},
        "scrollY": (sample or {}).get("scrollY"),
    }


escape = [p for p in probes if p.get("key") == "Escape"]
report = {
    "source": SRC.name,
    "total_probes": len(probes),
    "escape_probes": len(escape),
    "escape_probes_trusted_only": all(p.get("iso") for p in escape),
    "by_sequence": {},
    "non_trigger_landings": [],
    "trigger_before_escape": {},
    "notes": [],
}

groups = {}
for p in escape:
    t = p.get("trial") or {}
    groups.setdefault(t.get("seq") or "unlabelled", []).append(p)

for seq, rows in sorted(groups.items()):
    before_states = {}
    for p in rows:
        s = classify(p.get("before"))
        key = json.dumps(
            {
                "onTrigger": s["onTrigger"],
                "onSearchInput": s["onSearchInput"],
                "isBody": s["isBody"],
                "listboxOpen": s["listboxOpen"],
                "triggerExpanded": s["triggerExpanded"],
                "triggerDisabled": s["triggerDisabled"],
            },
            ensure_ascii=False,
        )
        before_states[key] = before_states.get(key, 0) + 1

    after = [classify(p.get("after", {}).get("settle2")) for p in rows]
    micro = [classify(p.get("after", {}).get("microtask")) for p in rows]
    s0 = [classify(p.get("after", {}).get("settle0")) for p in rows]
    entry = {
        "probes": len(rows),
        "onTrigger": sum(1 for a in after if a["onTrigger"]),
        "onSearchInput": sum(1 for a in after if a["onSearchInput"]),
        "onBody": sum(1 for a in after if a["isBody"]),
        "other": sum(
            1 for a in after if not (a["onTrigger"] or a["onSearchInput"] or a["isBody"])
        ),
        "listboxStillOpen": sum(1 for a in after if a["listboxOpen"]),
        "triggerExpandedAfter": sum(1 for a in after if a["triggerExpanded"] == "true"),
        "microtask": {
            "onTrigger": sum(1 for a in micro if a["onTrigger"]),
            "onBody": sum(1 for a in micro if a["isBody"]),
            "other": sum(1 for a in micro if not (a["onTrigger"] or a["isBody"])),
        },
        "settle0": {
            "onTrigger": sum(1 for a in s0 if a["onTrigger"]),
            "onBody": sum(1 for a in s0 if a["isBody"]),
        },
        "stateBeforeEscape": before_states,
        "rate_onTrigger": round(
            sum(1 for a in after if a["onTrigger"]) / len(after), 4
        ) if after else None,
    }
    report["by_sequence"][seq] = entry
    for p, a in zip(rows, after):
        if not a["onTrigger"]:
            report["non_trigger_landings"].append(
                {
                    "trial": p.get("trial"),
                    "probeId": p.get("probeId"),
                    "keyTarget": p.get("target"),
                    "defaultPreventedAtCapture": p.get("defaultPreventedAtCapture"),
                    "before": classify(p.get("before")),
                    "afterMicrotask": classify((p.get("after") or {}).get("microtask")),
                    "afterSettle2": a,
                }
            )

# the C sequence answers "does re-opening immediately change anything": both of
# its escapes are in the same trial label, so split them by probe order
cs = groups.get("C") or []
if cs:
    report["notes"].append(
        f"sequence C posted {len(cs)} probes for 8 trials (two Escapes each)"
    )

OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "stateBeforeEscape"}
                  for k, v in report["by_sequence"].items()}, ensure_ascii=False, indent=2))
print("non-trigger landings:", len(report["non_trigger_landings"]))
print("written:", OUT)
