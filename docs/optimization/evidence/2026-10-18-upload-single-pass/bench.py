"""Old (staged final) vs new (single-pass chunk stream) chunked gzip completion."""
import builtins, gzip, hashlib, json, os, statistics, sys, time
from io import BytesIO
from pathlib import Path

REPO = Path('/mnt/data02/T25ronglin/code/primer')
sys.path.insert(0, str(REPO))

# 129 MiB FASTA, 60-column lines, random bases (round-2 upload profile shape).
import random
size = 129 * 1024 * 1024
bases = random.Random(7).randbytes(size).translate(bytes(b"ACGT"[v & 3] for v in range(256)))
lines = b"\n".join(bases[offset:offset + 60] for offset in range(0, len(bases), 60))
plain = b">chr1 upload-singlepass\n" + lines + b"\n"
packed = gzip.compress(plain, compresslevel=1)
print(json.dumps({"plain_bytes": len(plain), "compressed_bytes": len(packed), "ratio": len(plain)/len(packed)}))

from primer3.web.storage.uploads import UploadStorage
from primer3.web.genome import bgzf as bgzf_module
from primer3.web.settings import get_settings

base = REPO / '.tool-tmp/upload-singlepass/data'
import shutil; shutil.rmtree(base, ignore_errors=True)
os.environ['PRIMER_DATA_DIR'] = str(base)
os.environ['PRIMER_MAX_UPLOAD_SIZE'] = str(512 * 1024 * 1024)

real_is_bgzf_bytes = bgzf_module.is_bgzf_bytes

def run(mode: str, storage: UploadStorage, expected: bool) -> dict:
    for path in (base / 'tmp').rglob('*'):
        if path.is_file(): path.unlink()
    upload = storage.init_upload("bench.fasta.gz", len(packed), "application/gzip", "fasta")
    chunk = 4 * 1024 * 1024
    for index in range(0, len(packed), chunk):
        storage.write_chunk(upload["upload_id"], index // chunk, packed[index:index + chunk])
    final_bytes = {"write": 0, "read": 0}
    real_open = builtins.open
    def patched(file, mode="r", *a, **k):
        handle = real_open(file, mode, *a, **k)
        try:
            is_final = os.path.basename(os.fspath(file)) == "final"
        except TypeError:
            is_final = False
        if not is_final:
            return handle
        class H:
            def write(self, data):
                final_bytes["write"] += len(data); return handle.write(data)
            def read(self, *aa):
                data = handle.read(*aa); final_bytes["read"] += len(data); return data
            def __getattr__(self, name): return getattr(handle, name)
            def __enter__(self): handle.__enter__(); return self
            def __exit__(self, *e): return handle.__exit__(*e)
        return H()
    builtins.open = patched
    bgzf_module.is_bgzf_bytes = (lambda head: True) if mode == "old" else real_is_bgzf_bytes
    try:
        t0 = time.perf_counter()
        result = storage.complete_upload(
            upload["upload_id"],
            expected_sha256=hashlib.sha256(packed).hexdigest() if expected else None,
        )
        wall = (time.perf_counter() - t0) * 1000
    finally:
        builtins.open = real_open
        bgzf_module.is_bgzf_bytes = real_is_bgzf_bytes
    stored = Path(result["stored_path"])
    digest_ok = hashlib.sha256(stored.read_bytes()).hexdigest() == hashlib.sha256(plain).hexdigest()
    return {"wall_ms": wall, "final_write_bytes": final_bytes["write"], "final_read_bytes": final_bytes["read"],
            "stored_ok": digest_ok, "file_hash_ok": result["file_hash"] == hashlib.sha256(plain).hexdigest()}

storage = UploadStorage()
out = {}
for expected in (True, False):
    key = "with_expected_hash" if expected else "without_expected_hash"
    series = {"old": [], "new": []}
    # Interleave modes so a slow patch of the machine cannot bias one arm.
    for _ in range(7):
        for mode in ("old", "new"):
            series[mode].append(run(mode, storage, expected))
    out[key] = {}
    for mode in ("old", "new"):
        samples = series[mode]
        out[key][mode] = {
            "p50_ms": round(statistics.median(s["wall_ms"] for s in samples), 1),
            "samples_ms": [round(s["wall_ms"], 1) for s in samples],
            "final_write_bytes": samples[0]["final_write_bytes"],
            "final_read_bytes": samples[0]["final_read_bytes"],
            "all_stored_ok": all(s["stored_ok"] and s["file_hash_ok"] for s in samples),
        }
    out[key]["speedup"] = round(out[key]["old"]["p50_ms"] / out[key]["new"]["p50_ms"], 3)
print(json.dumps(out, indent=2))
