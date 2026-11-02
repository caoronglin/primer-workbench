"""Target 2 — FASTA index build (index_fasta as-is) on wrapped and single-line 128 MiB.

Reports wall, CPU, peak RSS (VmHWM of a child process) and the read() I/O floor
so the "I/O vs Python" split is evidence-based rather than assumed.

Run:  .venv/bin/python .tool-tmp/perf-profile/t2_index.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
os.environ["PRIMER_DATA_DIR"] = str(C.SCRATCH / "t2" / "data")

from primer3.web.genome.fasta_stream import index_fasta, load_index, save_index  # noqa: E402

BASES = 128 * 1024 * 1024
WORK = Path(__file__).resolve().parent / "results"


CHILD = r'''
import json, os, resource, sys, time
sys.path.insert(0, {repo!r})
os.environ["PRIMER_DATA_DIR"] = {data!r}
from primer3.web.genome.fasta_stream import index_fasta
path = sys.argv[1]
t0, c0 = time.perf_counter(), time.process_time()
index = index_fasta(__import__("pathlib").Path(path))
wall, cpu = time.perf_counter() - t0, time.process_time() - c0
usage = resource.getrusage(resource.RUSAGE_SELF)
print(json.dumps({{
    "wall_s": wall, "cpu_s": cpu,
    "user_s": usage.ru_utime, "sys_s": usage.ru_stime,
    "maxrss_bytes": usage.ru_maxrss * 1024,
    "sequences": index.sequence_count, "total_length": index.total_length,
    "line_width": next(iter(index.entries.values())).line_width,
}}))
'''


def ensure(path: Path, width: int) -> Path:
    if not path.exists() or path.stat().st_size < BASES:
        if width:
            C.write_wrapped_fasta(path, BASES, seqid="chr1", width=width)
        else:
            C.write_single_line_fasta(path, BASES, seqid="chr1")
    return path


def read_floor(path: Path, chunk: int = 1 << 20) -> list[float]:
    samples = []
    for _ in range(5):
        t0 = time.perf_counter()
        with open(path, "rb") as fh:
            while fh.read(chunk):
                pass
        samples.append((time.perf_counter() - t0) * 1000)
    return samples


def main() -> None:
    data = C.SCRATCH / "t2" / "data"
    data.mkdir(parents=True, exist_ok=True)
    variants = {"wrapped_60col": ("t2_wrapped.fa", 60), "single_line": ("t2_single.fa", 0)}
    out: dict = {"target": "2_fasta_index_build", "synthetic": True, "chunk_bytes": 1 << 20, "variants": {}}

    for label, (name, width) in variants.items():
        path = ensure(C.SCRATCH / "t2" / name, width)
        script = CHILD.format(repo=str(REPO), data=str(data))
        proc = subprocess.run([sys.executable, "-c", script, str(path)], capture_output=True, text=True, check=True)
        child = __import__("json").loads(proc.stdout.strip().splitlines()[-1])
        floor = read_floor(path)
        # index_fasta itself, in this process, for byte counters and RSS behaviour
        io0 = C.proc_io()
        t0 = time.perf_counter()
        index = index_fasta(path)
        wall_ms = (time.perf_counter() - t0) * 1000
        d = C.io_delta(io0, C.proc_io())
        entry = next(iter(index.entries.values()))
        index_path = path.with_suffix(".fai.json")
        t0 = time.perf_counter()
        save_index(index, index_path)
        save_ms = (time.perf_counter() - t0) * 1000
        reloaded = load_index(index_path, path)
        index_path.unlink(missing_ok=True)

        child["maxrss_mib"] = round(child["maxrss_bytes"] / 2**20, 1)
        out["variants"][label] = {
            "file": str(path.relative_to(C.SCRATCH)),
            "file_bytes": path.stat().st_size,
            "seqid": entry.seqid,
            "length": entry.length,
            "line_width": entry.line_width,
            "line_bytes": entry.line_bytes,
            "child_process": {
                "wall_s": round(child["wall_s"], 4),
                "cpu_s": round(child["cpu_s"], 4),
                "user_s": round(child["user_s"], 4),
                "sys_s": round(child["sys_s"], 4),
                "maxrss_bytes": child["maxrss_bytes"],
                "maxrss_mib": round(child["maxrss_bytes"] / 2**20, 1),
            },
            "in_process_wall_ms": round(wall_ms, 2),
            "rchar_bytes": d["rchar"],
            "syscr": d["syscr"],
            "read_bytes_blockdev": d["read_bytes"],
            "io_floor_read_1MiB_blocks_ms": C.summarize(floor),
            "python_share_of_wall_pct": round(
                100 * (child["wall_s"] - C.pct(floor, 0.5) / 1000) / child["wall_s"], 1),
            "save_index_ms": round(save_ms, 2),
            "index_json_bytes": None,
            "reload_ok": reloaded.sequence_count == index.sequence_count,
        }
        print(f"[{label}] {child['wall_s']:.3f}s wall, maxrss {child['maxrss_mib']} MiB, "
              f"io floor {C.pct(floor,0.5):.1f} ms")

    C.save("t2_index", out)


if __name__ == "__main__":
    main()
