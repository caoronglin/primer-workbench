#!/usr/bin/env python
"""Reproducible upload-IO benchmark for the fused gzip-expansion validation.

Measured operation: ``UploadStorage.save_stream()`` on one ~128 MiB
FASTA-like gzip upload (plain header + ACGT sequence lines, compression ratio
far below the configured ``max_compression_ratio=200``).  Same dataset as the
earlier digest-fusion record (seed 20261018, 60 bp lines, 135,420,043 B
uncompressed), so the two records are directly comparable.

What is measured:
  * wall time of the whole ``save_stream`` call (transport copy, gzip
    expansion, format validation, digest computation, content-addressed store);
  * every byte read from the expanded ``*.decompressed`` payload path during
    that call, and how many times that path was opened at all (instrumented by
    wrapping ``builtins.open`` / ``Path.open`` and counting
    ``read``/``readline``/``readinto`` plus ``write`` on that path only).  The
    pre-change code validated the finished payload with one full read; the
    fused code validates it while it is decompressed, so the only surviving
    read is the 18-byte BGZF header probe in ``_is_bgzf_path``.  Writes are
    counted too, so "written exactly once, never re-read" is visible.
  * stored payload SHA-256/size, asserted against the independently computed
    digest of the uncompressed data on every trial and compared between the two
    implementations trial by trial.

Usage (from the repo root):
    # ``uploads_baseline.py`` is the byte-identical pre-change snapshot of
    # primer3/web/storage/uploads.py; trials alternate so both see the same
    # machine state.
    .venv/bin/python .tool-tmp/upload-validate-fusion/benchmark_upload_io.py \
        --label fused --trials 15 --warmup 2 \
        --baseline-module .tool-tmp/upload-validate-fusion/uploads_baseline.py

Nothing here is imported by product code; output JSON is written next to this
script (``.tool-tmp/`` is gitignored).  Run it on an otherwise idle machine.
"""
from __future__ import annotations

import argparse
import builtins
import gzip
import hashlib
import importlib.util
import json
import math
import os
import platform
import random
import shutil
import statistics
import sys
import time
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE / "data"
GZ_PATH = DATA_DIR / "benchmark.fa.gz"
DATA_META_PATH = HERE / "data-meta.json"
SCRATCH = HERE / "scratch"

# Keep every settings lookup for this process inside the benchmark scratch
# tree; set before primer3 is imported.
os.environ["PRIMER_DATA_DIR"] = str(SCRATCH / "app-data")
os.environ.setdefault("PRIMER_FASTA_INDEXER", "python")

TARGET_UNCOMPRESSED = 128 * 1024 * 1024
LINE_WIDTH = 60
BLOCK_BASES = LINE_WIDTH * 20_000
ACGT_TABLE = bytes(b"ACGT"[value & 3] for value in range(256))
HEADER = b">chr1 synthetic 128MiB upload-io benchmark\n"


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_dataset() -> dict:
    """Generate once, then reuse the exact same gzip file for every run."""
    if DATA_META_PATH.exists() and GZ_PATH.exists():
        meta = json.loads(DATA_META_PATH.read_text())
        if meta.get("compressed_sha256") == sha256_file(GZ_PATH):
            return meta

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp_gz = GZ_PATH.with_suffix(".gz.tmp")
    digest = hashlib.sha256()
    uncompressed_size = 0
    rng = random.Random(20261018)
    started = time.perf_counter()
    with tmp_gz.open("wb") as raw, gzip.GzipFile(
        fileobj=raw, mode="wb", compresslevel=1, mtime=0
    ) as packed:
        packed.write(HEADER)
        digest.update(HEADER)
        uncompressed_size += len(HEADER)
        while uncompressed_size < TARGET_UNCOMPRESSED:
            bases = rng.randbytes(BLOCK_BASES).translate(ACGT_TABLE)
            text = b"\n".join(
                bases[offset:offset + LINE_WIDTH]
                for offset in range(0, len(bases), LINE_WIDTH)
            ) + b"\n"
            packed.write(text)
            digest.update(text)
            uncompressed_size += len(text)
    os.replace(tmp_gz, GZ_PATH)
    meta = {
        "generator": __file__,
        "seed": 20261018,
        "line_width": LINE_WIDTH,
        "uncompressed_size": uncompressed_size,
        "uncompressed_sha256": digest.hexdigest(),
        "compressed_size": GZ_PATH.stat().st_size,
        "compressed_sha256": sha256_file(GZ_PATH),
        "compression_ratio": uncompressed_size / GZ_PATH.stat().st_size,
        "generation_seconds": round(time.perf_counter() - started, 3),
    }
    DATA_META_PATH.write_text(json.dumps(meta, indent=2))
    return meta


class _CountingHandle:
    """Transparent binary-file proxy counting bytes and opens on one payload."""

    __slots__ = ("_handle", "_counter", "_writing")

    def __init__(self, handle, counter: dict, writing: bool):
        self._handle = handle
        self._counter = counter
        self._writing = writing

    def read(self, *args):
        data = self._handle.read(*args)
        if not self._writing:
            self._counter["read_bytes"] += len(data)
        return data

    def readline(self, *args):
        data = self._handle.readline(*args)
        if not self._writing:
            self._counter["read_bytes"] += len(data)
        return data

    def readinto(self, buffer):
        count = self._handle.readinto(buffer)
        if count and not self._writing:
            self._counter["read_bytes"] += count
        return count

    def write(self, data):
        written = self._handle.write(data)
        if self._writing:
            self._counter["write_bytes"] += len(data)
        return written

    def __enter__(self):
        self._handle.__enter__()
        return self

    def __exit__(self, *exc_info):
        return self._handle.__exit__(*exc_info)

    def __getattr__(self, name):
        return getattr(self._handle, name)


@contextmanager
def count_expanded_payload_reads():
    """Count opens and bytes on any path whose name ends in ``.decompressed``."""
    counter = {"read_bytes": 0, "write_bytes": 0, "read_opens": 0, "write_opens": 0}
    real_open = builtins.open
    real_path_open = Path.open

    def is_expanded_payload(file) -> bool:
        try:
            return os.fspath(file).endswith(".decompressed")
        except TypeError:
            return False

    def reading_mode(mode: str) -> bool:
        return "r" in mode or "+" in mode

    def wrap(handle, file, mode):
        if not is_expanded_payload(file):
            return handle
        writing = not reading_mode(mode)
        counter["write_opens" if writing else "read_opens"] += 1
        return _CountingHandle(handle, counter, writing)

    def patched_open(file, mode="r", *args, **kwargs):
        return wrap(real_open(file, mode, *args, **kwargs), file, mode)

    def patched_path_open(self, mode="r", *args, **kwargs):
        return wrap(real_path_open(self, mode, *args, **kwargs), self, mode)

    builtins.open = patched_open
    Path.open = patched_path_open
    try:
        yield counter
    finally:
        builtins.open = real_open
        Path.open = real_path_open


def load_module(label: str, source: Path, module_name: str):
    import primer3.web.storage  # noqa: F401  # parent package for relative imports

    spec = importlib.util.spec_from_file_location(module_name, source)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    module.__benchmark_label__ = label
    module.__benchmark_source__ = str(source)
    return module


def summarize(samples: list[float]) -> dict:
    ordered = sorted(samples)
    return {
        "n": len(ordered),
        "p50": statistics.median(ordered),
        "p95": ordered[math.ceil(0.95 * len(ordered)) - 1],
        "mean": statistics.fmean(ordered),
        "min": ordered[0],
        "max": ordered[-1],
        "stdev": statistics.stdev(ordered) if len(ordered) > 1 else 0.0,
    }


def run_trial(module, implementation: str, trial: int, data: dict) -> dict:
    root = SCRATCH / f"trial-{implementation}-{trial}"
    shutil.rmtree(root, ignore_errors=True)
    storage = module.UploadStorage(root / "uploads")
    try:
        with open(GZ_PATH, "rb") as source, count_expanded_payload_reads() as read_counter:
            started = time.perf_counter()
            result = storage.save_stream(
                "benchmark.fa.gz", source, "application/gzip", "fasta"
            )
            wall_seconds = time.perf_counter() - started

        stored_path = Path(result["stored_path"])
        stored_sha256 = sha256_file(stored_path)
        stored_size = stored_path.stat().st_size
        expected_sha256 = data["uncompressed_sha256"]
        expected_size = data["uncompressed_size"]
        assert result["file_hash"] == expected_sha256, result["file_hash"]
        assert stored_sha256 == expected_sha256, stored_sha256
        assert stored_size == expected_size, (stored_size, expected_size)
        assert result["file_size"] == expected_size, result["file_size"]
        assert result["compressed_file_size"] == data["compressed_size"]
        assert result["raw_file_hash"] == data["compressed_sha256"]
        assert result["detected_format"] == "fasta"
        assert result["filename"] == "benchmark.fa"

        expanded_bytes = read_counter["read_bytes"]
        return {
            "implementation": implementation,
            "trial": trial,
            "wall_ms": wall_seconds * 1000.0,
            "expanded_read_bytes": expanded_bytes,
            "expanded_full_passes": expanded_bytes / expected_size,
            "expanded_read_opens": read_counter["read_opens"],
            "expanded_write_opens": read_counter["write_opens"],
            "expanded_write_bytes": read_counter["write_bytes"],
            "file_hash": result["file_hash"],
            "stored_sha256": stored_sha256,
            "stored_size": stored_size,
            "raw_file_hash": result["raw_file_hash"],
            "compressed_file_size": result["compressed_file_size"],
            "created_directory": result.get("created_directory"),
        }
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True, help="results file suffix, e.g. before/after")
    parser.add_argument("--trials", type=int, default=9)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument(
        "--baseline-module",
        type=Path,
        default=None,
        help="frozen pre-change uploads.py; when given, alternate it with current code",
    )
    args = parser.parse_args()
    if args.trials < 5:
        parser.error("--trials must be >= 5 for a P95")

    data = ensure_dataset()
    if data["compression_ratio"] >= 200:
        parser.error(f"dataset compression ratio {data['compression_ratio']:.2f} is not below 200")
    print(json.dumps({"dataset": data}, indent=2))

    import primer3.web.storage.uploads as current

    implementations = [("current", current)]
    if args.baseline_module is not None:
        implementations = [
            (
                "baseline",
                load_module(
                    "baseline",
                    args.baseline_module.resolve(),
                    "primer3.web.storage.uploads_baseline",
                ),
            ),
            ("fused", current),
        ]

    for name, module in implementations:
        for warmup in range(args.warmup):
            trial = run_trial(module, name, -(warmup + 1), data)
            print(f"warmup {name}: {trial['wall_ms']:.1f} ms, "
                  f"{trial['expanded_full_passes']:.3f} expanded-payload passes")

    samples: dict[str, list[dict]] = {name: [] for name, _ in implementations}
    identity_mismatches: list[str] = []
    for index in range(args.trials):
        order = implementations if index % 2 == 0 else list(reversed(implementations))
        for name, module in order:
            trial = run_trial(module, name, index, data)
            samples[name].append(trial)
            print(
                f"{args.label} {name} trial {index}: {trial['wall_ms']:.1f} ms, "
                f"expanded reads {trial['expanded_read_bytes']} B "
                f"({trial['expanded_full_passes']:.3f} passes, "
                f"{trial['expanded_read_opens']} read open(s) / "
                f"{trial['expanded_write_opens']} write open(s)), "
                f"sha {trial['stored_sha256'][:16]}..."
            )
        # The two implementations must publish byte-identical content.
        for name, _ in implementations:
            for other, _ in implementations:
                if name >= other:
                    continue
                left = next(item for item in samples[name] if item["trial"] == index)
                right = next(item for item in samples[other] if item["trial"] == index)
                if (left["stored_sha256"], left["stored_size"], left["file_hash"]) != (
                    right["stored_sha256"],
                    right["stored_size"],
                    right["file_hash"],
                ):
                    identity_mismatches.append(
                        f"trial {index}: {name} vs {other} stored different content"
                    )

    if identity_mismatches:
        raise AssertionError("; ".join(identity_mismatches))

    summaries = {}
    for name, trials in samples.items():
        summaries[name] = {
            "wall_ms": summarize([item["wall_ms"] for item in trials]),
            "expanded_full_passes": summarize(
                [item["expanded_full_passes"] for item in trials]
            ),
            "expanded_read_bytes": summarize(
                [float(item["expanded_read_bytes"]) for item in trials]
            ),
            "expanded_read_opens": summarize(
                [float(item["expanded_read_opens"]) for item in trials]
            ),
            "expanded_write_opens": summarize(
                [float(item["expanded_write_opens"]) for item in trials]
            ),
            "expanded_write_bytes": summarize(
                [float(item["expanded_write_bytes"]) for item in trials]
            ),
        }

    if len(implementations) == 2:
        left, right = (samples[name] for name, _ in implementations)
        deltas = [
            a["wall_ms"] - b["wall_ms"] for a, b in zip(sorted(left, key=lambda i: i["trial"]), sorted(right, key=lambda i: i["trial"]))
        ]
        summaries["paired_delta_ms"] = {
            "definition": "implementation[0] minus implementation[1] per alternating pair",
            "implementations": [name for name, _ in implementations],
            **summarize(deltas),
            "faster_pairs": sum(1 for value in deltas if value < 0),
            "pairs": len(deltas),
        }

    machine = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_model": next(
            (
                line.split(":", 1)[1].strip()
                for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")
            ),
            "unknown",
        ),
        "python": platform.python_version(),
        "storage": str(SCRATCH),
        "block_size": os.statvfs(SCRATCH).f_bsize if SCRATCH.exists() else None,
    }
    payload = {
        "label": args.label,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "machine": machine,
        "dataset": data,
        "trials": args.trials,
        "warmup": args.warmup,
        "mode": "alternating" if args.baseline_module else "independent",
        "implementations": {
            name: {"source": getattr(module, "__benchmark_source__", "primer3.web.storage.uploads")}
            for name, module in implementations
        },
        "summaries": summaries,
        "samples": samples,
    }
    output = HERE / f"results-{args.label}.json"
    output.write_text(json.dumps(payload, indent=2))
    print(json.dumps({"summaries": summaries}, indent=2))
    print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
