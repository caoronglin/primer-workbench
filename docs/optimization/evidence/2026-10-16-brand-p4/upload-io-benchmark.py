import gzip
import hashlib
import importlib.util
import json
import math
import os
import platform
import random
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from primer3.web.storage import uploads as current

# Read the exact baseline implementation into an isolated module, never alter the worktree.
source = subprocess.check_output(['git', 'show', 'HEAD:primer3/web/storage/uploads.py'], cwd='/mnt/smb/t25ronglin/code/primer', text=True)
baseline_path = Path('/tmp/primer-next-20261016/baseline-uploads.py')
baseline_path.write_text(source)
spec = importlib.util.spec_from_file_location('primer3.web.storage.baseline_uploads', baseline_path)
baseline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(baseline)
results = []
for size in (256 * 1024, 4 * 1024 * 1024, 32 * 1024 * 1024):
    payload = b'>benchmark\n' + random.Random(7).randbytes(size).translate(bytes.maketrans(bytes(range(256)), bytes(b'ACGT'[i % 4] for i in range(256)))) + b'\n'
    for kind in ('plain', 'gzip', 'bgzf'):
        raw = payload if kind == 'plain' else gzip.compress(payload, compresslevel=1)
        if kind == 'bgzf':
            from Bio.bgzf import BgzfWriter
            with tempfile.TemporaryDirectory() as bgzf_root:
                bgzf_path = Path(bgzf_root) / 'reference.fa.gz'
                with BgzfWriter(str(bgzf_path), 'wb') as writer:
                    writer.write(payload)
                raw = bgzf_path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        for name, module in [('baseline', baseline), ('stream_hash', current)]:
            times = []
            hash_bytes = []
            with tempfile.TemporaryDirectory(prefix='primer-upload-bench-') as root:
                root = Path(root)
                module.get_settings = lambda: SimpleNamespace(uploads_dir=root/'uploads',tmp_dir=root/'tmp',max_upload_size=1024**3,chunk_size=4*1024**2,max_expanded_size=1024**3,max_compression_ratio=1000)
                original = module._sha256_file
                count = [0]
                def measured(stream, *args, **kwargs):
                    class Meter:
                        def read(self, n):
                            block = stream.read(n)
                            count[0] += len(block)
                            return block
                        def seek(self, *args): return stream.seek(*args)
                    return original(Meter(), *args, **kwargs)
                module._sha256_file = measured
                for i in range(5):
                    store = module.UploadStorage(root / f'uploads-{i}')
                    upload = store.init_upload('benchmark.fa.gz' if kind != 'plain' else 'benchmark.fa',len(raw))
                    for index, offset in enumerate(range(0,len(raw),4*1024**2)):
                        store.write_chunk(upload['upload_id'], index, raw[offset:offset+4*1024**2])
                    count[0] = 0
                    start = time.perf_counter()
                    report = store.complete_upload(upload['upload_id'],digest)
                    times.append((time.perf_counter()-start)*1000)
                    hash_bytes.append(count[0])
                    assert report['file_hash'] == hashlib.sha256(raw if kind == 'bgzf' else payload).hexdigest()
                module._sha256_file = original
            results.append({'bytes':len(payload),'transport_bytes':len(raw),'kind':kind,'implementation':name,'sha256':hashlib.sha256(payload).hexdigest(),'n':5,'p50_ms':statistics.median(times),'p95_ms':sorted(times)[math.ceil(.95*len(times))-1],'extra_hash_read_bytes':hash_bytes})
print(json.dumps({'machine':platform.platform(),'python':platform.python_version(),'cpu':platform.processor(),'storage':'local /tmp','results':results},indent=2))
