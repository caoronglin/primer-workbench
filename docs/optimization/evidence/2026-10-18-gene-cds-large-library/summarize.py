"""Stage 6: fold the raw stage outputs into ``result.json``.

Reads only the files under ``raw/`` (nothing is re-measured here) and writes the
aggregate next to README.md. The limitations are part of the payload, not only
of the prose: sample count, percentile method and the synthetic nature of the
library are all recorded in the JSON.
"""
from __future__ import annotations

import hashlib
import json
import platform
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RAW = HERE / "raw"


def _load(name: str) -> dict:
    return json.loads((RAW / name).read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    stage1 = _load("stage1-library.json")
    stage2 = _load("stage2-parity.json")
    stage3 = _load("stage3-paths.json")
    stage5 = _load("stage5-boundaries.json")
    stage4_samples = [json.loads(line) for line in
                      (RAW / "stage4-resources.jsonl").read_text(encoding="utf-8").splitlines()
                      if line.strip()]
    stage4_summary = _load("stage4-resources.summary.json")

    comparison = []
    for row in stage4_summary["rows"]:
        comparison.append({
            "gene": row["gene"], "mode": row["mode"], "memory_path": row["memory_path"],
            "annotation_scans": row["annotation_scans"], "samples": row["samples"],
            "elapsed_s_p50": row["elapsed_s_p50"], "elapsed_s_min": row["elapsed_s_min"],
            "elapsed_s_max": row["elapsed_s_max"],
            "peak_rss_mb_p50": row["peak_rss_mb_p50"], "peak_rss_mb_min": row["peak_rss_mb_min"],
            "peak_rss_mb_max": row["peak_rss_mb_max"],
            "rss_before_mb_p50": row["rss_before_mb_p50"],
            "peak_rss_delta_mb_p50": row["peak_rss_delta_mb_p50"],
        })

    deltas = []
    for gene in sorted({row["gene"] for row in comparison}):
        single = next((row for row in comparison if row["gene"] == gene and row["mode"] == "single-pass"), None)
        two = next((row for row in comparison if row["gene"] == gene and row["mode"] == "two-pass"), None)
        default = next((row for row in comparison if row["gene"] == gene and row["mode"] == "default"), None)
        if not (single and two):
            continue
        deltas.append({
            "gene": gene,
            "peak_rss_mb_single_minus_two_pass": round(single["peak_rss_mb_p50"] - two["peak_rss_mb_p50"], 1),
            "peak_rss_pct_two_pass_vs_single": round(
                (two["peak_rss_mb_p50"] - single["peak_rss_mb_p50"]) / single["peak_rss_mb_p50"] * 100, 1),
            "peak_rss_delta_pct_two_pass_vs_single": round(
                (default["peak_rss_mb_p50"] - two["peak_rss_mb_p50"]) / two["peak_rss_mb_p50"] * 100, 1)
            if default else None,
            "elapsed_ratio_two_pass_over_single": round(
                two["elapsed_s_p50"] / single["elapsed_s_p50"], 3),
            # The default configuration has to behave like the forced two-pass
            # one: same path, same scan count, and a peak within the sample
            # spread (a P50 is not expected to match to the decimal).
            "default_matches_forced_two_pass": bool(
                default and default["memory_path"] == two["memory_path"]
                and default["annotation_scans"] == two["annotation_scans"]
                and abs(default["peak_rss_mb_p50"] - two["peak_rss_mb_p50"]) <= 5.0
                and abs(default["elapsed_s_p50"] - two["elapsed_s_p50"]) / two["elapsed_s_p50"] <= 0.10),
        })

    result = {
        "date": "2026-10-19",
        "baseline_commit": "b353a19",
        "supersedes_gap": (
            "docs/optimization/evidence/2026-10-18-gene-cds-memory-budget/README.md 的"
            "「未验证：超过默认阈值 500,000 行 CDS 的真实注释库」"
        ),
        "synthetic": True,
        "nature": stage1["nature"],
        "machine": {
            "platform": platform.platform(),
            "uname": stage1["tool"]["uname"],
            "cpu_count": len(__import__("os").sched_getaffinity(0)),
            "memory_total_kb": _meminfo_total_kb(),
        },
        "python": stage1["tool"]["python"],
        "measurement": {
            "clock": "time.perf_counter around GenomeService.extract_gene_cds",
            "peak_rss": "resource.getrusage(RUSAGE_SELF).ru_maxrss / 1024 (MiB)",
            "process_isolation": stage2["process_isolation"],
            "samples_per_mode": stage4_summary["samples_per_mode"],
            "percentile_method": stage4_summary["percentile_method"],
            "baseline_rss": "rss_before_mb = 同一次 getrusage 调用在提取开始前读到的峰值",
            "path_proof": stage3["technique"],
        },
        "dataset": {
            "genome_id": stage1["genome_id"],
            "data_root": stage1["data_root"],
            "uploads_layout": stage1["uploads_layout"],
            "cds_rows": stage1["cds_rows"],
            "cds_rows_agree_manifest_gff3_histogram": stage1["cds_rows_agree"],
            "feature_count": stage1["feature_count"],
            "genes": stage1["gff3"]["genes"],
            "partition_count": stage1["partition_count"],
            "seqid_shares": stage1["seqid_shares"],
            "manifest_sha256": stage1["manifest"]["sha256"],
            "type_counts_flat": stage1["manifest"]["type_counts_flat"],
            "type_histogram_complete": stage1["type_histogram"]["complete"],
            "strands": stage1["gff3"]["strands"],
            "cds_phase_values": stage1["gff3"]["cds_phase_values"],
            "genes_by_transcript_count": stage1["gff3"]["genes_by_transcript_count"],
            "bytes": stage1["bytes"],
            "gff3_sha256": stage1["gff3"]["sha256"],
            "fasta_sha256": stage1["fasta"]["sha256"],
        },
        "setting": {
            "name": "gene_cds_max_in_memory_cds_rows",
            "env": "PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS",
            "default_observed": stage3["settings_probe"]["parsed"],
            "decision_rule": stage3["decision_rule"],
            "modes": stage2["modes"],
        },
        "parity": {
            "genes": stage2["genes"],
            "all_identical": stage2["all_identical"],
            "identical_fasta_sha256": {row["gene"]: row["fasta_sha256"]["default"] for row in stage2["rows"]},
            "identical_payload": {row["gene"]: row["identical_payload"] for row in stage2["rows"]},
            "rows": stage2["rows"],
        },
        "path_proof": {
            "published_estimate": stage3["published_estimate"],
            "arithmetic": stage3["arithmetic"],
            "genes_checked": stage3["genes_checked"],
            "default_two_pass_genes": stage3["default_two_pass_genes"],
            "all_default_two_pass": stage3["all_default_two_pass"],
            "all_forced_single_pass_single": stage3["all_forced_single_pass_single"],
            "error_parity": stage3["error_parity"],
            "process_failures": stage3["process_failures"],
            "rows": stage3["rows"],
        },
        "resources": {
            "rows": comparison,
            "deltas": deltas,
            "raw_samples": "raw/stage4-resources.jsonl",
            "sample_count": len(stage4_samples),
        },
        "boundaries": {
            "rule": stage5["decision_rule"],
            "source_store_unmodified": stage5["source_store"]["unmodified_after_run"],
            "sequence_identical_to_source": stage5["sequence_identical_to_source"],
            "cases": [{key: case[key] for key in
                       ("case", "note", "expected", "budget_env", "store_mutations",
                        "store_state", "observed", "matches_expectation")}
                      for case in stage5["cases"]],
        },
        "limitations": [
            "数据是结构真实、序列合成的库：GFF3 的行类型/坐标/phase/链向/Parent 关系按 B73 形态生成，"
            "序列与基因模型来自固定 seed 的 PRNG，不能当作真实生物注释库。",
            "每配置 3 个样本、每样本一个独立进程；百分位用最近秩法，3 样本的 P95 就是最慢那个样本，"
            "不构成分布尾部的估计量。",
            "只测了两个基因、三种配置，没有覆盖同一基因多次重复以外的并发/多基因同时提取场景。",
            "两遍路径在本机上按预期省内存并多花约 1.7 倍墙钟；未在慢盘/冷缓存条件下复测。",
            "stage5 的库副本用硬链接共享大文件，只改写小元数据；原库未被修改（脚本自检已记录）。",
        ],
        "not_verified": [
            "真实（而非合成）注释库上超过 500,000 行 CDS 的行为。",
            "浏览器端端到端与前端回归。",
            "全量后端测试套件。",
        ],
        "rollback": (
            "本目录只写证据与生成脚本，未改任何产品代码；回滚单元 = 删除本目录与 "
            ".tool-tmp/large-cds/。产品侧回滚见 2026-10-18-gene-cds-memory-budget/README.md。"
        ),
        "scripts": {
            name: _sha256(HERE / name)
            for name in sorted(path.name for path in HERE.glob("*.py"))
        },
    }
    out = HERE / "result.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "all_identical": result["parity"]["all_identical"],
        "all_default_two_pass": result["path_proof"]["all_default_two_pass"],
        "resources_rows": len(comparison),
        "boundary_cases": len(result["boundaries"]["cases"]),
        "out": str(out.relative_to(ROOT)),
    }, ensure_ascii=False))
    return 0


def _meminfo_total_kb() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1])
    except OSError:
        return None
    return None


if __name__ == "__main__":
    raise SystemExit(main())
