import hashlib, json, os, random, statistics, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, '.')
os.environ['PRIMER_DATA_DIR'] = tempfile.mkdtemp(prefix='batch-opt-')
import pandas as pd
from primer3.web.services.batch_service import BatchService

rng = random.Random(20261018)
rows = []
for i in range(8):
    seq = ''.join(rng.choices('ACGT', k=2000))
    rows.append({'name': f'row{i}', 'sequence': seq})
table = pd.DataFrame(rows)
service = BatchService()
params = {'sequence_column': 'sequence', 'name_column': 'name', 'filename': 'batch.csv'}
service.process_batch(table.copy(), dict(params))  # warm-up
samples = []
out = None
for _ in range(3):
    t0 = time.perf_counter()
    out = service.process_batch(table.copy(), dict(params))
    samples.append((time.perf_counter() - t0) * 1000)
payload = json.dumps(out, sort_keys=True, default=str)
print(json.dumps({
    'p50_ms': round(statistics.median(samples), 1),
    'samples_ms': [round(s, 1) for s in samples],
    'rows': out.get('total_rows'), 'pairs_per_row': [len(r.get('pairs') or []) for r in out.get('rows', [])][:8],
    'sha256': hashlib.sha256(payload.encode()).hexdigest()[:16],
    'bytes': len(payload),
}, indent=2))
