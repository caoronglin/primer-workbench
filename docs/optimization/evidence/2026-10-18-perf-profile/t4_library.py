"""Targets 4-7 — library list, annotation windows, design latency, export.

Writes the synthetic library and annotation fixtures under .tool-tmp/perf-profile/
and measures at service level plus (when a server is running) at HTTP level.

Run:  .venv/bin/python .tool-tmp/perf-profile/t4_library.py
"""
from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

ROOT = C.SCRATCH / "t4"
os.environ["PRIMER_DATA_DIR"] = str(ROOT / "data")

from primer3.web.repositories.upload_repository import UploadRepository  # noqa: E402
from primer3.web.services.genome_service import GenomeService  # noqa: E402
from primer3.web.storage.uploads import UploadStorage  # noqa: E402

SEED = C.SEED
SPECIES = ("E. coli", "S. cerevisiae", "Arabidopsis", "Homo sapiens", "Danio rerio", "Mus musculus")
CHROMS = ("chr1", "chr2", "chr3", "chrX", "chrY", "chrM", "scaffold_1", "scaffold_2", "plasmid_a", "plasmid_b")
REPEATS = 30


def build_library(uploads_dir: Path, size: int) -> list[str]:
    rng = random.Random(SEED)
    storage = UploadStorage(uploads_dir)
    ids = []
    for index in range(size):
        genome_id = f"{index:016x}{rng.randrange(16**48):048x}"
        genome_dir = storage.genome_dir(genome_id)
        genome_dir.mkdir(parents=True, exist_ok=True)
        chrom_count = rng.randrange(1, len(CHROMS) + 1)
        metadata = {
            "genome_id": genome_id,
            "name": f"{rng.choice(SPECIES)} strain {index} ({rng.choice(CHROMS)})",
            "filename": f"assembly_{index}.fa",
            "size_bytes": rng.randrange(2_000_000, 5_000_000_000),
            "indexed_at": f"2026-10-{rng.randrange(1, 28):02d}T{rng.randrange(0, 24):02d}:00:00",
            "seq_count": chrom_count,
            "total_length": rng.randrange(1_000_000, 3_500_000_000),
            "gc_percent": round(rng.uniform(30.0, 55.0), 3),
            "features_count": rng.randrange(0, 250_000),
            "annotation_filenames": {f"annotation_{index}.gff3": {"feature_count": rng.randrange(0, 200_000)}},
            "annotation_feature_counts": {
                "gene": rng.randrange(0, 30_000), "exon": rng.randrange(0, 90_000), "CDS": rng.randrange(0, 40_000)},
            "specificity_indexes": {"blast": "ready", "bowtie": "absent"},
            "status": "indexed",
        }
        (genome_dir / "genome_meta.json").write_text(json.dumps(metadata), encoding="utf-8")
        ids.append(genome_id)
    return ids


def cold(service: GenomeService) -> None:
    with service._meta_lock:
        service._list_cache = None
        service._genome_meta.clear()
        service._genome_meta_versions.clear()


def measure_library(size: int) -> dict:
    uploads = ROOT / "library" / f"{size}" / "uploads"
    if not (uploads / "meta.json").exists() and not any(uploads.glob("*/*/genome_meta.json")):
        shutil.rmtree(uploads, ignore_errors=True)
        build_library(uploads, size)
    storage = UploadStorage(uploads)
    service = GenomeService(upload_repo=UploadRepository(storage))

    service.list_genomes()  # untimed warm-up: directory scan + first metadata read

    cold_ms, hot_ms, payload_bytes = [], [], 0
    io0 = C.proc_io()
    for _ in range(REPEATS):
        cold(service)
        t0 = time.perf_counter()
        genomes = service.list_genomes()
        cold_ms.append((time.perf_counter() - t0) * 1000)
        payload_bytes = len(json.dumps({"genomes": genomes}).encode("utf-8"))
    cold_io = C.io_delta(io0, C.proc_io())

    io1 = C.proc_io()
    for _ in range(REPEATS):
        t0 = time.perf_counter()
        service.list_genomes()
        hot_ms.append((time.perf_counter() - t0) * 1000)
    hot_io = C.io_delta(io1, C.proc_io())

    # A genuinely cold process (fresh import, empty caches) pays this once per start.
    first = {}
    proc = subprocess.run([sys.executable, "-c", COLD_FIRST, str(uploads)], capture_output=True, text=True)
    if proc.returncode == 0 and proc.stdout.strip():
        first = json.loads(proc.stdout.strip().splitlines()[-1])

    return {
        "rows": size,
        "metadata_bytes_on_disk": sum(p.stat().st_size for p in uploads.glob("*/*/genome_meta.json")),
        "payload_bytes": payload_bytes,
        "bytes_per_row": round(payload_bytes / size, 1),
        "cold_cache_p50_p95_ms": C.summarize(cold_ms),
        "hot_cache_p50_p95_ms": C.summarize(hot_ms),
        "cold_cache_rchar_bytes": cold_io["rchar"],
        "cold_cache_syscr": cold_io["syscr"],
        "hot_cache_rchar_bytes": hot_io["rchar"],
        "fresh_process_first_call_ms": first,
        "repeats": REPEATS,
    }


COLD_FIRST = r'''
import json, sys, time
sys.path.insert(0, {repo!r})
from pathlib import Path
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage
root = Path(sys.argv[1])
service = GenomeService(upload_repo=UploadRepository(UploadStorage(root)))
t0 = time.perf_counter()
rows = service.list_genomes()
first = (time.perf_counter() - t0) * 1000
t0 = time.perf_counter()
service.list_genomes()
second = (time.perf_counter() - t0) * 1000
print(json.dumps({{"rows": len(rows), "first_ms": first, "second_ms": second}}))
'''.format(repo=str(REPO))


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    results = {}
    for size in (1_000, 10_000):
        results[str(size)] = measure_library(size)
        r = results[str(size)]
        print(f"[library {size}] cold P50 {r['cold_cache_p50_p95_ms']['p50']} ms / "
              f"P95 {r['cold_cache_p50_p95_ms']['p95']} ms | hot P50 {r['hot_cache_p50_p95_ms']['p50']} ms | "
              f"payload {r['payload_bytes']/2**20:.2f} MiB")
    C.save("t4_library", {"target": "4_genome_library_list", "synthetic": True,
                         "seed": SEED, "repeats": REPEATS, "levels": results})


if __name__ == "__main__":
    main()
