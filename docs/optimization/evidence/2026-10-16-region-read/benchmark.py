"""固定 500 MiB 长行参考，独立进程比较 200 bp 随机读取，5 次/位置/版本。"""
import hashlib,importlib.util,json,math,platform,resource,statistics,subprocess,sys,time
from pathlib import Path
B=Path('/tmp/primer-followup-20261016')
FA=B/'large-input-retained.fa'
BASE=B/'package-snapshot/primer3/web/genome/fasta_stream.py'
if len(sys.argv)>1:
 from primer3.web.genome import fasta_stream as module
 impl=sys.argv[1];start=int(sys.argv[2])
 if impl=='baseline':
  spec=importlib.util.spec_from_file_location('primer3.web.genome.region_baseline',BASE)
  module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
 entry=module.FastaIndexEntry('benchmark','',524288000,11,524288000,524288001)
 before=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
 begin=time.perf_counter();result=module.read_sequence(FA,entry,start,start+200,soft_masked=True);ms=(time.perf_counter()-begin)*1000
 with FA.open('rb') as handle:
  handle.seek(11+start);assert result.encode()==handle.read(200)
 print(json.dumps({'ms':ms,'rss_before_kib':before,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'sha256':hashlib.sha256(result.encode()).hexdigest()}))
else:
 results=[]
 for pos in [0,262144000,524287800]:
  for impl in ['baseline','current']:
   samples=[]
   for _ in range(5):
    r=subprocess.run([sys.executable,__file__,impl,str(pos)],check=True,capture_output=True,text=True,timeout=60)
    samples.append(json.loads(r.stdout))
   elapsed=sorted(s['ms'] for s in samples)
   results.append({'start_0based':pos,'bases':200,'implementation':impl,'n':5,'samples':samples,'p50_ms':statistics.median(elapsed),'p95_ms':elapsed[math.ceil(.95*5)-1],'peak_rss_kib':max(s['peak_rss_kib'] for s in samples)})
 record={'machine':platform.platform(),'cpu':'AMD Ryzen 7 8845HS','python':platform.python_version(),'storage':'/tmp tmpfs','concurrent_load':'focused/backend tests may run concurrently','dataset_dna_sha256':'b7eab25431136e88f39eb310c56559a4f23b5fb8426cf0adb175de08c20c7f44','baseline_source_sha256':hashlib.sha256(BASE.read_bytes()).hexdigest(),'current_source_sha256':hashlib.sha256(Path('/mnt/smb/t25ronglin/code/primer/primer3/web/genome/fasta_stream.py').read_bytes()).hexdigest(),'results':results}
 Path('/tmp/primer-region-benchmark.json').write_text(json.dumps(record,indent=2)+'\n')
