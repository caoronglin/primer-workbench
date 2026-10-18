from pathlib import Path
import json
import primer3
from fastapi.testclient import TestClient
from primer3.web import create_app
assert str(Path(primer3.__file__).resolve()).startswith('/tmp/primer-followup-20261016/wheel-smoke/')
assert primer3.calc_tm('ACGTACGTACGTACGTACGT')>0
with TestClient(create_app()) as client:
 health=client.get('/api/v1/health');assert health.status_code==200,health.text
 root=client.get('/');assert root.status_code==200 and '<!doctype html' in root.text.lower()
print(json.dumps({'module':primer3.__file__,'native_tm':True,'health_http':health.status_code,'frontend_http':root.status_code}))
