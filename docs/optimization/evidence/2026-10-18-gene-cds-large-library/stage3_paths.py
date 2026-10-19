"""Stage 3: prove the *default* configuration really took the two-pass path.

Round 49 could only show "estimate <= threshold, therefore single pass" on the
real B73 store (403,367 CDS rows < 500,000). This library publishes 640,169 CDS
rows, so the default budget must flip the decision. The proof is observational,
not arithmetic: each run replaces ``primer3.web.genome.gene_cds._scan_annotation``
with a counting wrapper inside the bench process (product code is untouched), and
the number of annotation scans per extraction is recorded.

Writes ``raw/stage3-paths.json``.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RAW = HERE / "raw"
PYTHON_NAME = ROOT / ".venv" / "bin" / "python"
sys.path.insert(0, str(HERE))

from bench_driver import genome_id, probe_genes, run_sample  # noqa: E402

DATA_DIR = ROOT / ".tool-tmp" / "large-cds" / "data"
MODES = ("default", "two-pass", "single-pass")


def settings_probe() -> dict:
    """Read the effective default budget from Settings in a throwaway process."""
    script = (
        "import json;from primer3.web.settings import get_settings;"
        "s=get_settings();"
        "print(json.dumps({'field':'gene_cds_max_in_memory_cds_rows',"
        "'value':s.gene_cds_max_in_memory_cds_rows}))"
    )
    env = {key: value for key, value in os.environ.items()
           if key != "PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS"}
    env["PRIMER_DATA_DIR"] = str(DATA_DIR)
    completed = subprocess.run([str(ROOT / ".venv" / "bin" / "python"), "-c", script],
                               capture_output=True, text=True, cwd=str(ROOT), env=env)
    parsed: dict = {}
    for line in completed.stdout.strip().splitlines():
        try:
            parsed = json.loads(line)
            break
        except ValueError:
            continue
    return {"command": f"{PYTHON_NAME} -c <settings probe>",
            "env_var_unset": True, "data_dir": str(DATA_DIR),
            "parsed": parsed, "returncode": completed.returncode,
            "stderr": completed.stderr.strip()[-500:]}


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    stage1 = json.loads((RAW / "stage1-library.json").read_text(encoding="utf-8"))
    genes = probe_genes()
    # Two randomly generated genes on top of the hand-shaped probes. The gene
    # counter is five digits wide (``SYN<seqid>g00023``).
    random_genes = ["SYNchr1g00023", "SYNchr3g00007"]
    # A gene that is not in the library at all: the three configurations must
    # still fail with byte-identical wording.
    unknown_genes = ["SYNchr1g99999"]

    samples: list[dict] = []
    for gene in [*genes, *random_genes, *unknown_genes]:
        for mode in MODES:
            sample = run_sample(mode=mode, gene=gene, label=f"stage3-{mode}")
            samples.append(sample)
            print(json.dumps({"gene": gene, "mode": mode,
                              "scans": sample.get("annotation_scans"),
                              "path": sample.get("memory_path"),
                              "fasta": (sample.get("fasta_sha256") or "")[:12],
                              "error": sample.get("error")}, ensure_ascii=False), flush=True)

    error_parity = []
    for gene in unknown_genes:
        messages = {sample.get("mode"): sample.get("error") for sample in samples
                    if sample.get("gene") == gene}
        error_parity.append({
            "gene": gene,
            "messages": messages,
            "identical_across_modes": len(set(messages.values())) == 1 and None not in messages.values(),
        })

    by_gene: dict[str, dict] = {}
    for sample in samples:
        if sample.get("error"):
            continue
        by_gene.setdefault(sample["gene"], {})[sample["mode"]] = sample

    rows = []
    for gene, per_mode in by_gene.items():
        default = per_mode.get("default", {})
        rows.append({
            "gene": gene,
            "annotation_scans": {mode: per_mode.get(mode, {}).get("annotation_scans") for mode in MODES},
            "memory_path": {mode: per_mode.get(mode, {}).get("memory_path") for mode in MODES},
            "budget_env": {mode: per_mode.get(mode, {}).get("budget_env") for mode in MODES},
            "default_took_two_pass": default.get("annotation_scans") == 2,
            "forced_two_pass_scans": per_mode.get("two-pass", {}).get("annotation_scans"),
            "forced_single_pass_scans": per_mode.get("single-pass", {}).get("annotation_scans"),
            "fasta_sha256": {mode: per_mode.get(mode, {}).get("fasta_sha256") for mode in MODES},
            "identical_fasta": len({per_mode.get(mode, {}).get("fasta_sha256")
                                    for mode in MODES}) == 1,
        })

    published_cds = stage1["cds_rows"]
    report = {
        "stage": "stage3",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "baseline_commit": "b353a19",
        "genome_id": genome_id(),
        "technique": (
            "bench_large_cds.py 在自己的进程里把 primer3.web.genome.gene_cds._scan_annotation "
            "包成计数函数；产品代码一行未改，扫描次数是观测值不是推算值。"
        ),
        "published_estimate": {
            "source": "gff_features_by_seqid/manifest.json type_counts",
            "cds_rows": published_cds,
            "manifest_sha256": stage1["manifest"]["sha256"],
        },
        "default_budget": 500000,
        "decision_rule": "two-pass iff published CDS rows > budget (strictly greater)",
        "arithmetic": f"{published_cds} > 500000 -> {published_cds > 500000}",
        "settings_probe": settings_probe(),
        "rows": rows,
        "default_two_pass_genes": sum(1 for row in rows if row["default_took_two_pass"]),
        "genes_checked": len(rows),
        "all_default_two_pass": bool(rows) and all(row["default_took_two_pass"] for row in rows),
        "all_forced_single_pass_single": all(row["forced_single_pass_scans"] == 1 for row in rows),
        "all_three_paths_agree": all(row["identical_fasta"] for row in rows),
        "error_parity": error_parity,
        "error_runs": sorted({(item.get("gene"), item.get("mode")) for item in samples
                              if item.get("error")}),
        "process_failures": [item.get("argv") for item in samples
                             if item.get("error") == "process_failed"],
    }
    out = RAW / "stage3-paths.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"all_default_two_pass": report["all_default_two_pass"],
                      "genes_checked": report["genes_checked"],
                      "settings": report["settings_probe"]["parsed"],
                      "error_parity": report["error_parity"],
                      "process_failures": report["process_failures"],
                      "out": str(out.relative_to(ROOT))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
