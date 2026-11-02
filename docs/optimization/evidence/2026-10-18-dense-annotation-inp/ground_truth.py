#!/usr/bin/env python3
"""Backend ground truth for the exact windows the browser run renders.

Read-only GETs against the same real-data backend the browser uses
(PRIMER_DATA_DIR=.tool-tmp/real-check/data, port 8824). This is the cross-check
for what the UI shows: the UI counts are page-scoped, these totals are
window-scoped.

Coordinate systems (AGENTS.md): the region is 0-based half-open on the API and
1-based closed in the UI; chr1:1,000,000 +/- 5,000 is API [995000, 1005000).
"""
import collections
import json
import pathlib
import urllib.request

BASE = "http://127.0.0.1:8824/api/v1"
GENOME = "52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11"  # mazie_b73_v5_gnome
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
OUT = pathlib.Path(__file__).resolve().parent / "ground-truth-api.json"


def get(path):
    with OPENER.open(BASE + path, timeout=60) as fh:
        return json.load(fh)


def window(start, end, page_size=500):
    d = get(f"/genomes/{GENOME}/features?seqid=chr1&start={start}&end={end}&page=1&page_size={page_size}")
    items = d.get("items") or []
    by_track = collections.Counter(i.get("annotation_track") for i in items)
    by_type = collections.Counter(i.get("type") for i in items)
    return {
        "api_window_0based_half_open": [start, end],
        "ui_label_1based_closed": f"chr1:{start+1:,}-{end:,}",
        "total": d["total"],
        "total_pages": d["total_pages"],
        "returned": len(items),
        "by_annotation_track": dict(by_track),
        "reference_count": by_track.get("reference", 0),
        "repeat_count": by_track.get("repeat", 0),
        "by_type": dict(by_type.most_common()),
    }


def main():
    report = {
        "genome_id": GENOME,
        "genome_name": "mazie_b73_v5_gnome",
        "coordinate_note": "API window is 0-based half-open; UI label is 1-based closed",
        "position": 1_000_000,
        "context_windows": {},
        "type_catalog": {},
        "design_sequence": None,
        "note": "The context window sizes are 10k/20k/50k (GenomeContextPanel.jsx:533). "
        "upstream/downstream form fields size the DESIGN SEQUENCE (default 500/500 -> 1001 bp), "
        "not the context window.",
    }
    for size in (10_000, 20_000, 50_000):
        upstream = size // 2
        start = 1_000_000 - upstream
        end = 1_000_000 + (size - upstream)
        report["context_windows"][f"{size//1000}kb"] = window(start, end)

    cat = get(f"/genomes/{GENOME}/feature-types?seqid=chr1&track=reference")
    report["type_catalog"] = {
        "available": cat.get("available"),
        "total": cat.get("total"),
        "annotation_revision": cat.get("annotation_revision"),
        "types": cat.get("types"),
    }

    region = get(f"/genomes/{GENOME}/region?seqid=chr1&position=1000000&upstream=500&downstream=500")
    seq = region.get("sequence") or ""
    report["design_sequence"] = {
        "request": "seqid=chr1&position=1000000&upstream=500&downstream=500",
        "length": len(seq),
        "head": seq[:40],
        "keys": sorted(region.keys()),
    }

    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: {"total": v["total"], "ref": v["reference_count"], "rep": v["repeat_count"], "pages": v["total_pages"]} for k, v in report["context_windows"].items()}, ensure_ascii=False, indent=2))
    print("design sequence length:", report["design_sequence"]["length"])
    print("written:", OUT)


if __name__ == "__main__":
    main()
