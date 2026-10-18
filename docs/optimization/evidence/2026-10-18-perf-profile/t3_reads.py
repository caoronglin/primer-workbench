"""Target 3 — bounded random region reads (19 bp) through read_sequence.

Builds a 256 MiB single-line and a 256 MiB wrapped index, then measures 19 bp
reads at first / middle / last positions, n>=30 each, and counts the bytes the
bounded-read implementation actually touches via a counting handle wrapper
around `fasta_stream._open_fasta_binary` (product code untouched).

Run:  .venv/bin/python .tool-tmp/perf-profile/t3_reads.py
"""
from __future__ import annotations

import io
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
os.environ["PRIMER_DATA_DIR"] = str(C.SCRATCH / "t3" / "data")

from primer3.web.genome import fasta_stream as FS  # noqa: E402

BASES = 256 * 1024 * 1024
READ_LEN = 19
REPEATS = 40


class CountingBinary:
    """Counts bytes returned to the caller. Only read/readline are instrumented."""

    def __init__(self, handle):
        self._h = handle
        self.bytes_out = 0
        self.calls = 0

    def read(self, size=-1):
        data = self._h.read(size)
        self.bytes_out += len(data)
        self.calls += 1
        return data

    def readline(self, size=-1):
        data = self._h.readline(size)
        self.bytes_out += len(data)
        self.calls += 1
        return data

    def readinto(self, b):
        n = self._h.readinto(b)
        self.bytes_out += n or 0
        self.calls += 1
        return n

    def seek(self, *a):
        return self._h.seek(*a)

    def tell(self):
        return self._h.tell()

    def close(self):
        self._h.close()

    def __getattr__(self, name):
        return getattr(self._h, name)


def counting_open(monkey_state: dict):
    original = FS._open_fasta_binary

    def wrapper(file_path):
        ctx = original(file_path)

        class _Ctx:
            def __enter__(self_inner):
                handle, size = ctx.__enter__()
                counting = CountingBinary(handle)
                monkey_state["last"] = counting
                return counting, size

            def __exit__(self_inner, *exc):
                return ctx.__exit__(*exc)

        return _Ctx()

    return wrapper


def measure(path: Path, entry_length: int, monkey_state: dict, label: str) -> dict:
    index = FS.index_fasta(path)
    seqid = index.entries and next(iter(index.entries))
    length = index.entries[seqid].length
    entry = index.entries[seqid]
    positions = {
        "first": 0,
        "middle": (length - READ_LEN) // 2,
        "last": length - READ_LEN,
    }
    out: dict = {}
    for position_name, start in positions.items():
        samples, bytes_read, calls = [], [], []
        for _ in range(REPEATS):
            monkey_state["last"] = None
            t0 = time.perf_counter()
            seq = FS.read_sequence(path, entry, start, start + READ_LEN)
            samples.append((time.perf_counter() - t0) * 1e6)
            counter = monkey_state["last"]
            bytes_read.append(counter.bytes_out)
            calls.append(counter.calls)
            assert len(seq) == READ_LEN, f"{label}/{position_name}: got {len(seq)} bases"
        out[position_name] = {
            "start": start,
            "us": C.summarize(samples, unit="us"),
            "bytes_returned_p50": statistics.median(bytes_read),
            "read_calls_p50": statistics.median(calls),
            "bytes_returned_min": min(bytes_read),
            "bytes_returned_max": max(bytes_read),
        }
    out["index_geometry"] = {
        "seqid": seqid,
        "length": index.entries[seqid].length,
        "line_width": index.entries[seqid].line_width,
        "line_bytes": index.entries[seqid].line_bytes,
        "file_bytes": path.stat().st_size,
    }
    return out


def main() -> None:
    monkey_state: dict = {}
    original = FS._open_fasta_binary
    FS._open_fasta_binary = counting_open(monkey_state)
    (C.SCRATCH / "t3").mkdir(parents=True, exist_ok=True)

    variants: dict = {"single_line_256MiB": ("t3_single.fa", 0), "wrapped_60col_256MiB": ("t3_wrapped.fa", 60)}
    out: dict = {
        "target": "3_random_region_reads",
        "synthetic": True,
        "read_length_bp": READ_LEN,
        "repeats_per_position": REPEATS,
        "cache_note": "warm: each file was written and fully indexed in this process before sampling; page cache not dropped",
        "bytes_measure": "bytes returned to the caller by read()/readline() inside fasta_stream._read_sequence_span, "
                         "via a counting wrapper around _open_fasta_binary (product code unmodified)",
        "variants": {},
    }
    try:
        for label, (name, width) in variants.items():
            path = C.SCRATCH / "t3" / name
            if not path.exists() or path.stat().st_size < BASES:
                if width:
                    C.write_wrapped_fasta(path, BASES, seqid="chr1", width=width)
                else:
                    C.write_single_line_fasta(path, BASES, seqid="chr1")
            # one untimed read so the first-touch page fault is not in the cold sample
            probe = FS.index_fasta(path)
            FS.read_sequence(path, probe.entries["chr1"], 0, READ_LEN)
            out["variants"][label] = measure(path, BASES, monkey_state, label)
            print(f"[{label}] " + "  ".join(
                f"{k}: P50 {v['us']['p50']}us" for k, v in out["variants"][label].items() if k in ("first", "middle", "last")))
    finally:
        FS._open_fasta_binary = original

    C.save("t3_reads", out)


if __name__ == "__main__":
    main()
