"""Feature-partition residency on real B73 chr1: reference-track window queries, 200 vs 512 MiB."""
import json
import sys
import time
from pathlib import Path

REPO = Path('/mnt/data02/T25ronglin/code/primer')
sys.path.insert(0, str(REPO))
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage

GID = '52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11'
WINDOWS = [(1, 20000), (100000, 120000), (500000, 520000), (1000000, 1020000)]


def rss_mb():
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith('VmRSS:'):
            return round(int(line.split()[1]) / 1024, 1)
    return None


def run(cap_mb):
    svc = GenomeService(upload_repo=UploadRepository(UploadStorage(REPO / 'primer-data/uploads')))
    svc._feature_cache_max_bytes = cap_mb * 1024 * 1024
    svc._feature_cache.clear()
    rows = []
    for start, end in WINDOWS:
        t0 = time.perf_counter()
        result = svc.get_features(
            GID, seqid='chr1', region_start=start, region_end=end,
            page=1, page_size=5, annotation_track='reference',
        )
        rows.append({
            'window': [start, end],
            'ms': round((time.perf_counter() - t0) * 1000, 1),
            'total': result.get('total'),
        })
    return {
        'cap_mb': cap_mb,
        'cache_entries': len(svc._feature_cache),
        'cache_bytes_mb': round(sum(svc._feature_cache_bytes.values()) / 1024 / 1024, 1),
        'rss_after_mb': rss_mb(),
        'queries': rows,
    }


print(json.dumps({'cap_200': run(200), 'cap_512': run(512)}, indent=2))
