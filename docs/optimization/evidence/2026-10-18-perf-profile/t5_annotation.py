"""Target 5 — annotation / feature window queries at 10k and 50k features.

Mirrors tests/benchmark/test_s2_annotation_perf.py patterns (same synthetic
feature shape, same partition build) and adds payload bytes.

Run:  .venv/bin/python .tool-tmp/perf-profile/t5_annotation.py
"""
from __future__ import annotations

import gc
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

ROOT = C.SCRATCH / "t5"
os.environ["PRIMER_DATA_DIR"] = str(ROOT / "data")

from primer3.web.genome.feature_store import (  # noqa: E402
    build_feature_partitions_from_json,
    load_feature_partition,
)
from primer3.web.repositories.upload_repository import UploadRepository  # noqa: E402
from primer3.web.services.genome_service import GenomeService  # noqa: E402
from primer3.web.storage.uploads import UploadStorage  # noqa: E402

REPEATS = 30
GENOME_ID = "a" * 64


def synthetic_features(seqid: str, count: int, start: int = 1, length: int = 200) -> list[dict]:
    return [
        {
            "feature_id": f"gene-{seqid}-{i:06d}", "seqid": seqid, "source": "synthetic",
            "type": "gene" if i % 3 == 0 else "mRNA" if i % 3 == 1 else "CDS",
            "start": start + i * length, "end": start + i * length + length - 1,
            "strand": "+" if i % 2 == 0 else "-",
            "attributes": {"ID": f"gene-{seqid}-{i:06d}", "Name": f"Synthetic gene {i} on {seqid}",
                           "biotype": "protein_coding"},
        }
        for i in range(count)
    ]


def setup(count: int, feature_length: int = 200) -> tuple[Path, Path]:
    uploads = ROOT / f"n{count}-len{feature_length}" / "uploads"
    if (uploads / GENOME_ID[:2] / GENOME_ID / "genome_meta.json").exists():
        return uploads, uploads / GENOME_ID[:2] / GENOME_ID
    shutil.rmtree(uploads, ignore_errors=True)
    genome_dir = uploads / GENOME_ID[:2] / GENOME_ID
    genome_dir.mkdir(parents=True, exist_ok=True)
    features = synthetic_features("chr1", count, length=feature_length)
    source = genome_dir / "gff_features.json"
    with source.open("w", encoding="utf-8") as fh:
        json.dump({"features": features}, fh)
    build_feature_partitions_from_json(genome_dir / "gff_features_by_seqid", source)
    (genome_dir / "genome_meta.json").write_text(json.dumps({
        "genome_id": GENOME_ID, "name": "Perf genome", "fasta_sha256": "a" * 64,
        "length": 100_000_000, "seqids": ["chr1"],
    }), encoding="utf-8")
    return uploads, genome_dir


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    out: dict = {
        "target": "5_annotation_window_queries", "synthetic": True, "repeats": REPEATS,
        "cache_note": "warm: fixture files were written in this process; OS page cache NOT dropped",
        "levels": {},
    }

    for count in (10_000, 50_000):
        uploads, genome_dir = setup(count)
        partition_dir = genome_dir / "gff_features_by_seqid"
        partition_bytes = sum(p.stat().st_size for p in partition_dir.glob("*.json"))

        storage = UploadStorage(uploads)
        service = GenomeService(upload_repo=UploadRepository(storage))

        gc.collect()
        io0 = C.proc_io()
        t0 = time.perf_counter()
        first = service.get_features(GENOME_ID, seqid="chr1", offset=0, limit=50, annotation_track="reference")
        miss_ms = (time.perf_counter() - t0) * 1000
        miss_io = C.io_delta(io0, C.proc_io())

        page_ms, page_bytes = [], 0
        for _ in range(REPEATS):
            t0 = time.perf_counter()
            result = service.get_features(GENOME_ID, seqid="chr1", offset=0, limit=50, annotation_track="reference")
            page_ms.append((time.perf_counter() - t0) * 1000)
            page_bytes = len(json.dumps(result).encode("utf-8"))

        windows = {}
        for window_kb in (10, 50):
            win_ms, win_bytes = [], 0
            for _ in range(REPEATS):
                t0 = time.perf_counter()
                result = service.get_features(
                    GENOME_ID, seqid="chr1", region_start=1, region_end=window_kb * 1000,
                    offset=0, limit=500, annotation_track="reference")
                win_ms.append((time.perf_counter() - t0) * 1000)
                win_bytes = len(json.dumps(result).encode("utf-8"))
            windows[f"{window_kb}kb"] = {
                "latency_ms": C.summarize(win_ms), "payload_bytes": win_bytes,
                "features_returned": result.get("total"),
            }

        gc.collect()
        t0 = time.perf_counter()
        loaded = load_feature_partition(partition_dir, "chr1")
        partition_load_ms = (time.perf_counter() - t0) * 1000

        out["levels"][str(count)] = {
            "features": count,
            "partition_bytes_on_disk": partition_bytes,
            "service_cache_miss_ms": round(miss_ms, 2),
            "service_cache_miss_rchar_bytes": miss_io["rchar"],
            "page_50_features": {"latency_ms": C.summarize(page_ms), "payload_bytes": page_bytes,
                                 "total_features": first.get("total")},
            "windows": windows,
            "direct_partition_load_ms": round(partition_load_ms, 2),
            "partition_feature_count": len(loaded),
        }
        r = out["levels"][str(count)]
        print(f"[n={count}] miss {miss_ms:.1f} ms | page P50 {r['page_50_features']['latency_ms']['p50']} ms "
              f"| 50kb P50 {windows['50kb']['latency_ms']['p50']} ms | partition {partition_load_ms:.1f} ms")

    C.save("t5_annotation", out)


if __name__ == "__main__":
    main()
