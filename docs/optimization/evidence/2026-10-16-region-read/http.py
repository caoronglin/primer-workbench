"""经生产 API 上传长行模板，核对首/中/尾的区间序列与坐标。"""
from pathlib import Path
import hashlib,json,time
from fastapi.testclient import TestClient
from primer3.web import create_app
sequence=b'acGT'*262144
rows=[]
with TestClient(create_app()) as client:
 upload=client.post('/api/v1/genomes',files={'file':('regions.fa',b'>one\n'+sequence+b'\n>two\nTTAA\n','text/plain')})
 assert upload.status_code==200,upload.text
 obj=upload.json();jobid=obj['index_job']['job_id']
 for _ in range(2000):
  job=client.get('/api/v1/jobs/'+jobid).json()
  if job['status'] in ('completed','failed'):break
  time.sleep(.05)
 assert job['status']=='completed',job
 for position in (1,524288,len(sequence)):
  response=client.get('/api/v1/genomes/'+obj['genome_id']+'/region',params={'seqid':'one','position':position,'upstream':99,'downstream':100})
  assert response.status_code==200,response.text
  region=response.json();expected=sequence[region['start']:region['end']].decode().upper()
  assert region['sequence']==expected,region
  assert region['chromosome_length']==len(sequence)
  rows.append({'position_1based':position,'start_0based':region['start'],'end_0based_exclusive':region['end'],'equal':True})
record={'upload_http':upload.status_code,'index_status':job['status'],'dna_sha256':hashlib.sha256(sequence).hexdigest(),'dna_bytes':len(sequence),'regions':rows,'transport':'production API via TestClient; not real browser or external HTTP server'}
Path('/tmp/primer-region-http.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record))
