import hashlib,json,platform,statistics,time,tracemalloc
from pathlib import Path
from primer3.web.genome.gene_cds import extract_gene_cds
from primer3.web.genome.feature_store import iter_feature_json
p=Path('/tmp/primer-closeout-20261015/cds-benchmark-features.json')
with p.open('w') as f:
 f.write('{"features":[')
 for i in range(20000):
  if i:f.write(',')
  json.dump({'type':'CDS','seqid':'chr1','start':1,'end':3,'strand':'+','phase':'0','attributes':{'gene_id':f'background{i}','transcript_id':f't{i}'}},f)
 f.write(',')
 json.dump({'type':'CDS','seqid':'chr1','start':1,'end':3,'strand':'+','phase':'0','attributes':{'gene_id':'target','transcript_id':'selected'}},f)
 f.write(']}')
def run():
 result=extract_gene_cds(lambda:iter_feature_json(p),lambda seqid,start,end:'ATG'[start:end],{'chr1':3},'target')
 assert result['sequence']=='ATG'
run()
times=[]
for _ in range(10):
 begin=time.perf_counter();run();times.append((time.perf_counter()-begin)*1000)
tracemalloc.start();run();_,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
report={'machine':platform.node(),'platform':platform.platform(),'python':platform.python_version(),'dataset_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'annotation_bytes':p.stat().st_size,'rows':20001,'warmups':1,'samples':len(times),'milliseconds':times,'p50_ms':statistics.median(times),'p95_ms':sorted(times)[-1],'p95_method':'nearest rank ceil(0.95*n)','tracemalloc_peak_bytes':peak,'scope':'synthetic local file; warm OS cache; target CDS only; not whole-genome extraction benchmark'}
print(json.dumps(report,ensure_ascii=False,indent=2))
