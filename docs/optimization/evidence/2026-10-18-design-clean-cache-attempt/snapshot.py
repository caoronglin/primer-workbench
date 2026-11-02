import hashlib, json, os, random, sys, tempfile
from pathlib import Path
sys.path.insert(0, '.')
os.environ['PRIMER_DATA_DIR'] = tempfile.mkdtemp(prefix='design-snapshot-')
from primer3.web.services.design_service import DesignService
seq = ''.join(random.Random(20261018).choices('ACGT', k=2000))
service = DesignService()
result = service.design({'sequence': seq, 'sequence_id': 'perf-template', 'sequence_name': 'Perf 2kb'})
json.dump(result, open(sys.argv[1], 'w'), sort_keys=True, default=str)
print('keys', len(result), 'pairs', len(result.get('pairs') or []), 'sha256', hashlib.sha256(json.dumps(result, sort_keys=True, default=str).encode()).hexdigest()[:16])
