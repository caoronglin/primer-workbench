"""Read-only warm-cache CDS A/B: git baseline vs actual working-tree parser.

Run from repository root with dataset directory and an output JSON path. Does
not instantiate GenomeService or write annotation sidecars/locks. Only switches
one function in this benchmark process; no production data is modified.
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from primer3.web.genome import feature_store as store
from primer3.web.genome.fasta_stream import load_index, read_sequence
from primer3.web.genome.gene_cds import extract_gene_cds
from primer3.web.errors import ValidationError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baseline", default="f0f89a0")
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    base = args.dataset
    manifest_path = base / "gff_features_by_seqid/manifest.json"
    manifest = json.loads(manifest_path.read_text())
    type_counts = manifest.get("type_counts") or {}
    cds_count = sum(int(n) for counts in type_counts.values()
                    for kind, n in counts.items() if kind.lower() == "cds")
    if not cds_count:
        histogram = store.load_type_histogram(base / "gff_features_by_seqid") or {}
        cds_count = sum(int(n) for kind, n in histogram.get("types", {}).items() if kind.lower() == "cds")
    if not cds_count:
        raise RuntimeError("A published CDS count is required for this benchmark")
    fasta = base / "Zm-B73-REFERENCE-NAM-5.0.fa"
    index = load_index(base / "fasta_index.json", fasta)
    namespace = {"__name__": store.__name__}
    source = subprocess.check_output([
        "git", "show", f"{args.baseline}:primer3/web/genome/feature_store.py",
    ], text=True)
    exec(compile(source, "<baseline-feature-store>", "exec"), namespace)
    original = store._iter_compact_feature_lines
    variants = {"baseline": namespace["_iter_compact_feature_lines"], "optimized": original}

    def run(gene, variant, budget=500_000):
        store._iter_compact_feature_lines = variants[variant]
        try:
            result = extract_gene_cds(
                lambda: store.iter_feature_store(base / "gff_features_by_seqid", base / "gff_features.json"),
                lambda seqid, start, end: read_sequence(fasta, index.get_entry(seqid), start=start, end=end),
                {entry.seqid: entry.length for entry in index.entries.values()}, gene,
                estimated_cds_rows=cds_count, max_in_memory_cds_rows=budget,
            )
            return {"payload_sha256": hashlib.sha256(json.dumps(result, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
                    "transcript": result["transcript_id"], "length": result["length"], "segments": len(result["segments"])}
        except ValidationError as exc:
            return {"error_type": type(exc).__name__, "error": str(exc)}

    samples = []
    try:
        # Explicit untimed warm-up, then alternate order to limit cache/order bias.
        assert run("Zm00001eb000010", "baseline") == run("Zm00001eb000010", "optimized")
        for iteration in range(args.runs):
            for variant in (["baseline", "optimized"] if iteration % 2 == 0 else ["optimized", "baseline"]):
                gc.collect()
                started = time.perf_counter()
                result = run("Zm00001eb000010", variant)
                sample = {"iteration": iteration, "variant": variant, "elapsed_s": time.perf_counter() - started, "result": result}
                samples.append(sample)
                print(json.dumps(sample), flush=True)
        assert "error" not in samples[0]["result"]
        assert all(sample["result"] == samples[0]["result"] for sample in samples)
        checks = []
        for gene in ["Zm00001eb100000", "Zm00001eb300000", "Zm00001eb500000", "Zm00001eb700000"]:
            before, after = run(gene, "baseline"), run(gene, "optimized")
            assert before == after
            checks.append({"gene": gene, "result": after})
        before, after = run("Zm00001eb000010", "baseline", 0), run("Zm00001eb000010", "optimized", 0)
        assert before == after == samples[0]["result"]
        checks.append({"forced_two_pass": True, "result": after})
    finally:
        store._iter_compact_feature_lines = original
    summary = {}
    for variant in variants:
        times = sorted(sample["elapsed_s"] for sample in samples if sample["variant"] == variant)
        summary[variant] = {"n": len(times), "p50_s": statistics.median(times), "p95_nearest_rank_s": times[math.ceil(.95 * len(times)) - 1]}
    output = {"python": sys.version, "platform": platform.platform(), "cpu": platform.processor(),
              "baseline": args.baseline, "mode": "warm OS cache, sequential alternating, same interpreter",
              "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
              "feature_count": manifest.get("feature_count"), "cds_count": cds_count,
              "source_sha256": hashlib.sha256(Path(store.__file__).read_bytes()).hexdigest(),
              "summary": summary, "samples": samples, "checks": checks}
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
