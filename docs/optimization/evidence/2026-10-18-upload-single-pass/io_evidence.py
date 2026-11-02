"""Kernel-level /proc/self/io evidence: staged final vs single-pass chunked gzip."""
import gzip, hashlib, json, random, shutil, statistics, subprocess, sys
from pathlib import Path
REPO = Path('/mnt/data02/T25ronglin/code/primer')
BASE = REPO / '.tool-tmp/upload-io'
PACKED = BASE / 'packed.bin'

if not PACKED.exists():
    size = 129 * 1024 * 1024
    bases = random.Random(7).randbytes(size).translate(bytes(b"ACGT"[v & 3] for v in range(256)))
    lines = b"\n".join(bases[off:off + 60] for off in range(0, len(bases), 60))
    plain = b">chr1 upload-singlepass\n" + lines + b"\n"
    packed = gzip.compress(plain, compresslevel=1)
    PACKED.write_bytes(packed)
    (BASE / 'meta.json').write_text(json.dumps({"packed_sha256": hashlib.sha256(packed).hexdigest()}))

CHILD = r'''
import json, os, sys
from pathlib import Path
repo, base, mode, expected = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1"
sys.path.insert(0, repo)
meta = json.load(open(Path(base) / "meta.json"))
packed = (Path(base) / "packed.bin").read_bytes()
os.environ["PRIMER_DATA_DIR"] = str(Path(base) / ("data-" + mode + ("-h" if expected else "-n")))
import shutil; shutil.rmtree(os.environ["PRIMER_DATA_DIR"], ignore_errors=True)
from primer3.web.storage.uploads import UploadStorage
from primer3.web.genome import bgzf as bgzf_module
real_is_bgzf_bytes = bgzf_module.is_bgzf_bytes
storage = UploadStorage()

def io_counters():
    values = {}
    for line in Path("/proc/self/io").read_text().splitlines():
        key, _, value = line.partition(": ")
        values[key] = int(value)
    return values

samples = []
for _ in range(3):
    upload = storage.init_upload("bench.fasta.gz", len(packed), "application/gzip", "fasta")
    chunk = 4 * 1024 * 1024
    for index in range(0, len(packed), chunk):
        storage.write_chunk(upload["upload_id"], index // chunk, packed[index:index + chunk])
    bgzf_module.is_bgzf_bytes = (lambda head: True) if mode == "old" else real_is_bgzf_bytes
    before = io_counters()
    result = storage.complete_upload(
        upload["upload_id"], expected_sha256=meta["packed_sha256"] if expected else None
    )
    after = io_counters()
    bgzf_module.is_bgzf_bytes = real_is_bgzf_bytes
    samples.append({"wchar": after["wchar"] - before["wchar"], "rchar": after["rchar"] - before["rchar"],
                    "write_bytes": after["write_bytes"] - before["write_bytes"]})
print(json.dumps(samples))
'''

out = {}
for expected in (True, False):
    key = "with_expected_hash" if expected else "without_expected_hash"
    out[key] = {}
    for mode in ("old", "new"):
        proc = subprocess.run([str(REPO / '.venv/bin/python'), '-c', CHILD, str(REPO), str(BASE), mode, "1" if expected else "0"],
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr[-800:]
        samples = json.loads(proc.stdout.strip().splitlines()[-1])
        out[key][mode] = {name: round(statistics.median(s[name] for s in samples)) for name in ("wchar", "rchar", "write_bytes")}
        out[key][mode]["samples"] = samples
print(json.dumps(out, indent=2))
