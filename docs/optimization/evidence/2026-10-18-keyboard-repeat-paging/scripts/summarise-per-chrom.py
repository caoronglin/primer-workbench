#!/usr/bin/env python3
"""Rank the per-chromosome 50 kb density scans (stage3a4-<seqid>.json)."""
import glob
import json
import os
import sys

RAW = sys.argv[1] if len(sys.argv) > 1 else "raw"
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(RAW, "stage3a4-per-chromosome.json")
rows = []
for path in sorted(glob.glob(os.path.join(RAW, "stage3a4-chr*.json"))):
    d = json.load(open(path, encoding="utf-8"))
    b = d.get("best_window") or {}
    rows.append({
        "seqid": b.get("seqid"),
        "repeat_total_in_50kb": b.get("repeat_total"),
        "center": b.get("center"),
        "ui_label_1based_closed": b.get("ui_label_1based_closed"),
        "requests": len(d.get("requests") or []),
        "source": os.path.basename(path),
    })
rows.sort(key=lambda r: -(r["repeat_total_in_50kb"] or 0))
json.dump({"per_chromosome_best": rows, "winner": rows[0] if rows else None},
          open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
for r in rows:
    print("%-8s %5s  center=%-12s %s  (%s requests)" % (
        r["seqid"], r["repeat_total_in_50kb"], r["center"], r["ui_label_1based_closed"], r["requests"]))
print("winner:", json.dumps(rows[0], ensure_ascii=False) if rows else None)
