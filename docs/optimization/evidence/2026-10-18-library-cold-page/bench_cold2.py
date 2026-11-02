"""Cold page then post-TTL page, plus cold full list, each in a fresh process."""
import json, os, subprocess, sys, textwrap
from pathlib import Path
REPO = Path('/mnt/data02/T25ronglin/code/primer')
CHILD = r'''
import json, os, sys, time
repo, parent = sys.argv[1], sys.argv[2]
sys.path.insert(0, repo)
os.environ["PRIMER_DATA_DIR"] = parent
from fastapi.testclient import TestClient
from primer3.web.app import create_app
mode = sys.argv[3]
with TestClient(create_app()) as client:
    if mode == "page_after_ttl":
        t0 = time.perf_counter(); client.get("/api/v1/genomes?limit=50&offset=0"); first = (time.perf_counter()-t0)*1000
        time.sleep(2.2)
        t0 = time.perf_counter(); r = client.get("/api/v1/genomes?limit=50&offset=0"); after = (time.perf_counter()-t0)*1000
        print(json.dumps({"first_page_ms": first, "page_after_ttl_ms": after, "rows": len(r.json()["genomes"])}))
    else:
        t0 = time.perf_counter(); r = client.get("/api/v1/genomes"); full = (time.perf_counter()-t0)*1000
        print(json.dumps({"cold_full_http_ms": full, "rows": len(r.json()["genomes"]), "bytes": len(r.content)}))
'''
parent = str((REPO / '.tool-tmp/list-cold/data-parent').resolve())
out = {}
for mode in ("page_after_ttl", "cold_full"):
    proc = subprocess.run([str(REPO / '.venv/bin/python'), '-c', CHILD, str(REPO), parent, mode], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr[-500:]
    out[mode] = json.loads(proc.stdout.strip().splitlines()[-1])
print(json.dumps(out, indent=2))
