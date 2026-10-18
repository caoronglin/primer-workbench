import concurrent.futures,hashlib,json,os,statistics,subprocess,time
from pathlib import Path
import httpx
base='http://127.0.0.1:18767'; folder=Path('/tmp/primer-closeout-20261015')
env=dict(os.environ,PRIMER_DATA_DIR=str(folder/'admission-data'),PRIMER_MAX_WORKERS='1',PRIMER_JOB_QUEUE_SIZE='1',PRIMER_CHUNK_SIZE='1024',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
for key in ['ALL_PROXY','all_proxy','HTTP_PROXY','http_proxy','HTTPS_PROXY','https_proxy']:env.pop(key,None)
log=(folder/'admission-server.log').open('w')
process=subprocess.Popen(['python3','-m','uvicorn','primer3.web.app:create_app','--factory','--loop','asyncio','--host','127.0.0.1','--port','18767','--log-level','warning'],cwd=folder/'snapshot',env=env,stdout=log,stderr=subprocess.STDOUT)
try:
 with httpx.Client(base_url=base,timeout=30,trust_env=False) as c:
  for _ in range(120):
   try:
    if c.get('/api/v1/health').status_code==200:break
   except httpx.TransportError:pass
   if process.poll() is not None:raise RuntimeError('server exited')
   time.sleep(.5)
  else:raise RuntimeError('server timeout')
  def wait_job(identity):
   for _ in range(300):
    j=c.get('/api/v1/jobs/'+identity).json()
    if j['status'] in {'completed','failed','cancelled','interrupted'}:return j
    time.sleep(.1)
   raise RuntimeError('job timeout')
  p=c.post('/api/v1/genomes',files={'file':('pressure.fa',b'>chr1\nATG\n','text/plain')});p.raise_for_status();p=p.json();gid=p['genome_id']
  assert wait_job(p['index_job']['job_id'])['status']=='completed'
  annotation='##gff-version 3\n'+''.join(f'chr1\ttest\tCDS\t1\t3\t.\t+\t0\tgene_id=background{i};transcript_id=t{i}\n' for i in range(20000))
  r=c.post(f'/api/v1/genomes/{gid}/annotations',files={'file':('pressure.gff3',annotation.encode(),'text/plain')});r.raise_for_status()
  def submit(i):
   t=time.perf_counter();r=c.post(f'/api/v1/genomes/{gid}/cds/extract',json={'gene_id':f'missing{i}'});return r.status_code,(time.perf_counter()-t)*1000,r.json()
  with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:rows=list(pool.map(submit,range(64)))
  counts={str(code):sum(item[0]==code for item in rows) for code in {item[0] for item in rows}}
  assert set(counts)<={'202','429'} and int(counts.get('429',0))>0 and int(counts.get('202',0))>0,counts
  for status,_,body in rows:
   if status==202:
    j=wait_job(body['job_id']);assert j['status']=='failed' and j.get('result') is None,j
   else:assert body['error']['code']=='job_queue_full',body
  oversized=[]
  for _ in range(5):
   init=c.post('/api/v1/uploads',data={'filename':'large.fa','file_size':1025});init.raise_for_status();uid=init.json()['upload_id']
   r=c.post(f'/api/v1/uploads/{uid}/chunks?chunk_index=0',content=b'A'*1025)
   assert r.status_code==413,r.text
   oversized.append(r.status_code)
   assert c.delete('/api/v1/uploads/'+uid).json()['deleted']
  times=sorted(t for _,t,_ in rows)
  print(json.dumps({'status':'passed','requests':64,'parallel_clients':16,'max_workers':1,'queue_size':1,'statuses':counts,'submit_p50_ms':round(statistics.median(times),2),'submit_p95_ms':round(times[60],2),'oversized_chunk_statuses':oversized,'chunk_size':1024,'annotation_sha256':hashlib.sha256(annotation.encode()).hexdigest(),'annotation_bytes':len(annotation.encode()),'annotation_rows':20000,'scope':'synthetic HTTP queue saturation and 413 boundary; not default-capacity production load'},indent=2))
finally:
 process.terminate()
 try:process.wait(timeout=10)
 except subprocess.TimeoutExpired:process.kill();process.wait()
 log.close()
