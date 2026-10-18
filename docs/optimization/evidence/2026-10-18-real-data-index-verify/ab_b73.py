"""Old vs new index build on the real B73 FASTA (read-only, fresh process per mode)."""
import json, subprocess, sys
from pathlib import Path
REPO = Path('/mnt/data02/T25ronglin/code/primer')
PATH = REPO / 'primer-data/uploads/52/52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11/Zm-B73-REFERENCE-NAM-5.0.fa'
BASE = REPO / 'docs/optimization/evidence/2026-10-18-wrapped-index-fast'
CHILD = r'''
import json, resource, sys, time
from pathlib import Path
sys.path.insert(0, {repo!r})
sys.path.insert(0, {base!r})
mode = sys.argv[1]
path = Path({path!r})
if mode == "old":
    from old_impl import load_old_module
    fn = load_old_module().index_fasta
else:
    from primer3.web.genome.fasta_stream import index_fasta as fn
t0 = time.perf_counter(); idx = fn(path); wall = (time.perf_counter() - t0) * 1000
print(json.dumps({{"mode": mode, "wall_ms": wall, "rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  "count": idx.sequence_count, "total": idx.total_length}}))
'''.format(repo=str(REPO), base=str(BASE), path=str(PATH))
out = {}
for mode in ("old", "new"):
    proc = subprocess.run([str(REPO / '.venv/bin/python'), '-c', CHILD, mode], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr[-500:]
    out[mode] = json.loads(proc.stdout.strip().splitlines()[-1])
print(json.dumps({"file_size": PATH.stat().st_size, "old": out["old"], "new": out["new"],
                  "speedup": out["old"]["wall_ms"] / out["new"]["wall_ms"]}, indent=2))
