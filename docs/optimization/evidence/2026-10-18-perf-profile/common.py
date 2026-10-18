"""Shared measurement helpers: fingerprints, percentiles, byte counters, RSS.

Read-only with respect to the repository: this module only reads state and
writes its results under .tool-tmp/perf-profile/.
"""
from __future__ import annotations

import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

SCRATCH = Path(__file__).resolve().parent
RESULTS = SCRATCH / "results"
RESULTS.mkdir(parents=True, exist_ok=True)

SEED = 20261018


# ---------------------------------------------------------------- percentiles
def pct(samples: list[float], q: float) -> float:
    """Sorted-index percentile, no interpolation (matches repo benchmark style)."""
    if not samples:
        return float("nan")
    ordered = sorted(samples)
    idx = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return ordered[idx]


def summarize(samples: list[float], scale: float = 1.0, unit: str = "ms") -> dict:
    return {
        "n": len(samples),
        "unit": unit,
        "p50": round(pct(samples, 0.50) * scale, 4),
        "p95": round(pct(samples, 0.95) * scale, 4),
        "min": round(min(samples) * scale, 4),
        "max": round(max(samples) * scale, 4),
        "mean": round(statistics.fmean(samples) * scale, 4),
    }


# ---------------------------------------------------------------- io counters
def proc_io() -> dict[str, int]:
    out = {}
    try:
        with open("/proc/self/io") as fh:
            for line in fh:
                key, _, value = line.partition(":")
                out[key.strip()] = int(value)
    except OSError:
        pass
    return out


def io_delta(before: dict, after: dict) -> dict[str, int]:
    keys = ("rchar", "wchar", "syscr", "syscw", "read_bytes", "write_bytes")
    return {k: after.get(k, 0) - before.get(k, 0) for k in keys}


def rss_bytes() -> int:
    """Current resident set size (VmRSS) of this process, in bytes."""
    try:
        with open("/proc/self/status") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 0


def peak_rss_bytes() -> int:
    """High-water VmHWM for this process, in bytes."""
    try:
        with open("/proc/self/status") as fh:
            for line in fh:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 0


# ------------------------------------------------------------------- phases
class Phase:
    """Context manager that records wall/CPU/bytes for one named phase."""

    def __init__(self, name: str, log: dict | None = None):
        self.name = name
        self.log = log if log is not None else {}

    def __enter__(self):
        self._io0 = proc_io()
        self._rss0 = rss_bytes()
        self._w = time.perf_counter()
        self._c = time.process_time()
        return self

    def __exit__(self, *exc):
        wall = time.perf_counter() - self._w
        cpu = time.process_time() - self._c
        d = io_delta(self._io0, proc_io())
        self.log[self.name] = {
            "wall_s": round(wall, 4),
            "cpu_s": round(cpu, 4),
            "rchar": d["rchar"],
            "wchar": d["wchar"],
            "read_bytes_blockdev": d["read_bytes"],
            "write_bytes_blockdev": d["write_bytes"],
            "syscr": d["syscr"],
            "syscw": d["syscw"],
            "rss_delta": rss_bytes() - self._rss0,
        }
        return False


# ------------------------------------------------------------------ datasets
def write_wrapped_fasta(path: Path, total_bases: int, seqid: str = "chr1", width: int = 60, seed: int = SEED) -> dict:
    """Deterministic pseudo-random ACGT sequence, wrapped at `width` columns."""
    import random

    rng = random.Random(seed)
    bases = "ACGT"
    # Deterministic block generation: 1 MiB of bases per iteration.
    per_block = 1 << 20
    written = 0
    digest_chars = []
    with open(path, "wb") as fh:
        header = f">{seqid} synthetic perf contig seed={seed}\n".encode()
        fh.write(header)
        written += len(header)
        while written - len(header) < total_bases:
            n = min(per_block, total_bases - (written - len(header)))
            block = bytes(rng.choices(bases, k=n)) if n < 100_000 else _fast_block(rng, n)
            if width > 0:
                piece = b"\n".join(block[i:i + width] for i in range(0, n, width)) + b"\n"
            else:
                piece = block
            fh.write(piece)
            written += len(piece)
    return {"path": str(path), "seq_bytes": written, "seed": seed, "width": width}


_ALPHABET = b"ACGT"


def _fast_block(rng, n: int) -> bytes:
    """Random bases via getrandbits-free path; fast enough and deterministic."""
    import random as _r

    return bytes(rng.choices(_ALPHABET, k=n))


def write_single_line_fasta(path: Path, total_bases: int, seqid: str = "chr1", seed: int = SEED) -> dict:
    return write_wrapped_fasta(path, total_bases, seqid=seqid, width=0, seed=seed)


def gzip_file(src: Path, dst: Path, level: int = 6) -> dict:
    import gzip
    import shutil

    t0 = time.perf_counter()
    with open(src, "rb") as fin, gzip.open(dst, "wb", compresslevel=level) as fout:
        shutil.copyfileobj(fin, fout, 1 << 20)
    return {
        "src_bytes": src.stat().st_size,
        "gz_bytes": dst.stat().st_size,
        "level": level,
        "wall_s": round(time.perf_counter() - t0, 3),
    }


# ------------------------------------------------------------------ reporting
def fingerprint() -> dict:
    cpu_model = ""
    try:
        with open("/proc/cpuinfo") as fh:
            for line in fh:
                if line.startswith("model name"):
                    cpu_model = line.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    mem_total = ""
    try:
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemTotal"):
                    mem_total = line.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    fs = ""
    try:
        fs = subprocess.run(["stat", "-f", "-c", "%T", str(SCRATCH)], capture_output=True, text=True).stdout.strip()
    except Exception:
        pass
    return {
        "python": sys.version.split()[0],
        "python_build": platform.python_build()[0],
        "platform": platform.platform(),
        "kernel": platform.release(),
        "cpu_model": cpu_model,
        "cpu_count_logical": os.cpu_count(),
        "mem_total": mem_total,
        "scratch_fs_type": fs,
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "git_head": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                                   cwd=str(SCRATCH)).stdout.strip(),
    }


def save(name: str, payload: dict) -> Path:
    payload = {"fingerprint": fingerprint(), **payload}
    out = RESULTS / f"{name}.json"
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    print(f"\n[wrote] {out}")
    print(json.dumps(payload, indent=2, ensure_ascii=False)[:4000])
    return out


def drop_caches_unavailable() -> str:
    return "not attempted: no root, cannot drop page cache (see /proc/sys/vm/drop_caches)"
