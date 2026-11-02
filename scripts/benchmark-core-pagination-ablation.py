"""Compare immutable Git baselines with current core algorithms; no data rewrites."""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import platform
import random
import statistics
import subprocess
import sys
import time
import types
from pathlib import Path
from types import SimpleNamespace

from primer3 import analysis
from primer3.web.services.genome_service import GenomeService


def baseline_module(revision: str, path: str, package: str):
    source = subprocess.check_output(["git", "show", f"{revision}:{path}"], text=True)
    name = f"{package}._ablation_{Path(path).stem}"
    module = types.ModuleType(name)
    module.__package__ = package
    sys.modules[name] = module
    exec(compile(source, f"{revision}:{path}", "exec"), module.__dict__)
    return module


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def summarize(samples):
    return {"samples_ms": samples, "p50_ms": statistics.median(samples),
            "p95_ms": sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
            "n": len(samples), "p95_method": "nearest-rank"}


def paired(old, new, samples):
    measured = {"baseline": [], "optimized": []}
    expected = old()
    assert new() == expected
    for iteration in range(samples):
        order = (("baseline", old), ("optimized", new))
        if iteration % 2:
            order = order[::-1]
        for label, function in order:
            gc.collect()
            started = time.perf_counter()
            result = function()
            measured[label].append((time.perf_counter() - started) * 1000)
            assert result == expected, (label, iteration)
    return {label: summarize(values) for label, values in measured.items()} | {
        "output_sha256": digest(expected), "outputs_identical": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", default="1f01b9a")
    parser.add_argument("--samples", type=int, default=7)
    parser.add_argument("--real-genome")
    parser.add_argument("--seqid", default="chr1")
    args = parser.parse_args()
    if args.samples < 3:
        parser.error("at least three samples are required")
    old_service = baseline_module(args.baseline, "primer3/web/services/genome_service.py", "primer3.web.services").GenomeService
    old_analysis = baseline_module(args.baseline, "primer3/analysis.py", "primer3")
    results = {}
    raw = {
        "gff": [{"feature_id": f"g-{i}", "seqid": "chr1", "type": "gene", "start": i * 10 + 1,
                 "end": i * 10 + 9, "attributes": {"Name": f"gene-{i}"}} for i in range(20_000)],
        "repeat": [{"feature_id": f"r-{i}", "seqid": "chr1", "type": "repeat_region",
                    "start": i * 10 + 2, "end": i * 10 + 8} for i in range(20_000)],
    }
    services = [cls(upload_repo=SimpleNamespace()) for cls in (old_service, GenomeService)]
    for service in services:
        service._load_feature_file = lambda _gid, kind, _seqid: raw.get(kind, [])
    for label, kwargs in {
        "source_order_page": {"page": 3, "page_size": 200},
        "repeat_sorted_page": {"annotation_track": "repeat", "page": 3, "page_size": 200},
        "search_page": {"search": "gene-7", "page": 2, "page_size": 50},
    }.items():
        results[label] = paired(lambda: services[0].get_features("g", seqid="chr1", **kwargs),
                                lambda: services[1].get_features("g", seqid="chr1", **kwargs), args.samples)
        results[label]["input_sha256"] = digest(raw)
    for repeats in (2000, 8000):
        sequence = "ATG" * repeats
        results[f"orf_stop_free_{len(sequence)}bp"] = paired(
            lambda: old_analysis.find_orf_candidates(sequence), lambda: analysis.find_orf_candidates(sequence), args.samples)
        results[f"orf_stop_free_{len(sequence)}bp"]["input_sha256"] = hashlib.sha256(sequence.encode()).hexdigest()
    rng = random.Random(20261008)
    for gc_fraction in (0.25, 0.5, 0.7):
        sequence = "".join(rng.choices("ATGC", weights=[(1 - gc_fraction) / 2] * 2 + [gc_fraction / 2] * 2, k=60_000))
        label = f"orf_random_gc{gc_fraction}_60000bp"
        results[label] = paired(lambda: old_analysis.find_orf_candidates(sequence),
                                lambda: analysis.find_orf_candidates(sequence), args.samples)
        results[label]["input_sha256"] = hashlib.sha256(sequence.encode()).hexdigest()
        results[label]["observed_gc_fraction"] = (sequence.count("G") + sequence.count("C")) / len(sequence)
    if args.real_genome:
        old, new = old_service(), GenomeService()
        results["real_annotation_page"] = paired(
            lambda: old.get_features(args.real_genome, seqid=args.seqid, page=1, page_size=200),
            lambda: new.get_features(args.real_genome, seqid=args.seqid, page=1, page_size=200), args.samples)
        genome_dir = new._uploads.genome_dir(args.real_genome)
        fingerprint = hashlib.sha256()
        for kind in ("gff", "bed", "repeat", "cds"):
            directory = genome_dir / f"{kind}_features_by_seqid"
            manifest = directory / "manifest.json"
            if not manifest.exists():
                continue
            with manifest.open(encoding="utf-8") as handle:
                entry = json.load(handle).get("seqids", {}).get(args.seqid)
            if entry:
                fingerprint.update(kind.encode())
                with (directory / entry["file"]).open("rb") as handle:
                    while chunk := handle.read(1024 * 1024):
                        fingerprint.update(chunk)
        results["real_annotation_page"].update({"input_sha256": fingerprint.hexdigest(), "seqid": args.seqid,
                                                "genome_id": args.real_genome})
    print(json.dumps({"machine": platform.platform(), "python": platform.python_version(),
                      "baseline": args.baseline, "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                      "working_tree": subprocess.check_output([
                          "git", "status", "--porcelain", "--", "primer3/analysis.py",
                          "primer3/web/services/genome_service.py",
                      ], text=True).strip() or "clean", "random_seed": 20261008,
                      "scope": "service/function timings, not HTTP/browser; warm filesystem; original cache budget",
                      "results": results}, indent=2))


if __name__ == "__main__":
    main()
