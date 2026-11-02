"""Fresh-process A/B for chunked gzip completion: staged final vs single-pass."""
import gzip, hashlib, json, os, random, statistics, subprocess, sys
from pathlib import Path
REPO = Path('/mnt/data02/T25ronglin/code/primer')
BASE = REPO / '.tool-tmp/upload-singlepass'
PACKED = BASE / 'packed.bin'
META = BASE / 'meta.json'

if not PACKED.exists():
    size = 129 * 1024 * 1024
    bases = random.Random(7).randbytes(size).translate(bytes(b"ACGT"[v & 3] for v in range(256)))
    lines = b"\n".join(bases[off:off + 60] for off in range(0, len(bases), 60))
    plain = b">chr1 upload-singlepass\n" + lines + b"\n"
    packed = gzip.compress(plain, compresslevel=1)
    PACKED.write_bytes(packed)
    META.write_text(json.dumps({"plain_sha256": hashlib.sha256(plain).hexdigest(),
                                "plain_bytes": len(plain), "packed_bytes": len(packed),
                                "packed_sha256": hashlib.sha256(packed).hexdigest()}))

CHILD = r'''
import hashlib, json, os, resource, sys, time
from pathlib import Path
repo, base, mode = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, repo)
meta = json.load(open(Path(base) / "meta.json"))
packed = (Path(base) / "packed.bin").read_bytes()
os.environ["PRIMER_DATA_DIR"] = str(Path(base) / ("data-" + mode))
import shutil; shutil.rmtree(os.environ["PRIMER_DATA_DIR"], ignore_errors=True)
from primer3.web.storage.uploads import UploadStorage
from primer3.web.genome import bgzf as bgzf_module
real_is_bgzf_bytes = bgzf_module.is_bgzf_bytes
storage = UploadStorage()
samples = []
for _ in range(5):
    upload = storage.init_upload("bench.fasta.gz", len(packed), "application/gzip", "fasta")
    chunk = 4 * 1024 * 1024
    for index in range(0, len(packed), chunk):
        storage.write_chunk(upload["upload_id"], index // chunk, packed[index:index + chunk])
    bgzf_module.is_bgzf_bytes = (lambda head: True) if mode == "old" else real_is_bgzf_bytes
    started = time.perf_counter(); cpu_started = time.process_time()
    result = storage.complete_upload(upload["upload_id"], expected_sha256=meta["packed_sha256"])
    wall = (time.perf_counter() - started) * 1000; cpu = (time.process_time() - cpu_started) * 1000
    bgzf_module.is_bgzf_bytes = real_is_bgzf_bytes
    stored_ok = hashlib.sha256(Path(result["stored_path"]).read_bytes()).hexdigest() == meta["plain_sha256"]
    samples.append({"wall_ms": wall, "cpu_ms": cpu, "stored_ok": stored_ok,
                    "rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
print(json.dumps(samples))
'''

rounds = []
for _round in range(2):
    for mode in ("old", "new"):
        proc = subprocess.run([str(REPO / '.venv/bin/python'), '-c', CHILD, str(REPO), str(BASE), mode],
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr[-800:]
        samples = json.loads(proc.stdout.strip().splitlines()[-1])
        assert all(s["stored_ok"] for s in samples)
        rounds.append({"mode": mode, "samples": samples})

out = {"meta": json.load(open(META)), "rounds": rounds}
for mode in ("old", "new"):
    mine = [r for r in rounds if r["mode"] == mode]
    walls = [s["wall_ms"] for r in mine for s in r["samples"]]
    cpus = [s["cpu_ms"] for r in mine for s in r["samples"]]
    out[mode] = {"wall_p50_ms": round(statistics.median(walls), 1),
                 "wall_min_ms": round(min(walls), 1), "wall_max_ms": round(max(walls), 1),
                 "cpu_p50_ms": round(statistics.median(cpus), 1),
                 "rss_kib": mine[0]["samples"][0]["rss_kib"]}
out["speedup_p50"] = round(out["old"]["wall_p50_ms"] / out["new"]["wall_p50_ms"], 3)
out["cpu_ratio"] = round(out["old"]["cpu_p50_ms"] / out["new"]["cpu_p50_ms"], 3)
print(json.dumps(out, indent=2))
