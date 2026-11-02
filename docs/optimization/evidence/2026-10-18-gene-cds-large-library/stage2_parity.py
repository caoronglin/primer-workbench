"""Stage 2: byte-for-byte parity of the three configurations on one batch of genes.

Runs the default budget (expected to take the two-pass path on this library),
``PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS=0`` (forced two-pass) and
``=100000000`` (single pass) against the same 3-5 probe genes, one independent
process per run, and compares the SHA-256 of the returned FASTA, of the bare
sequence and of the whole payload. Writes ``raw/stage2-parity.json``.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RAW = HERE / "raw"
sys.path.insert(0, str(HERE))

from bench_driver import genome_id, probe_genes, run_sample  # noqa: E402

MODES = ("default", "two-pass", "single-pass")


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    genes = probe_genes()
    library = json.loads(
        (ROOT / ".tool-tmp" / "large-cds" / "library_fingerprint.json").read_text(encoding="utf-8")
    )
    probes = library["probe_genes"]["probe_gene_summary"]

    samples: list[dict] = []
    started = time.perf_counter()
    for gene in genes:
        for mode in MODES:
            sample = run_sample(mode=mode, gene=gene, label=f"stage2-{mode}")
            samples.append(sample)
            print(json.dumps({
                "gene": gene, "mode": mode, "scans": sample.get("annotation_scans"),
                "path": sample.get("memory_path"), "elapsed_s": sample.get("elapsed_s"),
                "peak_rss_mb": sample.get("peak_rss_mb"),
                "fasta_sha256": (sample.get("fasta_sha256") or "")[:16],
                "error": sample.get("error"),
            }, ensure_ascii=False), flush=True)

    rows = []
    for gene in genes:
        per_mode = {mode: next((item for item in samples
                                if item.get("gene") == gene and item.get("mode") == mode), {})
                    for mode in MODES}
        shas = {mode: per_mode[mode].get("fasta_sha256") for mode in MODES}
        seqs = {mode: per_mode[mode].get("sequence_sha256") for mode in MODES}
        payloads = {mode: per_mode[mode].get("payload_sha256") for mode in MODES}
        distinct_fasta = sorted({value for value in shas.values() if value})
        rows.append({
            "gene": gene,
            "probe": probes.get(gene, {}),
            "annotation_scans": {mode: per_mode[mode].get("annotation_scans") for mode in MODES},
            "memory_path": {mode: per_mode[mode].get("memory_path") for mode in MODES},
            "fasta_sha256": shas,
            "sequence_sha256": seqs,
            "payload_sha256": payloads,
            "identical_fasta": len(distinct_fasta) == 1 and len(shas) == 3 and None not in shas.values(),
            "identical_sequence": len(set(seqs.values())) == 1 and None not in seqs.values(),
            "identical_payload": len(set(payloads.values())) == 1 and None not in payloads.values(),
            "transcript_id": {mode: per_mode[mode].get("transcript_id") for mode in MODES},
            "length": {mode: per_mode[mode].get("length") for mode in MODES},
            "segments": {mode: per_mode[mode].get("segments") for mode in MODES},
            "transcript_count": {mode: per_mode[mode].get("transcript_count") for mode in MODES},
            "errors": {mode: per_mode[mode].get("error") for mode in MODES},
        })

    report = {
        "stage": "stage2",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "baseline_commit": "b353a19",
        "genome_id": genome_id(),
        "modes": {
            "default": "PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS unset -> 500000",
            "two-pass": "PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS=0 (always the bounded path)",
            "single-pass": "PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS=100000000",
        },
        "process_isolation": "one bench_large_cds.py process per (gene, mode); no shared state",
        "genes": genes,
        "rows": rows,
        "all_identical": all(row["identical_fasta"] and row["identical_payload"] for row in rows),
        "default_take_two_pass_everywhere": all(
            row["annotation_scans"]["default"] == 2 for row in rows
        ),
        "failed_runs": [item.get("argv") for item in samples if item.get("error")],
        "elapsed_s": round(time.perf_counter() - started, 1),
    }
    out = RAW / "stage2-parity.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"all_identical": report["all_identical"],
                      "default_two_pass": report["default_take_two_pass_everywhere"],
                      "failed_runs": report["failed_runs"],
                      "out": str(out.relative_to(ROOT))}, ensure_ascii=False))
    return 0 if report["all_identical"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
