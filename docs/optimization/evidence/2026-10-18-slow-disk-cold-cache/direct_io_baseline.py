"""Real device throughput with O_DIRECT, plus a control for the fadvise probe.

Two questions, one script:

1. O_DIRECT bypasses the page cache, so a sequential read through it is the only
   number on this machine that measures the *device* rather than RAM. That is
   the only honest way to say what this disk really costs.

2. `cache_residency.py` reported that POSIX_FADV_DONTNEED left every page
   resident. Either fadvise is ineffective here, or mincore always says
   "resident" for mapped pages and the probe is blind. The control answers which:
   a file written with O_DIRECT has never been in the page cache, so its
   mincore residency must be 0. If it is 0, mincore works and fadvise really
   did not evict.

Usage: direct_io_baseline.py <control-file> <large-file> [large-file ...]
"""
from __future__ import annotations

import ctypes
import ctypes.util
import json
import mmap
import os
import sys
import time
from pathlib import Path

PAGE = mmap.PAGESIZE
BLOCK = 1 << 20
libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)


def residency(mapping: mmap.mmap, length: int) -> dict:
    pages = (length + PAGE - 1) // PAGE
    vec = (ctypes.c_ubyte * pages)()
    addr = ctypes.addressof(ctypes.c_char.from_buffer(mapping))
    rc = libc.mincore(ctypes.c_void_p(addr), ctypes.c_size_t(length), vec)
    if rc != 0:
        raise OSError(ctypes.get_errno(), "mincore failed")
    resident = sum(1 for b in vec if b & 1)
    return {"resident_pages": resident, "total_pages": pages,
            "resident_fraction": round(resident / pages, 4)}


def make_direct_control(path: Path, size: int) -> None:
    """Write `size` bytes with O_DIRECT so the file never enters page cache."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_DIRECT, 0o644)
    try:
        buf = mmap.mmap(-1, BLOCK)
        written = 0
        while written < size:
            chunk = min(BLOCK, size - written)
            buf[:chunk] = b"\0" * chunk
            os.pwrite(fd, buf[:chunk], written)
            written += chunk
        buf.close()
        os.fsync(fd)
    finally:
        os.close(fd)


def direct_read(path: Path, max_bytes: int) -> dict:
    """Sequential O_DIRECT read: device throughput with no cache contribution."""
    fd = os.open(path, os.O_RDONLY | os.O_DIRECT)
    try:
        buf = mmap.mmap(-1, BLOCK)
        pos = 0
        start = time.perf_counter()
        while pos < max_bytes:
            try:
                n = os.preadv(fd, [buf], pos)
            except OSError as exc:  # unaligned tail near EOF
                return {"error": str(exc), "bytes_read": pos,
                        "elapsed_s": round(time.perf_counter() - start, 3)}
            if n <= 0:
                break
            pos += n
        elapsed = time.perf_counter() - start
        buf.close()
    finally:
        os.close(fd)
    return {
        "bytes_read": pos,
        "elapsed_s": round(elapsed, 3),
        "MBps": round(pos / max(elapsed, 1e-9) / 1e6, 1),
        "ms_per_MB": round(elapsed * 1000 / max(pos / 1e6, 1e-9), 3),
    }


def buffered_read(path: Path, max_bytes: int) -> dict:
    fd = os.open(path, os.O_RDONLY)
    try:
        pos = 0
        start = time.perf_counter()
        while pos < max_bytes:
            chunk = os.read(fd, BLOCK)
            if not chunk:
                break
            pos += len(chunk)
        elapsed = time.perf_counter() - start
    finally:
        os.close(fd)
    return {"bytes_read": pos, "elapsed_s": round(elapsed, 3),
            "MBps": round(pos / max(elapsed, 1e-9) / 1e6, 1)}


def fadvise_probe(path: Path) -> dict:
    """Does DONTNEED move a file that mincore can see being resident?"""
    size = path.stat().st_size
    with open(path, "rb") as handle:
        mapping = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_COPY)
    try:
        before = residency(mapping, size)
        pos = 0
        while pos < size:
            mapping[pos]
            pos += PAGE
        warm = residency(mapping, size)
        ffd = os.open(path, os.O_RDONLY)
        os.posix_fadvise(ffd, 0, 0, os.POSIX_FADV_DONTNEED)
        os.close(ffd)
        after = residency(mapping, size)
    finally:
        mapping.close()
    return {"file": str(path), "before_touch": before, "after_touch": warm,
            "after_fadvise_dontneed": after}


def main(argv: list[str]) -> int:
    control = Path(argv[1])
    large_files = [Path(a) for a in argv[2:]]
    size = 64 << 20
    out: dict = {"control_file": str(control), "control_size_bytes": size}
    make_direct_control(control, size)
    out["control_written_o_direct"] = True

    size = control.stat().st_size
    with open(control, "rb") as handle:
        mapping = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_COPY)
    try:
        out["control_mincore_never_read"] = residency(mapping, size)
        mapping[0]
        out["control_mincore_after_one_page_touch"] = residency(mapping, size)
    finally:
        mapping.close()

    out["fadvise_control_file"] = fadvise_probe(control)
    out["direct_reads"] = {str(p): direct_read(p, 2 << 30) for p in large_files}
    out["buffered_reads_same_files"] = {str(p): buffered_read(p, 2 << 30) for p in large_files}
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
