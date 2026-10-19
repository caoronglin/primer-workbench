"""Stage 1: fingerprint the generated large-CDS library.

Reads the *store* (partition manifest, type histogram, partition files) and the
source GFF3, and writes ``raw/stage1-library.json``: CDS row count, per-type
counts, partition count, bytes, manifest sha256 and a type-histogram summary.
Nothing here touches product code; it only reports what is on disk.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SCRATCH = ROOT / ".tool-tmp" / "large-cds"
DATA_DIR = SCRATCH / "data"
RAW = HERE / "raw"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def gff_structure(gff_path: Path) -> dict:
    """Strand / phase / transcript multiplicity straight out of the GFF3."""
    types: Counter[str] = Counter()
    strands: Counter[str] = Counter()
    phases: Counter[str] = Counter()
    seqids: Counter[str] = Counter()
    tx_per_gene: Counter[str] = Counter()
    rows = 0
    with gff_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 9:
                continue
            rows += 1
            kind = parts[2]
            types[kind] += 1
            strands[parts[6]] += 1
            seqids[parts[0]] += 1
            if kind == "CDS":
                phases[parts[7]] += 1
            elif kind == "gene":
                tx_per_gene[parts[8].split(";", 1)[0].removeprefix("ID=")] = 0
            elif kind == "mRNA":
                parent = next((item.removeprefix("Parent=") for item in parts[8].split(";")
                               if item.startswith("Parent=")), None)
                if parent is not None and parent in tx_per_gene:
                    tx_per_gene[parent] += 1
    histogram: Counter[int] = Counter(tx_per_gene.values())
    return {
        "gff3_rows": rows,
        "row_types": dict(sorted(types.items())),
        "strands": dict(strands.items()),
        "cds_phase_values": dict(sorted(phases.items())),
        "seqids": dict(sorted(seqids.items())),
        "genes": len(tx_per_gene),
        "genes_by_transcript_count": {str(count): histogram[count] for count in sorted(histogram)},
        "genes_with_multiple_transcripts": sum(value for count, value in histogram.items() if count > 1),
    }


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    fingerprint = json.loads((SCRATCH / "library_fingerprint.json").read_text(encoding="utf-8"))
    genome_dir = Path(fingerprint["genome_dir"])
    partition_dir = genome_dir / "gff_features_by_seqid"
    manifest_path = partition_dir / "manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    histogram_path = partition_dir / "type_histogram.json"
    histogram = json.loads(histogram_path.read_text(encoding="utf-8"))

    type_counts = manifest.get("type_counts") or {}
    flat: Counter[str] = Counter()
    for per_seqid in type_counts.values():
        for feature_type, count in per_seqid.items():
            flat[feature_type] += count
    cds_rows = sum(count for name, count in flat.items() if name.lower() == "cds")

    partitions = manifest.get("seqids") or {}
    partition_bytes = sum(
        (partition_dir / str(entry["file"])).stat().st_size for entry in partitions.values()
    )
    store_bytes = sum(item.stat().st_size for item in genome_dir.rglob("*") if item.is_file())

    structure = gff_structure(Path(fingerprint["gff3"]["path"]))

    report = {
        "stage": "stage1",
        "generated_at": fingerprint["generated_at"],
        "baseline_commit": fingerprint["baseline_commit"],
        "seed": fingerprint["seed"],
        "data_root": str(DATA_DIR),
        "uploads_layout": str(Path(DATA_DIR / "uploads").relative_to(ROOT)),
        "genome_id": fingerprint["genome_id"],
        "genome_dir": str(genome_dir.relative_to(ROOT)),
        "synthetic": True,
        "nature": (
            "结构真实、数据合成：GFF3 的行类型/坐标/phase/链向/Parent 关系按 B73 形态生成，"
            "序列与基因模型来自固定 seed 的 PRNG，不是任何真实生物注释库。"
        ),
        "cds_rows": cds_rows,
        "cds_rows_source": "gff_features_by_seqid/manifest.json type_counts (per-seqid, summed)",
        "cds_rows_gff3": structure["row_types"].get("CDS"),
        "cds_rows_type_histogram": (histogram.get("types") or {}).get("CDS"),
        "cds_rows_agree": len({cds_rows, structure["row_types"].get("CDS"),
                               (histogram.get("types") or {}).get("CDS")}) == 1,
        "feature_count": manifest.get("feature_count"),
        "partition_count": len(partitions),
        "partition_rows": {seqid: entry["count"] for seqid, entry in sorted(partitions.items())},
        "partitions": {seqid: entry["file"] for seqid, entry in sorted(partitions.items())},
        "manifest": {
            "path": str(manifest_path.relative_to(ROOT)),
            "sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "bytes": len(manifest_bytes),
            "version": manifest.get("version"),
            "generation": manifest.get("generation"),
            "has_type_counts": bool(type_counts),
            "type_counts_flat": dict(sorted(flat.items())),
        },
        "type_histogram": {
            "path": str(histogram_path.relative_to(ROOT)),
            "sha256": _sha256_file(histogram_path),
            "complete": histogram.get("complete"),
            "types": histogram.get("types"),
            "per_seqid_type_counts": histogram.get("type_counts"),
        },
        "bytes": {
            "manifest": len(manifest_bytes),
            "type_histogram": histogram_path.stat().st_size,
            "partition_files": partition_bytes,
            "genome_dir_total": store_bytes,
            "gff3_source": fingerprint["gff3"]["bytes"],
            "fasta_source": fingerprint["fasta"]["bytes"],
            "sequence_bases": sum(fingerprint["seqid_lengths"].values()),
        },
        "gff3": {
            "sha256": fingerprint["gff3"]["sha256"],
            "path": str(Path(fingerprint["gff3"]["path"]).relative_to(ROOT)),
            **structure,
        },
        "fasta": {
            "sha256": fingerprint["fasta"]["sha256"],
            "path": str(Path(fingerprint["fasta"]["path"]).relative_to(ROOT)),
            "seqid_lengths": fingerprint["seqid_lengths"],
        },
        "seqid_shares": {
            seqid: round(length / sum(fingerprint["seqid_lengths"].values()), 4)
            for seqid, length in sorted(fingerprint["seqid_lengths"].items())
        },
        "probe_genes": fingerprint["probe_genes"],
        "generation_elapsed_s": fingerprint["elapsed_s"],
        "tool": {
            "python": sys.version.split()[0],
            "generator_sha256": _sha256_file(HERE / "generate_large_cds_library.py"),
            "uname": subprocess.run(["uname", "-r"], capture_output=True, text=True).stdout.strip(),
        },
    }
    out = RAW / "stage1-library.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "cds_rows": cds_rows,
        "cds_rows_agree": report["cds_rows_agree"],
        "feature_count": report["feature_count"],
        "partitions": report["partition_count"],
        "genome_dir_total_bytes": store_bytes,
        "out": str(out.relative_to(ROOT)),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
