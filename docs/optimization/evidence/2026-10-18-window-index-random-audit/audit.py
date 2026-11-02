"""Randomized window-index vs full-partition equivalence on real B73 chr1."""
import json
import random
import sys
import time
from pathlib import Path

REPO = Path('/mnt/data02/T25ronglin/code/primer')
sys.path.insert(0, str(REPO))
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage

GID = '52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11'
svc = GenomeService(upload_repo=UploadRepository(UploadStorage(REPO / 'primer-data/uploads')))
svc._feature_cache_max_bytes = 1024 * 1024 * 1024
length = svc._load_index(GID)[0].get_entry('chr1').length
rng = random.Random(20261018)
windows = [
    (1, 1), (1, 5000), (length - 1, length), (length - 5000, length),
    (100000, 100000), (99999, 100001), (500000, 520000),
]
for _ in range(100):
    start = rng.randint(1, max(1, length - 2000))
    span = rng.choice([1, 2, 50, 500, 2000, 10000, 100000])
    windows.append((start, min(length, start + span)))

def query(start, end, track, full):
    original = svc._load_feature_window
    if full:
        svc._load_feature_window = lambda *a, **k: None
    try:
        t0 = time.perf_counter()
        page = svc.get_features(GID, seqid='chr1', region_start=start, region_end=end,
                                page=1, page_size=50, annotation_track=track,
                                include_ancestors=True)
        return page, (time.perf_counter() - t0) * 1000
    finally:
        svc._load_feature_window = original

out = {'dataset': 'B73 chr1 real annotation', 'windows': len(windows), 'tracks': {}, 'mismatches': []}
for track in ('reference', 'repeat'):
    rows = []
    for start, end in windows:
        fast, fast_ms = query(start, end, track, False)
        slow, slow_ms = query(start, end, track, True)
        fast_ids = [item['feature_id'] for item in fast['items']]
        slow_ids = [item['feature_id'] for item in slow['items']]
        same = fast['total'] == slow['total'] and fast_ids == slow_ids
        rows.append({'window': [start, end], 'same': same, 'fast_ms': round(fast_ms, 2), 'slow_ms': round(slow_ms, 2),
                     'fast_total': fast['total'], 'slow_total': slow['total']})
        if not same:
            out['mismatches'].append({'track': track, 'window': [start, end], 'fast': fast['total'], 'slow': slow['total']})
    out['tracks'][track] = {
        'queries': len(rows),
        'all_same': all(row['same'] for row in rows),
        'fast_p50_ms': round(sorted(r['fast_ms'] for r in rows)[len(rows)//2], 2),
        'slow_p50_ms': round(sorted(r['slow_ms'] for r in rows)[len(rows)//2], 2),
        'max_total': max(r['fast_total'] for r in rows),
        'rows': rows,
    }
print(json.dumps(out, indent=2))
