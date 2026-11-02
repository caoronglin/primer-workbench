"""Stage 5: boundary behaviour of the two-pass decision.

Every case runs against a *copy* of the generated store — the original under
``.tool-tmp/large-cds/data`` is never modified. Copies are hard-linked
(``cp -al``) so the multi-hundred-megabyte partitions are shared; only the small
metadata files are replaced with real ones.

Cases
  A ``threshold_equal``          published CDS rows == budget -> single pass
  B ``threshold_one_below``      published CDS rows == budget + 1 -> two-pass
  C ``manifest_without_counts``  manifest has no ``type_counts``, the published
                                 ``type_histogram.json`` sidecar is there ->
                                 estimate comes from the histogram -> two-pass
  D ``no_published_counts``      neither ``type_counts`` nor a histogram sidecar ->
                                 no estimate -> conservative single pass
  E ``budget_zero_no_counts``    same store as D with budget 0 -> two-pass

Writes ``raw/stage5-boundaries.json``.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RAW = HERE / "raw"
SCRATCH = ROOT / ".tool-tmp" / "large-cds"
BOUNDARY = SCRATCH / "boundary"
sys.path.insert(0, str(HERE))

from bench_driver import run_sample  # noqa: E402

SOURCE_DATA = SCRATCH / "data"
GENE = "SYNPROBE03"


def _hex_id(label: str) -> str:
    return hashlib.sha256(f"large-cds-boundary:{label}".encode()).hexdigest()


def clone_store(label: str, genome_id: str) -> tuple[Path, str]:
    """Hard-link the source store into ``BOUNDARY/<label>/data/uploads/..``."""
    variant_id = _hex_id(label)
    uploads = BOUNDARY / label / "data" / "uploads" / variant_id[:2]
    uploads.mkdir(parents=True, exist_ok=True)
    target = uploads / variant_id
    if target.exists():
        shutil.rmtree(target)
    source = SOURCE_DATA / "uploads" / genome_id[:2] / genome_id
    subprocess.run(["cp", "-al", str(source), str(target)], check=True)
    # The lock file must not be shared with the live store.
    for stale in (".annotation-write.lock",):
        link = target / stale
        if link.is_symlink() or link.exists():
            link.unlink()
    return BOUNDARY / label / "data", variant_id


def strip_type_counts(genome_dir: Path) -> dict:
    """Replace manifest.json with one that no longer publishes ``type_counts``."""
    manifest_path = genome_dir / "gff_features_by_seqid" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    removed = manifest.pop("type_counts", None)
    manifest_path.unlink()  # break the hard link before rewriting
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "manifest_has_type_counts": "type_counts" in manifest,
        "removed_cds_rows": sum(
            count for per_seqid in (removed or {}).values()
            for name, count in per_seqid.items() if name.lower() == "cds"
        ),
    }


def drop_histogram(genome_dir: Path) -> dict:
    histogram_path = genome_dir / "gff_features_by_seqid" / "type_histogram.json"
    existed = histogram_path.exists()
    if existed:
        histogram_path.unlink()
    return {"type_histogram_present": existed}


def store_state(genome_dir: Path) -> dict:
    partition_dir = genome_dir / "gff_features_by_seqid"
    manifest_path = partition_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    histogram_path = partition_dir / "type_histogram.json"
    histogram = json.loads(histogram_path.read_text(encoding="utf-8")) if histogram_path.exists() else None
    return {
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "manifest_has_type_counts": bool(manifest.get("type_counts")),
        "manifest_feature_count": manifest.get("feature_count"),
        "type_histogram_present": histogram is not None,
        "type_histogram_complete": (histogram or {}).get("complete"),
        "type_histogram_cds_rows": ((histogram or {}).get("types") or {}).get("CDS"),
        "partition_files": len(manifest.get("seqids") or {}),
    }


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    stage1 = json.loads((RAW / "stage1-library.json").read_text(encoding="utf-8"))
    genome_id = stage1["genome_id"]
    cds_rows = stage1["cds_rows"]
    source_genome_dir = SOURCE_DATA / "uploads" / genome_id[:2] / genome_id
    source_state = store_state(source_genome_dir)

    cases: list[dict] = []

    def run_case(name: str, budget: object, data_dir: Path, genome: str,
                 mutations: list[str], expect: str, note: str) -> None:
        sample = run_sample(mode=None, budget=budget, gene=GENE, data_dir=str(data_dir),
                            genome_id=genome, label=name)
        cases.append({
            "case": name,
            "note": note,
            "expected": expect,
            "budget_env": None if budget is None else str(budget),
            "store_mutations": mutations,
            "data_dir": str(data_dir.relative_to(ROOT)),
            "genome_id": genome,
            "store_state": store_state(data_dir / "uploads" / genome[:2] / genome),
            "observed": {
                "annotation_scans": sample.get("annotation_scans"),
                "memory_path": sample.get("memory_path"),
                "elapsed_s": sample.get("elapsed_s"),
                "peak_rss_mb": sample.get("peak_rss_mb"),
                "fasta_sha256": sample.get("fasta_sha256"),
                "sequence_sha256": sample.get("sequence_sha256"),
                "error": sample.get("error"),
            },
            "matches_expectation": (
                sample.get("error") is None
                and sample.get("annotation_scans") == (2 if expect == "two_pass" else 1)
            ),
            "raw": sample,
        })
        print(json.dumps({"case": name, "expect": expect, "budget": budget,
                          "scans": sample.get("annotation_scans"),
                          "path": sample.get("memory_path"),
                          "error": sample.get("error")}, ensure_ascii=False), flush=True)

    # A: rows exactly equal to the budget. The rule is a strict ``>``, so the
    # single pass is kept -- the threshold is inclusive.
    data_dir, variant = clone_store("threshold_equal", genome_id)
    run_case("threshold_equal", cds_rows, data_dir, variant, ["none (verbatim hard-link copy)"],
             "single_pass",
             f"budget == published CDS rows ({cds_rows}); two-pass requires strictly greater")

    # B: one row under the budget flips the decision. (A budget *above* the
    # published count cannot: `rows > budget` is false for every budget >= rows.)
    data_dir, variant = clone_store("threshold_one_below", genome_id)
    run_case("threshold_one_below", cds_rows - 1, data_dir, variant, ["none (verbatim hard-link copy)"],
             "two_pass", f"budget == published CDS rows - 1 ({cds_rows - 1})")

    # C: legacy manifest without type_counts, histogram sidecar still published.
    data_dir, variant = clone_store("manifest_without_counts", genome_id)
    genome_dir = data_dir / "uploads" / variant[:2] / variant
    strip_type_counts(genome_dir)
    run_case("manifest_without_counts", None, data_dir, variant,
             ["manifest.json: type_counts removed"], "two_pass",
             "estimate falls back to gff_features_by_seqid/type_histogram.json")

    # D: neither estimate source is available.
    data_dir, variant = clone_store("no_published_counts", genome_id)
    genome_dir = data_dir / "uploads" / variant[:2] / variant
    strip_type_counts(genome_dir)
    drop_histogram(genome_dir)
    run_case("no_published_counts", None, data_dir, variant,
             ["manifest.json: type_counts removed", "type_histogram.json: deleted"],
             "single_pass", "no published counts -> conservative single pass")

    # E: same store as D, but budget 0 short-circuits the estimate entirely.
    data_dir, variant = clone_store("budget_zero_no_counts", genome_id)
    genome_dir = data_dir / "uploads" / variant[:2] / variant
    strip_type_counts(genome_dir)
    drop_histogram(genome_dir)
    run_case("budget_zero_no_counts", 0, data_dir, variant,
             ["manifest.json: type_counts removed", "type_histogram.json: deleted"],
             "two_pass", "budget 0 is an explicit switch and needs no estimate")

    # F: control — the untouched source store under the default budget. Its
    # sequence SHA-256 is what every mutated copy has to reproduce.
    run_case("source_store_control", None, SOURCE_DATA, genome_id,
             ["none (the untouched source store)"], "two_pass",
             "control: default budget on the original store")

    control_sequence = next(case["observed"]["sequence_sha256"] for case in cases
                            if case["case"] == "source_store_control")
    report = {
        "stage": "stage5",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "baseline_commit": "b353a19",
        "gene": GENE,
        "published_cds_rows": cds_rows,
        "default_budget": 500000,
        "decision_rule": (
            "budget == 0 -> two-pass; no estimate -> single-pass; otherwise "
            "two-pass iff estimated CDS rows > budget (strict)"
        ),
        "source_store": {
            "data_dir": str(SOURCE_DATA.relative_to(ROOT)),
            "genome_id": genome_id,
            "state": source_state,
            "unmodified_after_run": store_state(source_genome_dir) == source_state,
        },
        "copy_method": "cp -al (hard links); metadata files replaced with real files",
        "sequence_sha256_of_source_store": control_sequence,
        "cases": cases,
        "all_match_expectation": all(case["matches_expectation"] for case in cases),
        "cases_failed": [case["case"] for case in cases if not case["matches_expectation"]],
        # The FASTA *header* carries genome_id, so only the bare sequence is
        # comparable across a copy and the original.
        "sequence_identical_to_source": all(
            case["observed"]["sequence_sha256"] == control_sequence for case in cases
        ),
    }
    out = RAW / "stage5-boundaries.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"all_match_expectation": report["all_match_expectation"],
                      "cases_failed": report["cases_failed"],
                      "source_unmodified": report["source_store"]["unmodified_after_run"],
                      "sequence_identical_to_source": report["sequence_identical_to_source"],
                      "out": str(out.relative_to(ROOT))}, ensure_ascii=False))
    return 0 if report["all_match_expectation"] and report["sequence_identical_to_source"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
