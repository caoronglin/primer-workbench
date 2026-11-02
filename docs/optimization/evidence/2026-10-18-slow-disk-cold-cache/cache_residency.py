"""Does `posix_fadvise(POSIX_FADV_DONTNEED)` actually evict page cache here?

The round-49 "cold cache" measurement called it cold. This probe checks the claim
instead of assuming it: mincore(2) reports, per page, whether it is resident in
RAM. A file that is warm before the call and cold after it was really evicted.
A file that stays resident was never cold, and any "cold" timing built on it is
a warm timing with extra syscalls.

The mapping is MAP_PRIVATE/PROT_READ|PROT_WRITE (ACCESS_COPY) purely so ctypes
can obtain its base address; nothing is ever written through it, so every
resident page reported is a page-cache page of the backing file.

Usage: cache_residency.py <file> [file ...]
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
libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)


def residency(mapping: mmap.mmap, length: int) -> dict:
    """Return resident/total page counts for a live mapping."""
    pages = (length + PAGE - 1) // PAGE
    vec = (ctypes.c_ubyte * pages)()
    addr = ctypes.addressof(ctypes.c_char.from_buffer(mapping))
    rc = libc.mincore(ctypes.c_void_p(addr), ctypes.c_size_t(length), vec)
    if rc != 0:
        raise OSError(ctypes.get_errno(), "mincore failed")
    resident = sum(1 for b in vec if b & 1)
    return {
        "resident_pages": resident,
        "total_pages": pages,
        "resident_fraction": round(resident / pages, 4),
    }


def fadvise_dontneed(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    finally:
        os.close(fd)


def touch(mapping: mmap.mmap, size: int) -> int:
    """Read one byte per page to force the page cache to populate."""
    pos = 0
    checksum = 0
    while pos < size:
        checksum ^= mapping[pos]
        pos += PAGE
    return checksum


def probe(path: Path) -> dict:
    size = path.stat().st_size
    result: dict = {"file": str(path), "size_bytes": size, "page_size": PAGE}
    with open(path, "rb") as handle:
        mapping = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_COPY)
    try:
        result["before_any_read"] = residency(mapping, size)
        touch(mapping, size)
        result["after_touch"] = residency(mapping, size)

        fadvise_dontneed(path)
        result["after_fadvise_dontneed"] = residency(mapping, size)

        # Time a plain read() stream through a *separate* descriptor, so the
        # number describes file reads and not this process's own mapping.
        t0 = time.perf_counter()
        read_bytes = 0
        with open(path, "rb") as handle:
            while True:
                chunk = handle.read(4 << 20)
                if not chunk:
                    break
                read_bytes += len(chunk)
        read_s = time.perf_counter() - t0
        result["reread_bytes"] = read_bytes
        result["reread_ms"] = round(read_s * 1000, 1)
        result["reread_MBps"] = round(read_bytes / max(read_s, 1e-9) / 1e6, 1)
        result["after_fadvise_and_reread"] = residency(mapping, size)

        # Control: read again with everything warm.
        t0 = time.perf_counter()
        with open(path, "rb") as handle:
            while handle.read(4 << 20):
                pass
        warm_s = time.perf_counter() - t0
        result["warm_reread_ms"] = round(warm_s * 1000, 1)
    finally:
        mapping.close()
    return result


def main(argv: list[str]) -> int:
    paths = [Path(a) for a in argv[1:]]
    if not paths:
        print("usage: cache_residency.py <file> [file ...]", file=sys.stderr)
        return 2
    print(json.dumps([probe(p) for p in paths], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
