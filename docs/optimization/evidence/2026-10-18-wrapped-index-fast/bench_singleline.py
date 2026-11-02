import sys, time
from pathlib import Path
sys.path.insert(0, '/mnt/data02/T25ronglin/code/primer')
sys.path.insert(0, '/mnt/data02/T25ronglin/code/primer/.tool-tmp/index-fast')
from old_impl import load_old_module
from primer3.web.genome import fasta_stream
OLD = load_old_module()
work = Path('/mnt/data02/T25ronglin/code/primer/.tool-tmp/index-fast/bench-data')
path = work / 'singleline-128m.fa'
if not path.exists():
    size = 128*1024*1024
    seq = bytes(b"ACGT"[i & 3] for i in range(1024)) * (size // 1024)
    path.write_bytes(b">chr1 single line\n" + seq)
    del seq
def timeit(fn, rounds=5):
    samples=[]
    for _ in range(rounds):
        t0=time.perf_counter(); idx=fn(path); samples.append((time.perf_counter()-t0)*1000)
    return samples, idx
def entries(idx): return {k:(e.length,e.offset,e.line_width,e.line_bytes) for k,e in idx.entries.items()}
old_t, old_i = timeit(OLD.index_fasta)
new_t, new_i = timeit(fasta_stream.index_fasta)
assert entries(old_i)==entries(new_i)
def pct(v,p): s=sorted(v); return s[min(len(s)-1,int(round(p/100*(len(s)-1))))]
print({"file_bytes": path.stat().st_size, "old_p50_ms": pct(old_t,50), "new_p50_ms": pct(new_t,50), "speedup": pct(old_t,50)/pct(new_t,50), "entry": entries(new_i)})
