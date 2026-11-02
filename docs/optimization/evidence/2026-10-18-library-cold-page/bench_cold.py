"""Cold first-page latency (fresh process) for the genome library."""
import json, os, sys, tempfile, time
from pathlib import Path
REPO = Path('/mnt/data02/T25ronglin/code/primer')
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'tests'))
from benchmark.test_p1_library_scale import _build_library  # type: ignore

ROOT = REPO / '.tool-tmp/list-cold/data'
if len(list(ROOT.glob('*/*'))) < 10000:
    import shutil; shutil.rmtree(ROOT, ignore_errors=True); _build_library(ROOT, 10000)

parent = REPO / '.tool-tmp/list-cold/data-parent'; parent.mkdir(parents=True, exist_ok=True)
link = parent / 'uploads'
if not link.exists(): link.symlink_to(ROOT.resolve())
os.environ['PRIMER_DATA_DIR'] = str(parent)

from fastapi.testclient import TestClient
from primer3.web.app import create_app
with TestClient(create_app()) as client:
    t0 = time.perf_counter()
    r = client.get('/api/v1/genomes?limit=50&offset=0')
    cold_http = (time.perf_counter() - t0) * 1000
    body = r.json()
    t0 = time.perf_counter()
    r2 = client.get('/api/v1/genomes?limit=50&offset=50')
    second_http = (time.perf_counter() - t0) * 1000
    t0 = time.perf_counter()
    full = client.get('/api/v1/genomes')
    full_http = (time.perf_counter() - t0) * 1000
print(json.dumps({
    "cold_page_http_ms": round(cold_http, 1), "second_page_http_ms": round(second_http, 1),
    "full_http_ms": round(full_http, 1),
    "rows": len(body['genomes']), "total": body['total'],
    "first_row_keys": sorted(body['genomes'][0].keys()),
}, indent=2))
