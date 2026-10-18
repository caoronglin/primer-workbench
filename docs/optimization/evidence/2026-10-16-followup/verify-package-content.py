from pathlib import Path
from zipfile import ZipFile
from tarfile import open as taropen
import hashlib,json
repo=Path('/mnt/smb/t25ronglin/code/primer');base=Path('/tmp/primer-followup-20261016')
files=['primer3/web/services/cloning_service.py','primer3/web/genome/fasta_stream.py']+[str(p.relative_to(repo)) for p in (repo/'primer3/web_assets').rglob('*') if p.is_file()]
with ZipFile(base/'packages/primer_web-3.9.0-cp314-cp314-linux_x86_64.whl') as wheel,taropen(base/'packages/primer_web-3.9.0.tar.gz') as sdist:
 for name in files:
  expected=(repo/name).read_bytes()
  assert wheel.read(name)==expected,name
  assert sdist.extractfile('primer_web-3.9.0/'+name).read()==expected,name
 wheel.extractall(base/'wheel-smoke')
record={'compared_files':len(files),'wheel_and_sdist_byte_identical':True,'artifacts_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (base/'packages').iterdir()}}
(base/'package-content.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record))
