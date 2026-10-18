"""TTL=30 vs TTL=0 on the real tobacco reference, plus index-cache memory footprint."""
import json, os, sys, time
from pathlib import Path
REPO = Path('/mnt/data02/T25ronglin/code/primer')
sys.path.insert(0, str(REPO))
TOBACCO = 'dd3af60fd17f4c4c0a50d0d0e849ea6c226b6732b0f8b80836192fe7fc85c1ec'
B73 = '52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11'
SOY = 'fdc8c5db423929d9a959505284c21d82e9834ee90679636a786c26d13525ee2b'

def make_service(ttl=None):
    if ttl is not None:
        os.environ['PRIMER_INDEX_CACHE_TTL_SECONDS'] = str(ttl)
    else:
        os.environ.pop('PRIMER_INDEX_CACHE_TTL_SECONDS', None)
    from primer3.web.repositories.upload_repository import UploadRepository
    from primer3.web.services.genome_service import GenomeService
    from primer3.web.storage.uploads import UploadStorage
    return GenomeService(upload_repo=UploadRepository(UploadStorage(REPO / 'primer-data/uploads')))

def timed(service, genome_id, seqid):
    t0 = time.perf_counter()
    seq = service.read_sequence_region(genome_id, seqid, 0, 200)
    return round((time.perf_counter() - t0) * 1000, 2), seq

out = {'tobacco_ttl30': {}, 'tobacco_ttl0': {}, 'memory': {}}
service = make_service(30)
out['tobacco_ttl30']['first_ms'], out['tobacco_ttl30']['seq'] = timed(service, TOBACCO, 'Chr01')
out['tobacco_ttl30']['second_ms'], _ = timed(service, TOBACCO, 'Chr01')

service0 = make_service(0)
out['tobacco_ttl0']['first_ms'], out['tobacco_ttl0']['seq'] = timed(service0, TOBACCO, 'Chr01')
out['tobacco_ttl0']['second_ms'], _ = timed(service0, TOBACCO, 'Chr01')
out['tobacco_ttl0']['cache_entries'] = len(service0._index_cache)

# memory footprint of cached FastaIndex objects for all real genomes
cache_service = make_service(30)
for gid, sid in ((B73, 'chr1'), (TOBACCO, 'Chr01'), (SOY, 'Gm01')):
    timed(cache_service, gid, sid)
total = 0
for key, (ts, index, fasta) in cache_service._index_cache.items():
    size = sys.getsizeof(index) + sys.getsizeof(index.entries)
    size += sum(sys.getsizeof(entry) for entry in index.entries.values())
    size += sum(sys.getsizeof(k) + sys.getsizeof(v) for k, v in index.entries.items())
    out['memory'][key[0][:8]] = {'entries': len(index.entries), 'approx_bytes': size}
    total += size
out['memory']['total_approx_bytes'] = total
print(json.dumps(out, indent=2, default=str))
