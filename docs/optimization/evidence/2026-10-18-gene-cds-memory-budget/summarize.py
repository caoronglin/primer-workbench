"""Aggregate the raw bench samples into result.json.

Reads raw_samples.jsonl (one JSON object per process, written by
run_samples.sh), adds the dataset fingerprint and the equivalence verdict, and
writes result.json. Percentiles use the nearest-rank method on the raw samples;
P95 of three samples is therefore the slowest one, which is stated in README.md.
"""
from __future__ import annotations

import hashlib
import json
import platform
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
GENOME_DIR = ROOT / "primer-data" / "uploads" / "52" / (
    "52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11"
)


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[index]


def fingerprint() -> dict[str, object]:
    partition_dir = GENOME_DIR / "gff_features_by_seqid"
    manifest_bytes = (partition_dir / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    histogram = json.loads((partition_dir / "type_histogram.json").read_text(encoding="utf-8"))
    partition_bytes = sum(
        (partition_dir / str(entry["file"])).stat().st_size for entry in manifest["seqids"].values()
    )
    return {
        "genome_upload_id": "52",
        "genome_dir": GENOME_DIR.name,
        "annotation": "Zm-B73-REFERENCE-NAM-5.0_Zm00001eb.1.gff3",
        "feature_count": manifest.get("feature_count"),
        "partition_files": len(manifest["seqids"]),
        "partition_bytes": partition_bytes,
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "manifest_has_type_counts": bool(manifest.get("type_counts")),
        "estimate_source": "gff_features_by_seqid/type_histogram.json (complete)",
        "estimate_source_complete": histogram.get("complete"),
        "cds_rows": (histogram.get("types") or {}).get("CDS"),
        "feature_types": histogram.get("types"),
    }


def main() -> int:
    samples = [json.loads(line) for line in (HERE / "raw_samples.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    groups: dict[tuple[str, str], list[dict]] = {}
    for sample in samples:
        groups.setdefault((sample["gene"], sample["memory_path"]), []).append(sample)

    rows = []
    for (gene, path), group in sorted(groups.items()):
        elapsed = [item["elapsed_s"] for item in group]
        peak = [item["peak_rss_mb"] for item in group]
        rows.append({
            "gene": gene,
            "memory_path": path,
            "annotation_scans": group[0]["annotation_scans"],
            "samples": len(group),
            "elapsed_s_p50": round(statistics.median(elapsed), 3),
            "elapsed_s_min": min(elapsed),
            "elapsed_s_max": max(elapsed),
            "elapsed_s_p95": round(_percentile(elapsed, 0.95), 3),
            "peak_rss_mb_p50": round(statistics.median(peak), 1),
            "peak_rss_mb_min": min(peak),
            "peak_rss_mb_max": max(peak),
            "rss_before_mb_p50": round(statistics.median([item["rss_before_mb"] for item in group]), 1),
            "transcript_id": group[0]["transcript_id"],
            "length": group[0]["length"],
            "transcript_count": group[0]["transcript_count"],
            "segments": group[0]["segments"],
            "fasta_sha256": sorted({item["fasta_sha256"] for item in group}),
            "sequence_sha256": sorted({item["sequence_sha256"] for item in group}),
        })

    equivalence = {}
    for gene in sorted({gene for gene, _ in groups}):
        single = {item["fasta_sha256"] for item in groups.get((gene, "single_pass"), [])}
        two_pass = {item["fasta_sha256"] for item in groups.get((gene, "two_pass"), [])}
        equivalence[gene] = {
            "single_pass_fasta_sha256": sorted(single),
            "two_pass_fasta_sha256": sorted(two_pass),
            "identical": len(single) == 1 and single == two_pass,
        }

    default_rows = [item for item in samples if item["mode"] == "default"]
    result = {
        "date": "2026-10-18",
        "baseline_commit": "573ed9c",
        "machine": platform.platform(),
        "python": platform.python_version(),
        "measurement": {
            "clock": "time.perf_counter around GenomeService.extract_gene_cds",
            "peak_rss": "resource.getrusage(RUSAGE_SELF).ru_maxrss / 1024 (MiB), one extraction per process",
            "samples_per_mode": 3,
            "percentile_method": "nearest rank on 3 samples (P95 == slowest sample)",
        },
        "dataset": fingerprint(),
        "setting": {
            "name": "gene_cds_max_in_memory_cds_rows",
            "env": "PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS",
            "default": 500000,
            "modes": {
                "default": "unset -> 500000; B73 publishes 403367 CDS rows, so the single pass is kept",
                "single-pass": "100000000 (budget above the estimate)",
                "two-pass": "0 (always the bounded-memory path)",
            },
        },
        "results": rows,
        "fasta_equivalence": equivalence,
        "default_mode_samples": [
            {key: item[key] for key in ("gene", "memory_path", "annotation_scans", "elapsed_s", "peak_rss_mb",
                                        "transcript_id", "length", "fasta_sha256")}
            for item in default_rows
        ],
        "raw_samples": "raw_samples.jsonl",
    }
    (HERE / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"rows": len(rows), "equivalent": all(item["identical"] for item in equivalence.values())},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
