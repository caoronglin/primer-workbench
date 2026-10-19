"""Gene CDS extraction benchmark on the synthetic large-CDS library.

Measurement is deliberately identical to the round-49 real-B73 harness
(``2026-10-18-gene-cds-memory-budget/bench_gene_cds.py``): one extraction per
process, ``time.perf_counter`` around ``GenomeService.extract_gene_cds``,
``resource.getrusage(RUSAGE_SELF).ru_maxrss / 1024`` for the peak in MiB, and
``_scan_annotation`` wrapped by a counter so the memory path is *observed*
rather than inferred from the setting.

The only additions over the round-49 script are ``--budget`` (an arbitrary
``PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS`` value, needed for the exact-threshold
boundary case) and ``--data-dir``/``--genome-id`` (needed to benchmark a store
copy whose ``manifest.json`` / ``type_histogram.json`` were altered).

Usage (one process per sample):
    .venv/bin/python bench_large_cds.py --mode default --gene SYNPROBE03
    .venv/bin/python bench_large_cds.py --mode two-pass --gene SYNPROBE03
    .venv/bin/python bench_large_cds.py --mode single-pass --gene SYNPROBE03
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

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))

DEFAULT_DATA_DIR = ROOT / ".tool-tmp" / "large-cds" / "data"
# Same three configurations as round 49 on the real B73 store.
MODE_ENV = {"default": None, "single-pass": "100000000", "two-pass": "0"}


def _peak_rss_mb() -> float:
    """ru_maxrss is KiB on Linux."""
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gene", default="SYNPROBE03")
    parser.add_argument("--transcript", default=None)
    parser.add_argument("--mode", choices=sorted(MODE_ENV), default="default")
    parser.add_argument("--budget", default=None,
                        help="explicit PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS (overrides --mode)")
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    parser.add_argument("--genome-id", default=None, help="defaults to the single genome in --data-dir")
    parser.add_argument("--label", default=None, help="free-form tag recorded in the sample")
    parser.add_argument("--sample-index", type=int, default=None)
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    genome_id = args.genome_id
    if genome_id is None:
        candidates = sorted((data_dir / "uploads").glob("*/*"))
        if not candidates:
            raise SystemExit(f"no genome store under {data_dir / 'uploads'}")
        genome_id = candidates[0].name
    budget = args.budget if args.budget is not None else MODE_ENV[args.mode]
    os.environ["PRIMER_DATA_DIR"] = str(data_dir)
    if budget is None:
        os.environ.pop("PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS", None)
    else:
        os.environ["PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS"] = str(budget)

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

    service = GenomeService()
    rss_before_mb = _peak_rss_mb()
    started = time.perf_counter()
    try:
        result = service.extract_gene_cds(genome_id, args.gene, args.transcript)
        error = None
    except Exception as exc:  # keep the sample: a boundary case may legitimately fail
        result, error = None, f"{type(exc).__name__}: {exc}"
    elapsed = time.perf_counter() - started
    peak_mb = _peak_rss_mb()

    print(json.dumps({
        "label": args.label or args.mode,
        "sample_index": args.sample_index,
        "gene": args.gene,
        "transcript_requested": args.transcript,
        "mode": args.mode,
        "budget_env": None if budget is None else str(budget),
        "data_dir": str(data_dir),
        "genome_id": genome_id,
        "annotation_scans": scans,
        "memory_path": "two_pass" if scans == 2 else ("single_pass" if scans == 1 else f"scans_{scans}"),
        "rss_before_mb": rss_before_mb,
        "elapsed_s": round(elapsed, 3),
        "peak_rss_mb": peak_mb,
        "peak_rss_delta_mb": round(peak_mb - rss_before_mb, 1),
        "error": error,
        "transcript_id": (result or {}).get("transcript_id"),
        "length": (result or {}).get("length"),
        "transcript_count": (result or {}).get("transcript_count"),
        "segments": len((result or {}).get("segments") or []),
        "fasta_sha256": hashlib.sha256(result["fasta"].encode()).hexdigest() if result else None,
        "sequence_sha256": hashlib.sha256(result["sequence"].encode()).hexdigest() if result else None,
        "payload_sha256": hashlib.sha256(
            json.dumps(result, ensure_ascii=False, sort_keys=True).encode()).hexdigest() if result else None,
        "python": platform.python_version(),
        "platform": platform.platform(),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
