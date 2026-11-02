#!/usr/bin/env python3
"""Does `memory.reclaim` actually evict the page cache, or does mincore lie?

Compares three signals for the same set of files after a reclaim request:

  1. `mincore` page residency (what `cache_residency.py` reports),
  2. buffered read throughput (RAM would be > 1 GB/s, this disk reads ~210 MB/s),
  3. the same two signals for a control file that was never in the cache.

If (1) says "resident" while (2) says "device speed", mincore is reporting the
mapping rather than the cache and cannot be used to prove eviction.  Nothing
here is product code.
"""
from __future__ import annotations

import json
import mmap
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "docs/optimization/evidence/2026-10-18-slow-disk-cold-cache"))
from cache_residency import residency  # noqa: E402

PAGE = mmap.PAGESIZE


def read_speed(path: Path) -> dict:
    t0 = time.perf_counter()
    total = 0
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1 << 20)
            if not chunk:
                break
            total += len(chunk)
    elapsed = time.perf_counter() - t0
    return {"bytes": total, "ms": round(elapsed * 1000, 3), "MBps": round(total / max(elapsed, 1e-9) / 1e6, 1)}


def residency_of(path: Path) -> float:
    size = path.stat().st_size
    with open(path, "rb") as handle:
        mapping = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_COPY)
    try:
        return residency(mapping, size)["resident_fraction"]
    finally:
        mapping.close()


def main() -> int:
    root = REPO / ".tool-tmp/slowdisk/data/uploads"
    probes = sorted(root.glob("*/*/genome_meta.json"))[:200]
    control = REPO / ".tool-tmp/slowdisk/control/reclaim-control.bin"
    control.parent.mkdir(parents=True, exist_ok=True)
    if not control.exists():
        fd = os.open(control, os.O_CREAT | os.O_WRONLY | os.O_DIRECT, 0o644)
        try:
            os.write(fd, b"\0" * (4 << 20))
        finally:
            os.close(fd)

    def warm_all() -> None:
        for path in probes:
            with open(path, "rb") as handle:
                while handle.read(1 << 20):
                    pass

    cgroup = next(line[3:] for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::"))
    cg = Path("/sys/fs/cgroup") / cgroup.lstrip("/")

    out: dict = {"cgroup": cgroup, "probes": len(probes)}

    warm_all()
    out["warm"] = {"residency": residency_of(probes[0]), "read": read_speed(probes[0]), "control_residency": residency_of(control), "control_read": read_speed(control)}

    issued = refused = 0
    for _ in range(400):
        try:
            with open(cg / "memory.reclaim", "w", encoding="ascii") as handle:
                handle.write(str(8 << 20))
            issued += 1
        except OSError:
            refused += 1
            if issued >= 4:
                break
    out["reclaim"] = {"chunks_issued": issued, "chunks_refused": refused, "memory_current": int((cg / "memory.current").read_text())}

    out["after_reclaim"] = {"residency": residency_of(probes[0]), "read": read_speed(probes[0]), "control_residency": residency_of(control), "control_read": read_speed(control)}

    # Re-read every probe once: if they are genuinely cold this is the device
    # doing the work, and the aggregate throughput shows it.
    t0 = time.perf_counter()
    total = 0
    for path in probes:
        with open(path, "rb") as handle:
            total += len(handle.read())
    elapsed = time.perf_counter() - t0
    out["bulk_reread"] = {"files": len(probes), "bytes": total, "ms": round(elapsed * 1000, 2), "MBps": round(total / max(elapsed, 1e-9) / 1e6, 1)}

    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
