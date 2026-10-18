"""Target 1 — upload completion pipeline, 128 MiB FASTA as a gzip chunked upload.

Server-side path measured (the same functions the HTTP route calls):
  init_upload -> write_chunk_file x N (pre-staged chunk files, as
  `stage_request_limited` would leave them) -> complete_upload.

Phase boundaries come from wrapping module-level functions in
primer3.web.storage.uploads at runtime (no product file is modified) plus
/proc/self/io deltas.  The inline chunk-concat loop is the residual of
complete_upload minus the wrapped phases.

Run:  .venv/bin/python .tool-tmp/perf-profile/t1_upload.py
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
# uploads_dir / tmp_dir are both properties of data_dir (settings.py:395-406),
# so one env var relocates the whole storage tree into the scratch dir.
os.environ["PRIMER_DATA_DIR"] = str(C.SCRATCH / "t1" / "data")

from primer3.web.settings import get_settings  # noqa: E402
from primer3.web.storage import uploads as U  # noqa: E402
from primer3.web.storage.uploads import UploadStorage  # noqa: E402

TARGET_BASES = 128 * 1024 * 1024
CHUNK = get_settings().chunk_size


def build_dataset() -> tuple[Path, Path]:
    data = C.SCRATCH / "t1"
    data.mkdir(parents=True, exist_ok=True)
    plain = data / "genome_128m.fa"
    gz = data / "genome_128m.fa.gz"
    if not plain.exists() or plain.stat().st_size < TARGET_BASES:
        C.write_wrapped_fasta(plain, TARGET_BASES, seqid="chr1", width=60)
    if not gz.exists():
        C.gzip_file(plain, gz)
    return plain, gz


def chunk_and_upload(storage: UploadStorage, gz: Path) -> tuple[dict, str, int]:
    total = gz.stat().st_size
    upload_id = storage.init_upload(gz.name, total, None, "fasta")["upload_id"]
    stage = C.SCRATCH / "t1" / "staged"
    stage.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(gz, "rb") as fh:
        index = 0
        while True:
            block = fh.read(CHUNK)
            if not block:
                break
            # The chunk route verifies a per-chunk digest when the client sends one.
            digest = hashlib.sha256(block).hexdigest()
            staged = stage / f"chunk-{index:06d}"
            staged.write_bytes(block)
            storage.write_chunk_file(upload_id, index, staged, digest)
            index += 1
            n += 1
    shutil.rmtree(stage, ignore_errors=True)
    return {"chunks": n, "chunk_bytes": CHUNK, "declared_bytes": total}, upload_id, n


def main() -> None:
    plain, gz = build_dataset()
    print(f"[data] plain={plain.stat().st_size/2**20:.1f} MiB  gz={gz.stat().st_size/2**20:.1f} MiB")

    storage = UploadStorage()  # honours PRIMER_UPLOADS_DIR / PRIMER_TMP_DIR

    # ---- phase instrumentation (runtime wrappers, product files untouched)
    phase_log: dict = {}
    originals = {
        "_materialize_payload": U._materialize_payload,
        "_validate_path": U._validate_path,
        "_replace_file_atomically": U._replace_file_atomically,
        "shutil_rmtree": None,
    }

    def wrap(name, fn):
        def inner(*a, **k):
            t0 = time.perf_counter()
            c0 = time.process_time()
            io0 = C.proc_io()
            try:
                return fn(*a, **k)
            finally:
                d = C.io_delta(io0, C.proc_io())
                phase_log[name] = {
                    "wall_s": round(time.perf_counter() - t0, 4),
                    "cpu_s": round(time.process_time() - c0, 4),
                    "rchar": d["rchar"], "wchar": d["wchar"],
                    "read_bytes_blockdev": d["read_bytes"], "write_bytes_blockdev": d["write_bytes"],
                }
        return inner

    U._materialize_payload = wrap("materialize_payload(gzip expand + sha256 + write)", originals["_materialize_payload"])
    U._validate_path = wrap("validate_path(_validate_plain_claimed_stream)", originals["_validate_path"])
    U._replace_file_atomically = wrap("storage_move(replace)", originals["_replace_file_atomically"])

    # ---- staging phase (excluded from complete_upload; reported separately)
    staging: dict = {}
    with C.Phase("stage_chunks(init+write_chunk_file x N)", staging):
        info, upload_id, n_chunks = chunk_and_upload(storage, gz)
    complete: dict = {}
    with C.Phase("complete_upload_total", complete):
        result = storage.complete_upload(upload_id)

    wrapped_total = sum(v["wall_s"] for v in phase_log.values())
    concat_residual = {
        "wall_s": round(complete["complete_upload_total"]["wall_s"] - wrapped_total, 4),
        "note": "complete_upload total minus materialize/validate/move = chunk concat + raw sha256 + meta.json write + rmtree",
    }

    # ---- A/B marginal cost of the fused SHA-256 inside the expansion loop
    expanded = C.SCRATCH / "t1" / "ab-expanded.bin"
    ab: dict = {}
    for label, do_hash in (("expand_only", False), ("expand_plus_sha256", True)):
        t0 = time.perf_counter()
        c0 = time.process_time()
        digest = hashlib.sha256()
        total = 0
        with open(gz, "rb") as src, open(expanded, "wb") as dst:
            import gzip as _gz

            with _gz.GzipFile(fileobj=src, mode="rb") as gsrc:
                while True:
                    chunk = gsrc.read(1 << 20)
                    if not chunk:
                        break
                    total += len(chunk)
                    dst.write(chunk)
                    if do_hash:
                        digest.update(chunk)
        ab[label] = {"wall_s": round(time.perf_counter() - t0, 4), "cpu_s": round(time.process_time() - c0, 4),
                     "bytes": total, "digest": digest.hexdigest() if do_hash else None}
    expanded.unlink(missing_ok=True)
    ab["marginal_sha256_wall_s"] = round(ab["expand_plus_sha256"]["wall_s"] - ab["expand_only"]["wall_s"], 4)

    # ---- raw sha256 throughput on the compressed bytes (chunk-concat loop cost driver)
    t0 = time.perf_counter()
    h = hashlib.sha256()
    with open(gz, "rb") as fh:
        while block := fh.read(1 << 20):
            h.update(block)
    raw_sha = {"wall_s": round(time.perf_counter() - t0, 4), "bytes": gz.stat().st_size, "digest": h.hexdigest()}

    # ---- pure I/O lower bound: read + write the compressed bytes, no hashing
    copy_dst = C.SCRATCH / "t1" / "copy.bin"
    t0 = time.perf_counter()
    with open(gz, "rb") as src, open(copy_dst, "wb") as dst:
        while block := src.read(1 << 20):
            dst.write(block)
    io_bound = round(time.perf_counter() - t0, 4)
    copy_dst.unlink(missing_ok=True)

    payload = {
        "target": "1_upload_completion_pipeline",
        "synthetic": True,
        "dataset": {
            "generator": "common.write_wrapped_fasta(seed=20261018, width=60, ACGT via random.Random.choices)",
            "uncompressed_bytes": plain.stat().st_size,
            "gzip_bytes": gz.stat().st_size,
            "gzip_level": 6,
            "sha256_of_gz": raw_sha["digest"],
        },
        "chunking": info,
        "staging_phase": staging,
        "complete_upload_total": complete,
        "wrapped_phases": phase_log,
        "chunk_concat_residual": concat_residual,
        "ab_expansion_microbench": ab,
        "raw_sha256_over_compressed": raw_sha,
        "raw_copy_lower_bound_wall_s": io_bound,
        "result_fields": {k: result[k] for k in ("file_hash", "file_size", "filename", "detected_format") if k in result},
        "compressing": bool(result.get("compressed")),
        "cache_note": "warm page cache: the gzip source was just written and the expansion target was just written; see report caveats",
    }
    C.save("t1_upload", payload)


if __name__ == "__main__":
    main()
