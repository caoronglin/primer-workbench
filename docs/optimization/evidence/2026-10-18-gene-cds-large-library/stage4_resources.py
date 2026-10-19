"""Stage 4: wall clock and peak RSS per configuration.

Same measurement contract as round 49 on the real B73 store: one extraction per
process, ``time.perf_counter`` around the extraction, ``ru_maxrss`` from
``resource.getrusage``, the process baseline RSS recorded before the call, and
three samples per configuration. Percentiles use the nearest-rank method, so P95
of three samples is simply the slowest sample — stated in README.md rather than
dressed up as a tail estimate.

Writes ``raw/stage4-resources.jsonl`` (one JSON object per sample).
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RAW = HERE / "raw"
sys.path.insert(0, str(HERE))

from bench_driver import run_sample  # noqa: E402

MODES = ("single-pass", "default", "two-pass")
SAMPLES = 3
GENES = ("SYNPROBE03", "SYNPROBE02")


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    started = time.perf_counter()
    for gene in GENES:
        for mode in MODES:
            for index in range(1, SAMPLES + 1):
                sample = run_sample(mode=mode, gene=gene, label=f"stage4-{mode}",
                                    sample_index=index)
                sample["sample_index"] = index
                sample["stage"] = "stage4"
                sample["collected_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
                lines.append(json.dumps(sample, ensure_ascii=False))
                print(json.dumps({
                    "gene": gene, "mode": mode, "i": index,
                    "scans": sample.get("annotation_scans"),
                    "elapsed_s": sample.get("elapsed_s"),
                    "peak_rss_mb": sample.get("peak_rss_mb"),
                    "rss_before_mb": sample.get("rss_before_mb"),
                    "error": sample.get("error"),
                }, ensure_ascii=False), flush=True)

    out = RAW / "stage4-resources.jsonl"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")

    samples = [json.loads(line) for line in lines]
    summary = []
    for gene in GENES:
        for mode in MODES:
            group = [item for item in samples
                     if item.get("gene") == gene and item.get("mode") == mode and not item.get("error")]
            if not group:
                continue
            elapsed = sorted(item["elapsed_s"] for item in group)
            peak = sorted(item["peak_rss_mb"] for item in group)
            before = sorted(item["rss_before_mb"] for item in group)
            summary.append({
                "gene": gene, "mode": mode, "samples": len(group),
                "annotation_scans": group[0]["annotation_scans"],
                "memory_path": group[0]["memory_path"],
                "elapsed_s_p50": round(statistics.median(elapsed), 3),
                "elapsed_s_min": elapsed[0], "elapsed_s_max": elapsed[-1],
                "peak_rss_mb_p50": round(statistics.median(peak), 1),
                "peak_rss_mb_min": peak[0], "peak_rss_mb_max": peak[-1],
                "rss_before_mb_p50": round(statistics.median(before), 1),
                "peak_rss_delta_mb_p50": round(statistics.median(peak) - statistics.median(before), 1),
                "fasta_sha256": sorted({item["fasta_sha256"] for item in group}),
            })
    summary_path = RAW / "stage4-resources.summary.json"
    summary_path.write_text(json.dumps({
        "stage": "stage4",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "samples_per_mode": SAMPLES,
        "percentile_method": "nearest rank; P95 of 3 samples is the slowest sample",
        "rows": summary,
        "elapsed_s": round(time.perf_counter() - started, 1),
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"samples": len(samples), "rows": len(summary),
                      "out": str(out.relative_to(ROOT))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
