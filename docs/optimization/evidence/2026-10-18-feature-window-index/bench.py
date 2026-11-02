"""Byte-offset window index on real B73 chr1: first build, persisted index, HTTP latencies."""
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
WINDOWS = [(100000, 120000), (500000, 520000), (100000, 120000)]


def run():
    svc = GenomeService(upload_repo=UploadRepository(UploadStorage(REPO / 'primer-data/uploads')))
    out = {}
    for track in ('reference', 'repeat'):
        rows = []
        for start, end in WINDOWS:
            t0 = time.perf_counter()
            page = svc.get_features(
                GID, seqid='chr1', region_start=start, region_end=end,
                page=1, page_size=50, annotation_track=track,
            )
            rows.append({'window': [start, end], 'ms': round((time.perf_counter()-t0)*1000, 2),
                         'total': page['total']})
        out[track] = rows
    out['window_cache_entries'] = len(svc._window_index_cache)
    return out


print(json.dumps(run(), indent=2))
