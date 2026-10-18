import cProfile, io, json, pstats, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path('tests').resolve()))
from benchmark.test_p1_library_scale import _build_library  # type: ignore
from primer3.web.services.genome_service import GenomeService
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.storage.uploads import UploadStorage

root = Path('.tool-tmp/list-profile-data')
if len(list(root.glob('*/*'))) < 10000:
    import shutil
    shutil.rmtree(root, ignore_errors=True)
    _build_library(root, 10000)
svc = GenomeService(UploadRepository(UploadStorage(root)))
for label in ('cold', 'hot1', 'hot2', 'hot3'):
    t0 = time.perf_counter(); gens = svc.list_genomes(); dt = (time.perf_counter()-t0)*1000
    print(label, round(dt,1), 'ms rows', len(gens))
pr = cProfile.Profile(); pr.enable(); svc.list_genomes(); pr.disable()
s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats('cumulative').print_stats(18)
print(s.getvalue())
