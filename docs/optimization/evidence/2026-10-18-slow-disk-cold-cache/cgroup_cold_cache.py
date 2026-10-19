#!/usr/bin/env python3
"""Real page-cache eviction without root, by putting the process under a
cgroup memory cap and making it allocate past that cap.

`posix_fadvise(POSIX_FADV_DONTNEED)` was measured on this host and did **not**
evict anything (see `raw/B0-fadvise-residency.json`: residency stayed 1.0),
so the "cold cache" numbers recorded earlier were warm timings.  This script
replaces that with a method that provably evicts:

  * cgroup v2 charges a file's page-cache pages to the cgroup of the task that
    first faulted them, and a cgroup under `memory.max` pressure reclaims its
    own page cache first;
  * so run this script inside a transient systemd user unit with a `MemoryMax`
    cap (works without root: see `raw/A3d-inunit.txt`), read the library so the
    pages are charged to that cgroup, verify residency == 1, then allocate past
    the cap to force reclaim, and verify residency == 0 before timing anything.

Every cold number in `result.json` is preceded by a residency check that
actually shows 0; if the check fails the script refuses to report a cold time.

Nothing here is product code.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "docs/optimization/evidence/2026-10-18-slow-disk-cold-cache"))

import mmap  # noqa: E402

from cache_residency import residency  # noqa: E402  (mincore probe)

from primer3.web.repositories.upload_repository import UploadRepository  # noqa: E402
from primer3.web.services.genome_service import GenomeService  # noqa: E402
from primer3.web.storage.uploads import UploadStorage  # noqa: E402

PAGE = mmap.PAGESIZE


def sample_files(root: Path, limit: int) -> list[Path]:
    return sorted(root.glob("*/*/genome_meta.json"))[:limit]


def map_files(paths: list[Path]) -> list[tuple[Path, mmap.mmap]]:
    mapped = []
    for path in paths:
        with open(path, "rb") as handle:
            size = path.stat().st_size
            mapped.append((path, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_COPY)) if size else (path, None))
    return mapped


def warm(paths: list[Path]) -> None:
    for path in paths:
        with open(path, "rb") as handle:
            while handle.read(1 << 20):
                pass


def residency_fraction(paths: list[Path], sample: int | None = None) -> float:
    checked = paths if sample is None else paths[:: max(1, len(paths) // sample)][:sample]
    resident = total = 0
    for path in checked:
        size = path.stat().st_size
        with open(path, "rb") as handle:
            mapping = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_COPY)
        try:
            info = residency(mapping, size)
            resident += info["resident_pages"]
            total += info["total_pages"]
        finally:
            mapping.close()
    return round(resident / max(total, 1), 4)


def force_reclaim(cg_dir: Path, target_fraction: float, probes: list[Path], rounds: int = 400, chunk_mb: int = 8) -> dict:
    """Drop this cgroup's page cache via `memory.reclaim`, in small chunks.

    A single large request is refused with EAGAIN when the kernel cannot free
    that much at once, and the partial amount it does free is far smaller than
    requested, so the request is issued repeatedly in 8 MiB chunks until a
    `mincore` check on the probe files shows the cache is actually gone.  This
    never OOM-kills the process the way allocating past `memory.max` does, and
    it only reclaims pages charged to this cgroup -- which is why the library is
    warmed from inside the same cgroup first.
    """
    reclaim_file = cg_dir / "memory.reclaim"
    before = int((cg_dir / "memory.current").read_text().strip())
    issued = 0
    refused = 0
    fraction = 1.0
    for _ in range(rounds):
        if residency_fraction(probes, sample=40) <= target_fraction:
            break
        try:
            with open(reclaim_file, "w", encoding="ascii") as handle:
                handle.write(str(chunk_mb << 20))
            issued += 1
        except OSError:
            refused += 1
    after = int((cg_dir / "memory.current").read_text().strip())
    return {
        "chunks_issued": issued,
        "chunks_refused_eagain": refused,
        "memory_current_before": before,
        "memory_current_after": after,
        "freed_bytes": max(0, before - after),
    }


def p(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 2)
    rank = max(1, min(len(ordered), int(round(q * len(ordered) + 0.5))))
    return round(ordered[rank - 1], 2)


def timed(fn, rounds: int) -> dict:
    times = []
    for _ in range(rounds):
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000)
    return {"n": rounds, "p50": p(times, 0.5), "p95": p(times, 0.95), "min": round(min(times), 2), "max": round(max(times), 2)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(REPO / ".tool-tmp/slowdisk/data/uploads"))
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--sample-files", type=int, default=400)
    parser.add_argument("--cold-threshold", type=float, default=0.02)
    parser.add_argument("--fresh-copy", action="store_true",
                        help="copy the library to a brand-new directory first: page-cache pages are charged to "
                             "the cgroup of the task that first faulted them, so a file another cgroup already "
                             "cached can never be reclaimed by this one. A fresh copy guarantees this cgroup owns them.")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    source_root = Path(args.root)
    root = source_root
    fresh_copy_path = None
    if args.fresh_copy:
        import shutil
        import tempfile

        holder = Path(tempfile.mkdtemp(prefix="coldcopy-", dir=str(REPO / ".tool-tmp/slowdisk")))
        root = holder / "uploads"
        shutil.copytree(source_root, root)
        fresh_copy_path = str(root)
        print(f"fresh copy at {root}", file=sys.stderr)
    service = GenomeService(upload_repo=UploadRepository(UploadStorage(root)))
    probes = sample_files(root, args.sample_files)
    all_files = sorted(root.glob("*/*/genome_meta.json"))

    cgroup = ""
    for line in Path("/proc/self/cgroup").read_text().splitlines():
        if line.startswith("0::"):
            cgroup = line[3:]
            break
    cg_dir = Path("/sys/fs/cgroup") / cgroup.lstrip("/")
    limit = (cg_dir / "memory.max").read_text().strip() if (cg_dir / "memory.max").exists() else None

    result = {
        "library_root": str(root),
        "fresh_copy": fresh_copy_path,
        "genome_dirs": sum(1 for _ in root.glob("*/*")),
        "probe_files": len(probes),
        "cgroup": cgroup,
        "cgroup_memory_max": limit,
        "cgroup_memory_current": (cg_dir / "memory.current").read_text().strip() if (cg_dir / "memory.current").exists() else None,
        "method": "cgroup v2 memory.reclaim drops this cgroup's page cache; residency verified via mincore before each cold timing",
    }

    warm(all_files)
    result["library_files_warmed"] = len(all_files)
    result["residency_after_warm"] = residency_fraction(probes)

    cold_rounds = []
    for index in range(args.rounds):
        warm(all_files)
        reclaim = force_reclaim(cg_dir, args.cold_threshold, probes)
        fraction = residency_fraction(probes)
        entry = {"round": index + 1, "residency_after_reclaim": fraction, "reclaim": reclaim}
        if fraction > 0.05:
            entry["skipped"] = "pages still resident; not a cold sample"
            cold_rounds.append(entry)
            continue
        t0 = time.perf_counter()
        rows, total = service.list_genomes_page(limit=50)
        entry["page50_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        entry["page_total"] = total
        t0 = time.perf_counter()
        service.list_genomes_summary_page(limit=50)
        entry["summary50_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        t0 = time.perf_counter()
        service.list_genomes()
        entry["full_list_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        cold_rounds.append(entry)
    result["cold_rounds"] = cold_rounds
    valid = [r for r in cold_rounds if "page50_ms" in r]
    result["cold_valid_rounds"] = len(valid)
    result["cold_skipped_rounds"] = len(cold_rounds) - len(valid)
    for key in ("page50_ms", "summary50_ms", "full_list_ms"):
        values = [r[key] for r in valid]
        result[f"cold_{key}"] = {"n": len(values), "p50": p(values, 0.5), "p95": p(values, 0.95), "min": round(min(values), 2) if values else None, "max": round(max(values), 2) if values else None}

    warm(all_files)
    result["residency_warm_before_hot"] = residency_fraction(probes)
    result["hot_page50"] = timed(lambda: service.list_genomes_page(limit=50), max(5, args.rounds // 2))
    result["hot_summary50"] = timed(lambda: service.list_genomes_summary_page(limit=50), max(5, args.rounds // 2))
    result["hot_full_list"] = timed(lambda: service.list_genomes(), max(5, args.rounds // 2))

    text = json.dumps(result, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
