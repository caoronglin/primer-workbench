import json,httpx
base='http://127.0.0.1:18765';gid='6740da29c168d79d7a99bf4266e431a20ed8f203578e9dc32a110140990300de'
with httpx.Client(base_url=base,trust_env=False,timeout=30) as c:
 r=c.post(f'/api/v1/genomes/{gid}/repeat-annotations',files={'file':('repeat.gff3',b'##gff-version 3\nchr1\ttest\trepeat_region\t5\t10\t.\t+\t.\tID=TE1\n','text/plain')});r.raise_for_status()
 checks=[]
 for track in ['repeat','te']:
  for start,end,count in [(4,4,0),(5,5,1),(10,10,1),(11,11,0)]:
   r=c.get(f'/api/v1/genomes/{gid}/features',params={'track':track,'start':start,'end':end});r.raise_for_status();p=r.json();assert len(p['items'])==count,(track,start,p);checks.append({'track':track,'start':start,'end':end,'items':len(p['items'])})
 assert c.get(f'/api/v1/genomes/{gid}/features',params={'track':'reference'}).json()['total']==5
 print(json.dumps({'status':'passed','intervals':'1-based-inclusive','seqid_omitted':True,'checks':checks,'reference_feature_count_unchanged':5},indent=2))
