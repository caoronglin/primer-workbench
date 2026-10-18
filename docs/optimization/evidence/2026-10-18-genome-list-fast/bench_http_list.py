import json, os, sys, tempfile, time
from pathlib import Path
root = Path('.tool-tmp/list-profile-data').resolve()
base = Path('.tool-tmp/list-http-root').resolve()
base.mkdir(exist_ok=True)
link = base / 'uploads'
if not link.exists():
    link.symlink_to(root)
os.environ['PRIMER_DATA_DIR'] = str(base)
sys.path.insert(0, '.')
from fastapi.testclient import TestClient
from primer3.web.app import create_app

def pct(v, p):
    s = sorted(v); return s[min(len(s)-1, int(round(p/100*(len(s)-1))))]

with TestClient(create_app()) as client:
    def run(url, n=7):
        warm = client.get(url)
        assert warm.status_code == 200, warm.text[:200]
        times, size = [], len(warm.content)
        for _ in range(n):
            t0 = time.perf_counter(); r = client.get(url); times.append((time.perf_counter()-t0)*1000); size = len(r.content)
            assert r.status_code == 200
        body = r.json()
        return {"url": url, "p50_ms": pct(times,50), "p95_ms": pct(times,95), "bytes": size,
                "rows": len(body.get("genomes", [])), "total": body.get("total"), "limit": body.get("limit"), "offset": body.get("offset")}
    results = [
        run("/api/v1/genomes"),
        run("/api/v1/genomes?limit=50&offset=0"),
        run("/api/v1/genomes?limit=50&offset=9950"),
        run("/api/v1/genomes?limit=50&offset=0&q=strain%20123"),
        run("/api/v1/genomes?limit=50&offset=0&q=E.%20coli"),
    ]
print(json.dumps(results, indent=2))
