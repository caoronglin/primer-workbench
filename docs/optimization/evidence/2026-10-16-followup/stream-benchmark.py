"""隔离进程测量普通 FASTA 长行读取：固定数据、摘要一致性、P50/P95 与峰值 RSS。"""
import argparse
import hashlib
import importlib.util
import json
import math
import os
import platform
import random
import resource
import statistics
import subprocess
import sys
import time
from pathlib import Path

BASE=Path('/tmp/primer-followup-20261016')
SNAPSHOT=BASE/'snapshot'

def child(args):
    from primer3.web.genome import fasta_stream
    module=fasta_stream
    if args.implementation=='baseline':
        spec=importlib.util.spec_from_file_location('primer3.web.genome.baseline_fasta_stream',BASE/'baseline-fasta-stream.py')
        module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
    digest=hashlib.sha256();count=0
    before=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    start=time.perf_counter()
    for seqid,description,chunks in module.stream_sequences(Path(args.fasta)):
        assert seqid=='benchmark'
        for chunk in chunks:count+=len(chunk);digest.update(chunk)
    elapsed=(time.perf_counter()-start)*1000
    assert digest.hexdigest()==args.sha256
    print(json.dumps({'bytes':count,'ms':elapsed,'rss_before_kib':before,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}))

def main():
    baseline=subprocess.check_output(['git','show','HEAD:primer3/web/genome/fasta_stream.py'],cwd='/mnt/smb/t25ronglin/code/primer')
    (BASE/'baseline-fasta-stream.py').write_bytes(baseline)
    rows=[]
    table=bytes(b'ACGT'[i%4] for i in range(256))
    for size in (32*1024**2,500*1024**2):
        fasta=BASE/f'unwrapped-{size}.fa';rng=random.Random(7);digest=hashlib.sha256()
        with fasta.open('wb') as handle:
            handle.write(b'>benchmark\n')
            remaining=size
            while remaining:
                block=rng.randbytes(min(4*1024**2,remaining)).translate(table)
                digest.update(block);handle.write(block);remaining-=len(block)
            handle.write(b'\n')
        sha=digest.hexdigest()
        for implementation in ('baseline','current'):
            samples=[];failure=None
            for _ in range(5):
                command=[sys.executable,__file__,'--child','--implementation',implementation,'--fasta',str(fasta),'--sha256',sha]
                try:
                    result=subprocess.run(command,capture_output=True,text=True,check=True,timeout=60)
                    samples.append(json.loads(result.stdout))
                except (subprocess.TimeoutExpired,subprocess.CalledProcessError) as error:
                    failure=str(error);break
            row={'bytes':size,'sha256':sha,'implementation':implementation,'n':len(samples),'samples':samples,'failure':failure}
            if len(samples)==5:
                timings=[s['ms'] for s in samples]
                row.update(p50_ms=statistics.median(timings),p95_ms=sorted(timings)[math.ceil(.95*len(timings))-1],peak_rss_kib=max(s['peak_rss_kib'] for s in samples))
            rows.append(row)
        fasta.unlink()
    report={'hostname':platform.node(),'machine':platform.platform(),'python':platform.python_version(),'storage':'local /tmp tmpfs','cpu':'AMD Ryzen 7 8845HS','concurrent_load':'backend verification ran concurrently','n_per_complete_group':5,'baseline_source_sha256':hashlib.sha256(baseline).hexdigest(),'current_source_sha256':hashlib.sha256((SNAPSHOT/'primer3/web/genome/fasta_stream.py').read_bytes()).hexdigest(),'results':rows,'scope':'streaming and digest only; not upload/index end-to-end throughput'}
    (BASE/'stream-benchmark.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--child',action='store_true');parser.add_argument('--implementation');parser.add_argument('--fasta');parser.add_argument('--sha256');args=parser.parse_args()
    child(args) if args.child else main()
