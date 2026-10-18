"""A/B: FASTA index build before/after the clean-block bulk fast path (128 MiB wrapped)."""
import json, random, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from old_impl import load_old_module
from primer3.web.genome import fasta_stream

WORK = Path(__file__).with_name("bench-data")
WORK.mkdir(exist_ok=True)
OLD = load_old_module()

def build(path, size, width, records, ragged):
    rng = random.Random(20261018)
    if path.exists() and path.stat().st_size > 100 * 1024 * 1024:
        return
    per = size // records
    with path.open("wb") as fh:
        for r in range(records):
            fh.write(f">chr{r} synthetic wrapped benchmark\n".encode())
            seq = bytes(rng.choice(b"ACGT") for _ in range(per))
            if ragged and r == records - 1:
                seq = seq[:-37]
            for i in range(0, len(seq), width):
                fh.write(seq[i:i+width] + b"\n")
    del path

def entry_dicts(index):
    return {k: (e.seqid, e.description, e.length, e.offset, e.line_width, e.line_bytes)
            for k, e in index.entries.items()}

def timeit(fn, path, rounds):
    samples = []
    for _ in range(rounds):
        t0 = time.perf_counter()
        index = fn(path)
        samples.append((time.perf_counter() - t0) * 1000)
    return samples, index

def pct(values, p):
    s = sorted(values); return s[min(len(s)-1, max(0, int(round(p/100*(len(s)-1)))))]

def run_case(name, *, size, width, records, ragged, rounds=5):
    path = WORK / f"{name}.fa"
    build(path, size, width, records, ragged)
    old_times, old_index = timeit(lambda p: OLD.index_fasta(p), path, rounds)
    new_times, new_index = timeit(lambda p: fasta_stream.index_fasta(p), path, rounds)
    assert entry_dicts(old_index) == entry_dicts(new_index), name
    return {"name": name, "file_bytes": path.stat().st_size, "records": records, "width": width,
            "old_p50_ms": pct(old_times, 50), "old_p95_ms": pct(old_times, 95),
            "new_p50_ms": pct(new_times, 50), "new_p95_ms": pct(new_times, 95),
            "speedup_p50": pct(old_times,50)/pct(new_times,50)}

res = []
res.append(run_case("wrapped60-128m", size=128*1024*1024, width=60, records=1, ragged=False))
res.append(run_case("wrapped60-multirecord", size=128*1024*1024, width=60, records=20, ragged=True))
res.append(run_case("ragged-final", size=32*1024*1024, width=60, records=1, ragged=True))
(WORK / "result.json").write_text(json.dumps(res, indent=2))
print(json.dumps(res, indent=2))
