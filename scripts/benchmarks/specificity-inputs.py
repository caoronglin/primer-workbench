"""只读 B1 输入/BLAST hit 规模测量；不接入生产筛选，不改变科学判据。

从仓库根目录执行：python scripts/benchmarks/specificity-inputs.py --output /tmp/b1-inputs.json
需要已安装的本地 BLAST+ 与可用的 Primer3 扩展。复用数据库的搜索计时与准备耗时分开记录。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import statistics
import tempfile
import time
from pathlib import Path

from primer3.web.services.blast_service import BlastService

ROOT = Path(__file__).resolve().parents[2]


class BenchmarkUploads:
    def __init__(self, fasta: Path, directory: Path):
        self.fasta = fasta
        self.directory = directory

    def get_path(self, _genome_id):
        return self.fasta

    def get_genome_dir(self, _genome_id):
        return self.directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if args.repeats < 5:
        parser.error("至少测量 5 次，禁止用最快单次结果代替分布")
    fixture = ROOT / "tests/benchmark/genomes/synthetic_10kb.fa"
    case_path = ROOT / "tests/benchmark/cases.yaml"
    cases = json.loads(case_path.read_text())["cases"]
    pairs = [{"pair_id": case["id"], "left_sequence": case["left_sequence"],
              "right_sequence": case["right_sequence"]} for case in cases]
    params = {"max_mismatches": 3, "max_gaps": 1, "site_limit": 100, "threads": 1, "max_amplicon_length": 2000}
    with tempfile.TemporaryDirectory(prefix="primer-b1-inputs-") as temp:
        service = BlastService(upload_repo=BenchmarkUploads(fixture, Path(temp)))
        availability = service.availability()
        if not availability.get("available"):
            raise SystemExit(f"BLAST 不可用：{availability}")
        start = time.perf_counter()
        result = service.check_genome("b1-measurement", pairs, params=params)
        preparation_ms = (time.perf_counter() - start) * 1000
        timings = []
        for _ in range(args.repeats):
            start = time.perf_counter()
            result = service.check_genome("b1-measurement", pairs, params=params)
            timings.append((time.perf_counter() - start) * 1000)
    counts = [{"pair_id": report["pair_id"], "left_hits": len(report["left_hits"]),
               "right_hits": len(report["right_hits"]), "gapped_hits": report.get("gapped_hit_count"),
               "truncated": any(report.get(key) for key in ("left_hits_truncated", "right_hits_truncated", "amplicons_truncated"))}
              for report in result["reports"]]
    output = {"machine": platform.platform(), "python": platform.python_version(),
              "engine": availability, "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
              "cases_sha256": hashlib.sha256(case_path.read_bytes()).hexdigest(),
              "input_pairs": len(pairs), "input_oligos": len(pairs) * 2, "params": params,
              "prepare_and_first_run_ms": preparation_ms, "n": len(timings),
              "search_p50_ms": statistics.median(timings), "search_p95_ms": sorted(timings)[math.ceil(.95 * len(timings)) - 1],
              "counts": counts, "production_filter_enabled": False,
              "limitation": "B1 synthetic fixture only. No k-mer recall or whole-genome speed claim."}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
