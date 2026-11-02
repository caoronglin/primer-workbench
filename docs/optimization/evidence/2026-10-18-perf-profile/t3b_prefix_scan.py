"""Target 3b — confirm the O(prefix) law for unwrapped (single-line) records.

Second read length (1,000 bp, the size a real context window uses) plus the
projected amplification for the specificity scan, which reads the contig in
1 MiB windows (specificity_service.py:413 window_size default).

Run:  .venv/bin/python .tool-tmp/perf-profile/t3b_prefix_scan.py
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
os.environ["PRIMER_DATA_DIR"] = str(C.SCRATCH / "t3" / "data")

from primer3.web.genome import fasta_stream as FS  # noqa: E402
from t3_reads import counting_open  # noqa: E402

READ = 1000
REPEATS = 15


def main() -> None:
    monkey_state: dict = {}
    original = FS._open_fasta_binary
    FS._open_fasta_binary = counting_open(monkey_state)
    out: dict = {"target": "3b_unwrapped_prefix_scan", "synthetic": True, "read_length_bp": READ,
                 "repeats": REPEATS, "variants": {}}
    try:
        for label, name in (("single_line_256MiB", "t3_single.fa"), ("wrapped_60col_256MiB", "t3_wrapped.fa")):
            path = C.SCRATCH / "t3" / name
            if not path.exists():
                continue
            index = FS.index_fasta(path)
            entry = index.entries["chr1"]
            length = entry.length
            points = {
                "start_0": 0,
                "start_1MiB": 1 << 20,
                "start_1pct": length // 100,
                "middle": (length - READ) // 2,
                "last": length - READ,
            }
            rows = {}
            for point, start in points.items():
                FS.read_sequence(path, entry, start, start + READ)  # untimed warm-up
                samples, bytes_read = [], []
                for _ in range(REPEATS):
                    monkey_state["last"] = None
                    t0 = time.perf_counter()
                    seq = FS.read_sequence(path, entry, start, start + READ)
                    samples.append((time.perf_counter() - t0) * 1000)
                    bytes_read.append(monkey_state["last"].bytes_out)
                    assert len(seq) == READ
                rows[point] = {
                    "start": start,
                    "ms": C.summarize(samples),
                    "bytes_read_p50": sorted(bytes_read)[len(bytes_read) // 2],
                    "amplification_x": round(sorted(bytes_read)[len(bytes_read) // 2] / READ, 1),
                }
            out["variants"][label] = {
                "length": length, "line_width": entry.line_width, "rows": rows,
                "cache_note": "warm page cache; file written and indexed in this process",
            }
            print(f"\n[{label}] length={length} line_width={entry.line_width}")
            for point, row in rows.items():
                print(f"   {point:12s} start {row['start']:>11,} | P50 {row['ms']['p50']:8.2f} ms | "
                      f"bytes {row['bytes_read_p50']:>12,} ({row['amplification_x']:>9,.0f}x the {READ} bp asked)")
    finally:
        FS._open_fasta_binary = original

    # Projected whole-contig scan: specificity_service reads in 1 MiB windows.
    single = out["variants"].get("single_line_256MiB")
    if single:
        length = single["length"]
        window = 1 << 20
        chunks = (length + window - 1) // window
        ideal = length
        actual = sum(min(length, (i + 1) * window) for i in range(chunks))
        per_byte_ms = single["rows"]["last"]["ms"]["p50"] / single["rows"]["last"]["bytes_read_p50"]
        out["projection_specificity_scan_1MiB_windows"] = {
            "contig_length": length, "window_bytes": window, "chunks": chunks,
            "ideal_bytes_read": ideal, "actual_bytes_read": actual,
            "amplification_x": round(actual / ideal, 1),
            "measured_ms_per_byte_read": round(per_byte_ms, 9),
            "projected_scan_seconds": round(actual * per_byte_ms / 1000, 2),
        }
        print(f"\n[projection] {chunks} windows x 1 MiB: ideal {ideal/2**20:.0f} MiB vs "
              f"actual {actual/2**20:,.0f} MiB ({actual/ideal:.0f}x) -> "
              f"{actual*per_byte_ms/1000:.1f} s of pure read loop")

    C.save("t3b_prefix_scan", out)


if __name__ == "__main__":
    main()
