"""Target 1b — decompose the two dominant upload phases into I/O floor vs Python.

Run after t1_upload.py (reuses its 128 MiB expanded payload and the gzip).
  .venv/bin/python .tool-tmp/perf-profile/t1b_upload_phases.py
"""
from __future__ import annotations

import gzip
import hashlib
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
os.environ["PRIMER_DATA_DIR"] = str(C.SCRATCH / "t1" / "data")

from primer3.web.storage.uploads import _validate_path  # noqa: E402

DATA = C.SCRATCH / "t1" / "data" / "uploads"
PAYLOAD = next(DATA.glob("*/*/genome_128m.fa"))
GZ = C.SCRATCH / "t1" / "genome_128m.fa.gz"


def timed(fn, repeats: int) -> tuple[list[float], list[float]]:
    wall, cpu = [], []
    for _ in range(repeats):
        t0, c0 = time.perf_counter(), time.process_time()
        fn()
        wall.append((time.perf_counter() - t0) * 1000)
        cpu.append((time.process_time() - c0) * 1000)
    return wall, cpu


def read_blockwise() -> int:
    total = 0
    with open(PAYLOAD, "rb") as fh:
        while block := fh.read(1 << 20):
            total += len(block)
    return total


def read_linewise() -> int:
    lines = 0
    with open(PAYLOAD, "rb") as fh:
        while fh.readline(1 << 16):
            lines += 1
    return lines


def expand_only(out: Path) -> int:
    total = 0
    with open(GZ, "rb") as src, open(out, "wb") as dst, gzip.GzipFile(fileobj=src, mode="rb") as g:
        while chunk := g.read(1 << 20):
            total += len(chunk)
            dst.write(chunk)
    return total


def expand_and_hash(out: Path) -> tuple[int, str]:
    total = 0
    digest = hashlib.sha256()
    with open(GZ, "rb") as src, open(out, "wb") as dst, gzip.GzipFile(fileobj=src, mode="rb") as g:
        while chunk := g.read(1 << 20):
            total += len(chunk)
            dst.write(chunk)
            digest.update(chunk)
    return total, digest.hexdigest()


def hash_only_read() -> str:
    digest = hashlib.sha256()
    with open(PAYLOAD, "rb") as fh:
        while block := fh.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    out = C.SCRATCH / "t1b" / "expanded.bin"
    out.parent.mkdir(parents=True, exist_ok=True)
    results: dict = {}

    wall, cpu = timed(read_blockwise, 7)
    results["read_128MiB_blockwise_IOfloor"] = {"wall": C.summarize(wall), "cpu": C.summarize(cpu)}

    wall, cpu = timed(read_linewise, 7)
    results["read_128MiB_linewise_python_loop"] = {"wall": C.summarize(wall), "cpu": C.summarize(cpu)}

    wall, cpu = timed(lambda: _validate_path(PAYLOAD, "genome_128m.fa", None, "fasta"), 7)
    results["validate_path_full_validator"] = {"wall": C.summarize(wall), "cpu": C.summarize(cpu)}

    wall, cpu = timed(lambda: hash_only_read(), 7)
    results["sha256_128MiB_read_only"] = {"wall": C.summarize(wall), "cpu": C.summarize(cpu)}

    wall, cpu = timed(lambda: expand_only(out), 5)
    results["gzip_expand_plus_write_no_hash"] = {"wall": C.summarize(wall), "cpu": C.summarize(cpu)}

    wall, cpu = timed(lambda: expand_and_hash(out), 5)
    results["gzip_expand_plus_write_plus_sha256"] = {"wall": C.summarize(wall), "cpu": C.summarize(cpu)}

    out.unlink(missing_ok=True)
    C.save("t1b_upload_phases", {"target": "1b_upload_phase_decomposition", "synthetic": True,
                                 "payload_bytes": PAYLOAD.stat().st_size, "measurements": results})


if __name__ == "__main__":
    main()
