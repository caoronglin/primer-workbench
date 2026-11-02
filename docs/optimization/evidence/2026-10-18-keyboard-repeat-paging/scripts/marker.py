#!/usr/bin/env python3
"""Marker relay between the page under test and the shell that drives it.

The page cannot produce a TRUSTED click on a SearchableSelect trigger (the
trigger sits inside a <label>, so a synthetic .click() opens and immediately
closes the popover) and cannot press a real Tab key. It therefore appends
`{"kind":"need","op":...}` records to events.ndjson through the collector; this
tool turns the first unprocessed record into one shell command line.

Usage (all read-only apart from the state file):
    marker.py next            -> "<op> <needId> <arg...>" or NONE
    marker.py mark <needId>   -> record the marker as handled
    marker.py focus <needId>  -> yes | no | wait   (result of a tabUntil walk)
"""
import json
import pathlib
import sys

EVIDENCE = pathlib.Path(__file__).resolve().parent
EVENTS = EVIDENCE / "events.ndjson"
STATE = pathlib.Path("/mnt/data02/T25ronglin/code/primer/.tool-tmp/kbd-rep-marker-state.json")


def records():
    if not EVENTS.exists():
        return
    with EVENTS.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"processed": []}


def save_state(st):
    STATE.write_text(json.dumps(st), encoding="utf-8")


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "next"
    if cmd == "next":
        st = load_state()
        done = set(st["processed"])
        for rec in records():
            if rec.get("kind") != "need":
                continue
            nid = rec.get("needId")
            if nid in done:
                continue
            op = rec.get("op")
            arg = rec.get("selector")
            if op == "keys":
                arg = " ".join(rec.get("keys") or [])
            elif op == "tabUntil":
                arg = str(rec.get("max") or 40)
            elif op == "shot":
                arg = str(rec.get("name") or "shot")
            print(f"{op} {nid} {arg}")
            return 0
        print("NONE")
        return 0
    if cmd == "mark":
        st = load_state()
        nid = int(argv[2])
        if nid not in st["processed"]:
            st["processed"].append(nid)
            save_state(st)
        return 0
    if cmd == "focus":
        nid = int(argv[2])
        for rec in records():
            if rec.get("kind") == "focusReached" and rec.get("needId") == nid:
                print("yes" if rec.get("reached") else "no")
                return 0
        print("wait")
        return 0
    print("unknown command: " + cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
