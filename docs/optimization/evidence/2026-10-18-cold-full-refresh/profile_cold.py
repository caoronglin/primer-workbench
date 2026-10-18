import cProfile, io, pstats, sys
from pathlib import Path
REPO = Path('/mnt/data02/T25ronglin/code/primer')
sys.path.insert(0, str(REPO))
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage
svc = GenomeService(UploadRepository(UploadStorage(REPO / '.tool-tmp/list-cold/data')))
pr = cProfile.Profile(); pr.enable(); rows = svc.list_genomes(); pr.disable()
print('rows', len(rows))
s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats('cumulative').print_stats(18); print(s.getvalue())
