#!/usr/bin/env python3
"""stage3a — find the densest 50 kb context window for the TE / repeat track.

Read-only GETs against the same backend the browser uses
(PRIMER_DATA_DIR=.tool-tmp/real-check/data, port 8833). The UI context window is
capped at 50 kb (GENOME_CONTEXT_WINDOW_SIZES, GenomeContextPanel.jsx:533) and is
centred on the 坐标 form position, so only 50 kb windows can be rendered.

Coordinate systems (AGENTS.md): the API window is 0-based half-open
(start/end are passed straight through from the UI's 1-based closed
`getContextWindowRegion`, which the service converts); the UI label printed in
the report is 1-based closed.

Three phases, each written to disk as soon as it finishes:
  1 coarse  — window/4 step across the sequence, pick the best centre
  2 refine  — around that centre at 250 kb steps
  3 fine    — around the refined centre at 50 kb steps (one window per step)
Every request URL, status, elapsed ms and `total` is kept, so the ranking can be
re-derived from the raw log.

Usage: scan-repeat-density.py <base-url> <genome-id> <seqid> [out.json]
"""
import collections
import json
import pathlib
import sys
import time
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8833/api/v1"
GENOME = sys.argv[2] if len(sys.argv) > 2 else ""
# comma-separated: the coarse pass scans every one of them, the refine passes
# only the winner
SEQIDS = [s for s in (sys.argv[3] if len(sys.argv) > 3 else "chr1").split(",") if s]
SEQID = SEQIDS[0]
OUT = pathlib.Path(sys.argv[4]) if len(sys.argv) > 4 else HERE.parent / "raw" / "stage3a-window-scan.json"
# how many coarse candidates get refined; 1 is the fast path, 3+ compares the
# strongest windows of different chromosomes instead of trusting the coarse max
TOPN = int(sys.argv[5]) if len(sys.argv) > 5 else 1
WINDOW = 50_000
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

REPORT = {
    "stage": "stage3a",
    "purpose": "find the densest 50 kb window of repeat/TE features for the UI paging check",
    "base": BASE,
    "genome_id": GENOME,
    "seqids": SEQIDS,
    "window_size_0based_half_open": WINDOW,
    "api": "GET /genomes/{id}/features?seqid=&start=&end=&track=repeat&page=1&page_size=1",
    "note": "page_size=1 keeps the payload small; `total` is what the scan ranks on",
    "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
    "requests": [],
    "phases": {},
}


def save():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2), encoding="utf-8")


def probe(start, end=None, track="repeat", extra="", seqid=None):
    end = start + WINDOW - 1 if end is None else end
    seqid = seqid or SEQID
    url = (
        f"{BASE}/genomes/{GENOME}/features?seqid={urllib.parse.quote(seqid)}"
        f"&start={start}&end={end}&track={track}&page=1&page_size=1{extra}"
    )
    t0 = time.perf_counter()
    rec = {"seqid": seqid, "start": start, "end": end, "track": track, "url": url}
    try:
        with OPENER.open(url, timeout=120) as fh:
            d = json.load(fh)
        rec["status"] = 200
        rec["total"] = d.get("total")
        rec["total_pages"] = d.get("total_pages")
        rec["items"] = len(d.get("items") or [])
    except Exception as exc:  # keep the failure in the evidence
        rec["status"] = "error"
        rec["error"] = f"{type(exc).__name__}: {exc}"
    rec["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    REPORT["requests"].append(rec)
    return rec


def phase(name, centres, label, seqid=None):
    rows = []
    for c in centres:
        start = max(1, c - WINDOW // 2)
        rec = probe(start, seqid=seqid)
        rows.append({"seqid": seqid or SEQID, "center": c, "start": start, "end": start + WINDOW - 1,
                     "total": rec.get("total"), "elapsed_ms": rec.get("elapsed_ms"), "status": rec.get("status")})
    REPORT["phases"][name] = {"label": label, "rows": rows}
    save()
    best = max((r for r in rows if isinstance(r.get("total"), int)), key=lambda r: r["total"], default=None)
    return best


def main():
    if not GENOME:
        raise SystemExit("genome id required")
    # per-seqid lengths: fai_records carries the authoritative numbers
    lengths = {}
    try:
        with OPENER.open(f"{BASE}/genomes/{GENOME}", timeout=120) as fh:
            info = json.load(fh)
        REPORT["genome"] = {k: info.get(k) for k in ("genome_id", "name", "total_length", "indexed", "has_repeat", "annotation_filename", "features_count")}
        REPORT["genome"]["seqid_count"] = len(info.get("seqids") or [])
        recs = info.get("fai_records")
        if isinstance(recs, dict):
            lengths = {str(k): v for k, v in recs.items() if isinstance(v, int)}
        elif isinstance(recs, list):
            for r in recs:
                if isinstance(r, dict):
                    nm = r.get("name") or r.get("seqid")
                    if nm and isinstance(r.get("length"), int):
                        lengths[str(nm)] = r["length"]
    except Exception as exc:
        REPORT["genome_error"] = str(exc)
    REPORT["seqid_lengths_known"] = len(lengths)
    REPORT["seqid_lengths_sampled"] = {s: lengths.get(s) for s in SEQIDS}

    t0 = time.perf_counter()
    first = probe(1, seqid=SEQIDS[0])
    REPORT["first_request_ms"] = first.get("elapsed_ms")
    per = max(0.05, (first.get("elapsed_ms") or 200) / 1000.0)
    step = 5_000_000 if per < 1.0 else 10_000_000
    REPORT["coarse_step"] = step
    print(f"first request {first.get('elapsed_ms')} ms -> coarse step {step}", flush=True)

    # ---- coarse pass over every requested sequence -------------------------
    all_rows = []
    for s in SEQIDS:
        length = lengths.get(s) or 300_000_000
        if length <= WINDOW:
            length = WINDOW + 1
        centres = list(range(step // 2, length, step))
        b = phase("coarse-" + s, centres, f"every {step} bp across {s} (length {length})", seqid=s)
        all_rows.extend(REPORT["phases"]["coarse-" + s]["rows"])
        print("coarse", s, "best:", b, flush=True)
    good = [r for r in all_rows if isinstance(r.get("total"), int)]
    if not good:
        save()
        return
    good.sort(key=lambda r: r["total"], reverse=True)
    candidates = good[:TOPN]
    REPORT["coarse_top_candidates"] = candidates
    save()

    # ---- refine every candidate, then fine-refine the winner ----------------
    refined = []
    for idx, cand in enumerate(candidates):
        length = lengths.get(cand["seqid"]) or 300_000_000
        centres2 = sorted({max(1, min(length - WINDOW, cand["center"] + d))
                           for d in range(-step, step + 1, 250_000)})
        b2 = phase(f"refine-{idx}-{cand['seqid']}", centres2,
                   f"250 kb steps within {step} bp of {cand['seqid']}:{cand['center']}", seqid=cand["seqid"])
        print("refine", idx, cand["seqid"], "best:", b2, flush=True)
        if b2 and isinstance(b2.get("total"), int):
            refined.append(b2)
    if not refined:
        save()
        return
    refined.sort(key=lambda r: r["total"], reverse=True)
    best = refined[0]
    length = lengths.get(best["seqid"]) or 300_000_000
    c = best["center"]
    centres2 = sorted({max(1, min(length - WINDOW, c + d)) for d in range(-250_000, 250_001, 50_000)})
    b3 = phase("fine", centres2, f"50 kb steps within 250 kb of {best['seqid']}:{c}", seqid=best["seqid"])
    print("fine best:", b3, flush=True)
    if b3 and isinstance(b3.get("total"), int) and b3["total"] >= best.get("total", -1):
        best = b3

    # ---- full detail for the winning window --------------------------------
    SEQID = best["seqid"]
    start = best["start"]
    detail_repeat = probe(start, track="repeat", extra="&page_size=500", seqid=SEQID)
    detail_ref = probe(start, track="reference", extra="&page_size=500", seqid=SEQID)
    items = []
    url = (
        f"{BASE}/genomes/{GENOME}/features?seqid={urllib.parse.quote(SEQID)}&start={start}"
        f"&end={start + WINDOW - 1}&track=repeat&page=1&page_size=500"
    )
    try:
        with OPENER.open(url, timeout=180) as fh:
            payload = json.load(fh)
        items = payload.get("items") or []
    except Exception as exc:
        REPORT["detail_error"] = str(exc)
    REPORT["best_window"] = {
        "seqid": SEQID,
        "scanned_seqids": SEQIDS,
        "center": best["center"],
        "api_start_0based_inclusive": start,
        "api_end_exclusive": start + WINDOW,
        "ui_label_1based_closed": f"{SEQID}:{start + 1:,}-{start + WINDOW:,}",
        "repeat_total": best.get("total"),
        "repeat_total_from_detail_request": detail_repeat.get("total"),
        "reference_total": detail_ref.get("total"),
        "repeat_total_pages_at_page_size_1": best.get("total_pages"),
        "by_type": dict(collections.Counter(str(i.get("type")) for i in items).most_common()),
        "first_five_feature_ids": [i.get("feature_id") for i in items[:5]],
    }
    REPORT["pages_needed_for_two_pages"] = {
        "at_page_size_100": (best.get("total") or 0) > 100,
        "at_page_size_250": (best.get("total") or 0) > 250,
        "at_page_size_500": (best.get("total") or 0) > 500,
        "note": "the smallest 每页条数 the UI offers is 100 (GENOME_CONTEXT_PAGE_SIZES)",
    }
    REPORT["finishedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    REPORT["elapsed_s"] = round(time.perf_counter() - t0, 1)
    save()
    print(json.dumps(REPORT["best_window"], ensure_ascii=False, indent=2), flush=True)
    print(json.dumps(REPORT["pages_needed_for_two_pages"], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
