"""500 MiB 实际 HTTP 上传/索引/随机访问与资源边界验收；单次功能观测非吞吐基准。"""
import hashlib
import json
import re
import threading
import time
from pathlib import Path

import httpx

BASE=Path('/tmp/primer-followup-20261016')
source=BASE/'large-input-retained.fa'
wrapped=BASE/'large-wrapped.fa'
size=500*1024**2
hash_raw=hashlib.sha256()
with source.open('rb') as input_file,wrapped.open('wb') as output:
    input_file.readline()
    header=b'>large\n';output.write(header);hash_raw.update(header)
    remaining=size
    while remaining:
        data=input_file.read(min(80*8192,remaining));assert data
        payload=b'\n'.join(data[i:i+80] for i in range(0,len(data),80))+b'\n'
        output.write(payload);hash_raw.update(payload);remaining-=len(data)
server_pid=int(re.search(r'Started server process \[(\d+)\]',(BASE/'http-server.log').read_text()).group(1))
samples=[];done=threading.Event()
def sample():
    while not done.is_set():
        text=Path(f'/proc/{server_pid}/status').read_text()
        samples.append(int(re.search(r'VmRSS:\s+(\d+)',text).group(1)))
        done.wait(.05)
thread=threading.Thread(target=sample,daemon=True);thread.start()
try:
    with httpx.Client(base_url='http://127.0.0.1:8767',trust_env=False,timeout=60) as client:
        start=time.perf_counter()
        with wrapped.open('rb') as handle:
            upload=client.post('/api/v1/genomes',files={'file':('large.fa',handle,'application/octet-stream')})
        uploaded=time.perf_counter()
        assert upload.status_code==200,upload.text
        payload=upload.json();assert payload['genome_id']==hash_raw.hexdigest()
        job_id=payload['index_job']['job_id']
        for _ in range(1200):
            job=client.get('/api/v1/jobs/'+job_id).json()
            if job['status'] in ['completed','failed','cancelled','interrupted']:break
            time.sleep(.1)
        indexed=time.perf_counter();assert job['status']=='completed',job
        info=client.get('/api/v1/genomes/'+payload['genome_id']).json()
        for position in [1,123456789,size]:
            result=client.get(f"/api/v1/genomes/{payload['genome_id']}/region",params={'seqid':'large','position':position,'upstream':99,'downstream':100})
            assert result.status_code==200,result.text
            region=result.json()
            with source.open('rb') as handle:
                header_length=len(handle.readline());handle.seek(header_length+region['start']);expected=handle.read(region['end']-region['start']).decode()
            assert region['sequence']==expected
            assert region['chromosome_length']==size
        digest=client.post('/api/v1/cloning/digest',json={'template_id':payload['genome_id'],'seqid':'large','enzymes':['EcoRI']})
        assert digest.status_code==422,digest.text
        outward=client.post('/api/v1/cloning/outward-design/jobs',json={'template_id':payload['genome_id'],'seqid':'large','operation':'linearize','start':0})
        assert outward.status_code==202
        for _ in range(100):
            task=client.get('/api/v1/jobs/'+outward.json()['job_id']).json()
            if task['status'] in ['completed','failed']:break
            time.sleep(.05)
        assert task['status']=='failed' and task['result'] is None,task
        report={'dna_bytes':size,'transport_bytes':wrapped.stat().st_size,'file_sha256':hash_raw.hexdigest(),'upload_http':upload.status_code,'index_status':job['status'],'upload_seconds':uploaded-start,'index_seconds':indexed-uploaded,'rss_before_kib':samples[0],'peak_rss_kib':max(samples),'rss_samples':len(samples),'random_access_positions_1based':[1,123456789,size],'random_access_equal':True,'saved_digest_oversize_http':digest.status_code,'saved_outward_oversize_status':task['status'],'specificity_indexes':info.get('specificity_indexes'),'scope':'one real HTTP 500 MiB functional observation; not 8 GiB capacity or cross-platform acceptance'}
        (BASE/'large-http.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
finally:
    done.set();thread.join(2)
