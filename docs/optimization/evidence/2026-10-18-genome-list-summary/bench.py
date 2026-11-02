"""Cold/warm comparison: full list vs summary view on a 10,000-genome library."""
import json, os, subprocess, sys
from pathlib import Path
REPO = Path('/mnt/data02/T25ronglin/code/primer')
BASE = REPO / '.tool-tmp/summary-bench'
parent = BASE / 'data-parent'; parent.mkdir(parents=True, exist_ok=True)
link = parent / 'uploads'
if not link.exists(): link.symlink_to((BASE / 'data/uploads').resolve())

CHILD = r'''
import json, os, sys, time
repo, parent, endpoint, mode = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
sys.path.insert(0, repo)
os.environ["PRIMER_DATA_DIR"] = parent
from fastapi.testclient import TestClient
from primer3.web.app import create_app
with TestClient(create_app()) as client:
    t0 = time.perf_counter(); r = client.get(endpoint); first = (time.perf_counter() - t0) * 1000
    t0 = time.perf_counter(); r2 = client.get(endpoint); second = (time.perf_counter() - t0) * 1000
    body = r.json()
    print(json.dumps({"endpoint": endpoint, "mode": mode, "first_ms": first, "second_ms": second,
                      "rows": len(body.get("genomes", [])), "total": body.get("total"),
                      "bytes": len(r.content), "keys": sorted(body["genomes"][0].keys())}))
'''
out = {}
for endpoint, mode in (("/api/v1/genomes", "full"), ("/api/v1/genomes?view=summary", "summary")):
    proc = subprocess.run([str(REPO / '.venv/bin/python'), '-c', CHILD, str(REPO), str(parent), endpoint, mode],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr[-800:]
    out[mode] = json.loads(proc.stdout.strip().splitlines()[-1])
print(json.dumps(out, indent=2))
