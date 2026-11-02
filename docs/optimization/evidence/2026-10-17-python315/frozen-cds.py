"""冻结程序中验证默认最长 CDS，而非只核对开发环境。"""
import json,time
from pathlib import Path
import httpx
annotation=b'''##gff-version 3
chr1\t.\tgene\t1\t12\t.\t+\t.\tID=G1
chr1\t.\tmRNA\t1\t12\t.\t+\t.\tID=T1;Parent=G1
chr1\t.\tCDS\t1\t12\t.\t+\t0\tParent=T1
chr1\t.\tmRNA\t1\t9\t.\t+\t.\tID=T2;Parent=G1
chr1\t.\tCDS\t1\t9\t.\t+\t0\tParent=T2
'''
def wait(client,jobid):
 for _ in range(300):
  job=client.get('/api/v1/jobs/'+jobid).json()
  if job['status'] in ('completed','failed','cancelled'):break
  time.sleep(.05)
 assert job['status']=='completed',job
 return job['result']
with httpx.Client(base_url='http://127.0.0.1:8769',trust_env=False,timeout=60) as client:
 upload=client.post('/api/v1/genomes',files={'file':('cds.fa',b'>chr1\nATGAAATTTTAA\n','text/plain')})
 assert upload.status_code==200,upload.text
 payload=upload.json();wait(client,payload['index_job']['job_id']);genome=payload['genome_id']
 attach=client.post(f'/api/v1/genomes/{genome}/annotations',files={'file':('genes.gff3',annotation,'text/plain')},data={'annotation_type':'gff3'})
 assert attach.status_code==200,attach.text
 task=client.post(f'/api/v1/genomes/{genome}/cds/extract',json={'gene_id':'G1'})
 assert task.status_code==202,task.text
 result=wait(client,task.json()['job_id'])
 assert result['selection']=='longest_cds' and result['transcript_id']=='T1',result
 assert result['sequence']=='ATGAAATTTTAA',result
 record={'upload_http':upload.status_code,'annotation_http':attach.status_code,'cds_http':task.status_code,'selection':result['selection'],'transcript_id':result['transcript_id'],'sequence':result['sequence'],'scope':'Linux frozen real HTTP; synthetic 2-transcript GFF3 fixture'}
 Path('/tmp/primer315-20261017/frozen-cds.json').write_text(json.dumps(record,indent=2)+'\n');print(json.dumps(record))
