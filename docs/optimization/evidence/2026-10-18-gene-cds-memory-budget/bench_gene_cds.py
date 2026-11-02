"""Gene CDS extraction benchmark: wall clock + peak RSS on the real B73 store.

One extraction per process, so ``ru_maxrss`` is that extraction's own peak and
never an average of a warm interpreter. The harness drives the real
``GenomeService.extract_gene_cds`` (same manifest estimate, same setting, same
read lock) and only counts the annotation scans to prove which memory path ran.

Usage (one process per sample):
    .venv/bin/python docs/optimization/evidence/2026-10-18-gene-cds-memory-budget/bench_gene_cds.py \
        --mode single-pass --gene Zm00001eb000010

``--mode default`` leaves PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS unset,
``--mode two-pass`` sets it to 0 (always the bounded-memory path) and
``--mode single-pass`` sets it above the store's published CDS row count.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import resource
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

GENOME_ID = "52"
B73_GENOME_DIR = ROOT / "primer-data" / "uploads" / GENOME_ID / (
    "52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11"
)
MODE_ENV = {"default": None, "single-pass": "100000000", "two-pass": "0"}


def _peak_rss_mb() -> float:
    """ru_maxrss is KiB on Linux."""
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gene", default="Zm00001eb000010")
    parser.add_argument("--transcript", default=None)
    parser.add_argument("--mode", choices=sorted(MODE_ENV), default="default")
    parser.add_argument("--genome-dir", default=str(B73_GENOME_DIR))
    args = parser.parse_args()

    budget = MODE_ENV[args.mode]
    if budget is None:
        os.environ.pop("PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS", None)
    else:
        os.environ["PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS"] = budget

    from primer3.web.genome import gene_cds as gene_cds_module
    from primer3.web.services.genome_service import GenomeService

    # Count annotation scans without changing what the extraction does.
    scans = 0
    original_scan = gene_cds_module._scan_annotation

    def counting_scan(*args, **kwargs):
        nonlocal scans
        scans += 1
        return original_scan(*args, **kwargs)

    gene_cds_module._scan_annotation = counting_scan

    genome_dir = Path(args.genome_dir)
    service = GenomeService()
    rss_before_mb = _peak_rss_mb()
    started = time.perf_counter()
    result = service.extract_gene_cds(genome_dir.name, args.gene, args.transcript)
    elapsed = time.perf_counter() - started
    peak_mb = _peak_rss_mb()

    print(json.dumps({
        "gene": args.gene,
        "transcript_requested": args.transcript,
        "mode": args.mode,
        "budget_env": budget,
        "annotation_scans": scans,
        "memory_path": "two_pass" if scans == 2 else "single_pass",
        "rss_before_mb": rss_before_mb,
        "elapsed_s": round(elapsed, 3),
        "peak_rss_mb": peak_mb,
        "peak_rss_delta_mb": round(peak_mb - rss_before_mb, 1),
        "transcript_id": result["transcript_id"],
        "length": result["length"],
        "transcript_count": result["transcript_count"],
        "segments": len(result["segments"]),
        "fasta_sha256": hashlib.sha256(result["fasta"].encode()).hexdigest(),
        "sequence_sha256": hashlib.sha256(result["sequence"].encode()).hexdigest(),
        "python": platform.python_version(),
        "platform": platform.platform(),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
