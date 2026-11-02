"""A/B: read_sequence fast path vs the historical wrapped scan path (256 MiB single line)."""
import json, random, statistics, time
from pathlib import Path

from primer3.web.genome import fasta_stream
from primer3.web.genome.fasta_indexer import index_fasta_with_backend

WORK = Path(__file__).parent
SIZE = 256 * 1024 * 1024
PATH = WORK / "singleline.fa"
if not PATH.exists():
    seq = bytes(b"ACGT"[i & 3] for i in range(1024)) * (SIZE // 1024)
    PATH.write_bytes(b">chr1 synthetic 256MiB single line\n" + seq)
    del seq
index, _ = index_fasta_with_backend(PATH, backend="python")
entry = index.get_entry("chr1")
assert entry.line_width == entry.length and 0 <= entry.line_bytes - entry.length <= 2

rng = random.Random(20261018)
positions = [0, 1, 1_000_000, SIZE // 2, SIZE - 1_000_000, SIZE - 100, SIZE - 19]
positions += [rng.randrange(0, SIZE - 19) for _ in range(30)]

def percentile(values, pct):
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round(pct / 100 * (len(s) - 1)))))
    return s[idx]

def measure(fn, rounds=3):
    samples = []
    for _ in range(rounds):
        for start in positions:
            t0 = time.perf_counter()
            out = fn(PATH, entry, start, start + 19)
            samples.append((time.perf_counter() - t0) * 1e6)
            expected = None
    return samples

# Warm up both paths.
for start in positions[:5]:
    fasta_stream._read_sequence_wrapped(PATH, entry, start, start + 19)
    fasta_stream.read_sequence(PATH, entry, start, start + 19)

wrapped = measure(fasta_stream._read_sequence_wrapped)
fast = measure(fasta_stream.read_sequence)

for start in positions:
    a = fasta_stream._read_sequence_wrapped(PATH, entry, start, start + 19)
    b = fasta_stream.read_sequence(PATH, entry, start, start + 19)
    assert a == b, (start, a, b)

result = {
    "file_bytes": PATH.stat().st_size,
    "entry": {"length": entry.length, "line_width": entry.line_width, "line_bytes": entry.line_bytes, "offset": entry.offset},
    "windows": len(positions) * 3,
    "walked_old_wrapped_us": {"p50": percentile(wrapped, 50), "p95": percentile(wrapped, 95), "min": min(wrapped), "max": max(wrapped)},
    "new_read_sequence_us": {"p50": percentile(fast, 50), "p95": percentile(fast, 95), "min": min(fast), "max": max(fast)},
    "coldest_positions_old_us": {},
    "sample_positions": positions,
}
for start in [SIZE // 2, SIZE - 100, SIZE - 19]:
    t0 = time.perf_counter(); fasta_stream._read_sequence_wrapped(PATH, entry, start, start + 19); result["coldest_positions_old_us"][str(start)] = (time.perf_counter() - t0) * 1e6
(WORK / "result.json").write_text(json.dumps(result, indent=2))
print(json.dumps(result, indent=2))
