"""Synthetic 10k-genome library: cold/warm list & page statistics (no HTTP)."""
import json, os, statistics, sys, time
from pathlib import Path

REPO = Path('/mnt/data02/T25ronglin/code/primer')
sys.path.insert(0, str(REPO))
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage

ROOT = Path(os.environ.get('REAL10K_DIR', REPO / '.tool-tmp/real-10k/data/uploads'))
ROOT.mkdir(parents=True, exist_ok=True)

def build():
    sys.path.insert(0, str(REPO / 'tests'))
    from benchmark.test_p1_library_scale import _build_library
    if len(list(ROOT.glob('*/*'))) < 10000:
        t0 = time.perf_counter(); _build_library(ROOT, 10000); print('build_s', round(time.perf_counter()-t0, 1), file=sys.stderr)
    return len(list(ROOT.glob('*/*')))

def drop_cache():
    # Best-effort cold cache for this library's small metadata files (no root).
    for path in ROOT.glob('*/*/*'):
        try:
            fd = os.open(path, os.O_RDONLY)
            try: os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            finally: os.close(fd)
        except OSError:
            pass

def p50(values): return round(statistics.median(values), 1) if values else None
def p95(values): return round(sorted(values)[max(0, int(len(values)*0.95)-1)], 1) if values else None

count = build()
svc = GenomeService(upload_repo=UploadRepository(UploadStorage(ROOT)))
out = {'genomes': count, 'root': str(ROOT.relative_to(REPO))}
drop_cache()
t0 = time.perf_counter(); cold_rows = svc.list_genomes(); out['cold_full_list_ms'] = round((time.perf_counter()-t0)*1000, 1)
drop_cache()
t0 = time.perf_counter(); rows, total = svc.list_genomes_page(limit=50); out['cold_page50_ms'] = round((time.perf_counter()-t0)*1000, 1); out['page_total'] = total
drop_cache()
t0 = time.perf_counter(); summary = svc.list_genomes_summary_page(limit=50); out['cold_summary50_ms'] = round((time.perf_counter()-t0)*1000, 1)
for label, fn in (('full_list', lambda: svc.list_genomes()), ('page50', lambda: svc.list_genomes_page(limit=50)), ('summary50', lambda: svc.list_genomes_summary_page(limit=50))):
    times=[]
    for _ in range(5):
        t0=time.perf_counter(); fn(); times.append((time.perf_counter()-t0)*1000)
    out[label+'_hot'] = {'runs': [round(t,1) for t in times], 'p50': p50(times), 'p95': p95(times)}
print(json.dumps(out, indent=2))
