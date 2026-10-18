"""对正式 3.15 PyInstaller 程序做真实 HTTP 设计与 Excel 导出。"""
import io,json,random,time
from pathlib import Path
import httpx,openpyxl
B=Path('/tmp/primer315-20261017')
rng=random.Random(7);sequence=''.join(rng.choice('ACGT') for _ in range(2000))
with httpx.Client(base_url='http://127.0.0.1:8769',trust_env=False,timeout=60) as client:
 for _ in range(60):
  try:
   health=client.get('/api/v1/health')
   if health.status_code==200:break
  except httpx.TransportError:pass
  time.sleep(.1)
 assert health.status_code==200
 root=client.get('/');assert root.status_code==200 and '<!doctype html' in root.text.lower()
 response=client.post('/api/v1/design',json={'sequence':sequence,'screen_specificity':False})
 assert response.status_code==200,response.text
 result=response.json();assert result['pair_count']>0,result
 export=client.get('/api/v1/exports/'+result['job_id'],params={'format':'xlsx'})
 assert export.status_code==200,export.text
 book=openpyxl.load_workbook(io.BytesIO(export.content),read_only=True)
 rows=list(book.active.iter_rows(values_only=True));assert len(rows)==result['pair_count']+1
 headers=list(rows[0]);assert 'left_seq' in headers and 'right_seq' in headers,headers
 for row,pair in zip(rows[1:],result['pairs']):
  assert row[headers.index('left_seq')]==pair['left_seq']
  assert row[headers.index('right_seq')]==pair['right_seq']
 book.close()
 record={'runtime':'Python 3.15.0 frozen via PyInstaller 6.22.3','health_http':health.status_code,'frontend_http':root.status_code,'design_http':response.status_code,'pair_count':result['pair_count'],'xlsx_http':export.status_code,'xlsx_bytes':len(export.content),'xlsx_rows':len(rows),'primer_sequences_equal':True,'specificity_requested':False,'scope':'real localhost HTTP, Linux frozen smoke; not browser or cross-platform acceptance'}
(B/'frozen-http.json').write_text(json.dumps(record,indent=2)+'\n');print(json.dumps(record))
