"""Target 2b — trustworthy peak-RSS control for index_fasta.

`subprocess` + getrusage is unusable here: a spawned child's ru_maxrss/ru_utime
already include the parent's accumulated usage on this host (an import-only
child reports ~116 MB and ~7.5 s CPU before doing any work).  This script
therefore measures /proc/self/status VmRSS and VmHWM inside a fresh process that
never generates data, so the import baseline and the index-time high-water mark
are directly comparable.

Run:  .venv/bin/python .tool-tmp/perf-profile/t2b_rss.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
os.environ["PRIMER_DATA_DIR"] = str(C.SCRATCH / "t2" / "data")

from primer3.web.genome.fasta_stream import index_fasta  # noqa: E402


def vm(field: str) -> int:
    with open("/proc/self/status") as fh:
        for line in fh:
            if line.startswith(field):
                return int(line.split()[1]) * 1024
    return 0


def main() -> None:
    out: dict = {"target": "2b_index_peak_rss", "synthetic": True, "note": "VmRSS/VmHWM inside a fresh process that only imports and indexes",
                 "variants": {}}
    out["import_baseline"] = {"vmrss_bytes": vm("VmRSS:"), "vmhwm_bytes": vm("VmHWM:")}

    for label, name in (("wrapped_60col", "t2_wrapped.fa"), ("single_line", "t2_single.fa")):
        path = C.SCRATCH / "t2" / name
        if not path.exists():
            continue
        before = {"vmrss": vm("VmRSS:"), "vmhwm": vm("VmHWM:")}
        t0 = time.perf_counter()
        index = index_fasta(path)
        wall = time.perf_counter() - t0
        after = {"vmrss": vm("VmRSS:"), "vmhwm": vm("VmHWM:")}
        out["variants"][label] = {
            "file_bytes": path.stat().st_size,
            "wall_s": round(wall, 4),
            "vmrss_before": before["vmrss"], "vmrss_after": after["vmrss"],
            "vmhwm_before": before["vmhwm"], "vmhwm_after": after["vmhwm"],
            "rss_growth_bytes": after["vmrss"] - before["vmrss"],
            "hwm_growth_bytes": after["vmhwm"] - before["vmhwm"],
            "sequences": index.sequence_count,
        }
        v = out["variants"][label]
        print(f"[{label}] wall {wall:.3f}s  rss {before['vmrss']/2**20:.1f} -> {after['vmrss']/2**20:.1f} MiB "
              f"| hwm {before['vmhwm']/2**20:.1f} -> {after['vmhwm']/2**20:.1f} MiB")

    C.save("t2b_index_rss", out)


if __name__ == "__main__":
    main()
