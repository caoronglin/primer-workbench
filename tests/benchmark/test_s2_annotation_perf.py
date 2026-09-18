"""C2: recalibrated annotation performance baseline.

Metric naming per closeout plan C07:
- `python_alloc_peak_bytes` — tracemalloc peak of Python object allocation.
  It is NOT process RSS.
- First-deserialization runs are labeled `first_load`; the OS page cache is
  not controlled, so results are not a pure cold-storage number.
- Service-level timing uses the same GenomeService instance across hot
  samples and distinguishes hit/miss; direct partition reads are reported
  separately and never labeled as service or API latency.
- Hot service latency uses 30 samples with P50/P95 (sorted-index percentile,
  no interpolation beyond the sorted list).

Run: python -m pytest tests/benchmark/test_s2_annotation_perf.py -v -s
Environment: record Python version, OS, disk type; 1k/10k/50k are measured,
larger scales are NOT extrapolated into gate numbers.
"""
from __future__ import annotations

import gc
import json
import os
import statistics
import time
import tracemalloc
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
os.environ.setdefault("PRIMER_DATA_DIR", str(ROOT / "primer-data-test"))

from primer3.web.genome.feature_store import (
    build_feature_partitions_from_json,
    load_feature_partition,
    partition_feature_count,
    partition_manifest_exists,
)
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage


def _synthetic_features(seqid: str, count: int, start: int = 1, length: int = 200) -> list[dict]:
    features = []
    for i in range(count):
        s = start + i * length
        features.append({
            "feature_id": f"gene-{seqid}-{i:06d}",
            "seqid": seqid,
            "source": "synthetic",
            "type": "gene" if i % 3 == 0 else "mRNA" if i % 3 == 1 else "CDS",
            "start": s,
            "end": s + length - 1,
            "strand": "+" if i % 2 == 0 else "-",
            "attributes": {
                "ID": f"gene-{seqid}-{i:06d}",
                "Name": f"Synthetic gene {i} on {seqid}",
                "biotype": "protein_coding",
            },
        })
    return features


def _make_genome_dir(tmp_path: Path, genome_id: str) -> Path:
    # Match UploadStorage layout: uploads_dir / prefix / genome_id
    genome_dir = tmp_path / genome_id[:2] / genome_id
    genome_dir.mkdir(parents=True, exist_ok=True)
    return genome_dir


def _setup_reference_annotation(genome_dir: Path, features: list[dict]) -> Path:
    partition_dir = genome_dir / "gff_features_by_seqid"
    source_path = genome_dir / "gff_features.json"
    with source_path.open("w", encoding="utf-8") as handle:
        json.dump({"features": features}, handle)
    build_feature_partitions_from_json(partition_dir, source_path)
    return partition_dir


def _write_meta(genome_dir: Path, seqid: str) -> None:
    with (genome_dir / "genome_meta.json").open("w", encoding="utf-8") as handle:
        json.dump({
            "genome_id": "a" * 64,
            "name": "Perf genome",
            "fasta_sha256": "a" * 64,
            "length": 100_000_000,
            "seqids": [seqid],
        }, handle)


def _percentile(samples: list[float], q: float) -> float:
    """Sorted-index percentile; q in [0, 1]. No smoothing, no extrapolation."""
    ordered = sorted(samples)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return ordered[index]


def _summarize(samples: list[float]) -> dict:
    return {
        "n": len(samples),
        "p50_ms": round(_percentile(samples, 0.50), 2),
        "p95_ms": round(_percentile(samples, 0.95), 2),
        "min_ms": round(min(samples), 2),
        "max_ms": round(max(samples), 2),
        "median_ms": round(statistics.median(samples), 2),
    }


class TestPartitionLoadMetrics:
    """Direct partition deserialization — labeled first/repeat, never cold/RSS."""

    @pytest.mark.parametrize("feature_count", [1_000, 10_000, 50_000])
    def test_first_load_alloc_and_latency(self, tmp_path_factory, feature_count):
        """first_load: first json.load of the partition in this process.
        tracemalloc ON — latency includes tracing overhead; alloc numbers are
        python_alloc_peak_bytes. Page cache is NOT controlled."""
        tmp_path = tmp_path_factory.mktemp("perf-first")
        features = _synthetic_features("chr1", feature_count)
        partition_dir = _setup_reference_annotation(_make_genome_dir(tmp_path, "g1"), features)

        assert partition_manifest_exists(partition_dir)
        assert partition_feature_count(partition_dir) == feature_count

        gc.collect()
        tracemalloc.start()
        t0 = time.perf_counter()
        loaded = load_feature_partition(partition_dir, "chr1")
        t1 = time.perf_counter()
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        assert len(loaded) == feature_count
        print(
            f"\n  [first_load n={feature_count}] "
            f"latency_ms={(t1 - t0) * 1000:.2f} (tracemalloc ON — not product latency) "
            f"python_alloc_peak_bytes={peak}"
        )
        assert peak > 0

    @pytest.mark.parametrize("feature_count", [1_000, 10_000, 50_000])
    def test_repeat_load_latency_30_samples(self, tmp_path_factory, feature_count):
        """repeat_load: json.load after one prior load in this process.
        tracemalloc OFF. 30 samples, P50/P95 reported."""
        tmp_path = tmp_path_factory.mktemp("perf-repeat")
        features = _synthetic_features("chr1", feature_count)
        partition_dir = _setup_reference_annotation(_make_genome_dir(tmp_path, "g1"), features)

        _ = load_feature_partition(partition_dir, "chr1")
        gc.collect()

        samples = []
        for _ in range(30):
            t0 = time.perf_counter()
            loaded = load_feature_partition(partition_dir, "chr1")
            t1 = time.perf_counter()
            assert len(loaded) == feature_count
            samples.append((t1 - t0) * 1000)
        stats = _summarize(samples)
        print(f"\n  [repeat_load n={feature_count}] {stats}")


class TestServiceGetFeatures:
    """Service-level get_features on one GenomeService instance.

    First call is a cache miss (service_cold), subsequent calls are service
    cache hits (service_hot). These are service timings, not HTTP API timings.
    """

    @pytest.fixture()
    def service_env(self, tmp_path_factory):
        tmp_path = tmp_path_factory.mktemp("perf-service")
        genome_id = "a" * 64
        genome_dir = _make_genome_dir(tmp_path, genome_id)
        _setup_reference_annotation(genome_dir, _synthetic_features("chr1", 50_000))
        _write_meta(genome_dir, "chr1")
        storage = UploadStorage(tmp_path)
        return GenomeService(UploadRepository(storage)), genome_id

    def test_service_miss_then_hit_30_samples(self, service_env):
        svc, genome_id = service_env

        gc.collect()
        t0 = time.perf_counter()
        miss_result = svc.get_features(genome_id, seqid="chr1", offset=0, limit=50, annotation_track="reference")
        t1 = time.perf_counter()
        assert miss_result.get("total") == 50_000
        miss_ms = (t1 - t0) * 1000

        samples = []
        for _ in range(30):
            t0 = time.perf_counter()
            result = svc.get_features(genome_id, seqid="chr1", offset=0, limit=50, annotation_track="reference")
            t1 = time.perf_counter()
            assert result.get("total") == 50_000
            samples.append((t1 - t0) * 1000)
        stats = _summarize(samples)
        print(f"\n  [service miss n=50k] {miss_ms:.2f}ms")
        print(f"  [service hit n=50k] {stats}")

    def test_service_window_queries_30_samples(self, service_env):
        """50kb region window on the hot service cache; 30 samples, P95."""
        svc, genome_id = service_env
        # Warm the cache once (full-partition miss).
        _ = svc.get_features(genome_id, seqid="chr1", offset=0, limit=50, annotation_track="reference")

        samples = []
        for _ in range(30):
            t0 = time.perf_counter()
            result = svc.get_features(
                genome_id,
                seqid="chr1",
                region_start=1,
                region_end=50_000,
                offset=0,
                limit=500,
                annotation_track="reference",
            )
            t1 = time.perf_counter()
            assert result.get("total") == 250  # 200 bp pitch over 50 kb
            samples.append((t1 - t0) * 1000)
        stats = _summarize(samples)
        print(f"\n  [service hit window=50kb n=50k] {stats}")


class TestWindowScaleComparison:
    """Measured 1k/10k/50k scales only. No 100k/1m extrapolation in gates."""

    def test_dense_partition_window_hot_service(self, tmp_path_factory):
        tmp_path = tmp_path_factory.mktemp("perf-window")
        genome_id = "a" * 64
        genome_dir = _make_genome_dir(tmp_path, genome_id)
        _setup_reference_annotation(genome_dir, _synthetic_features("chr1", 50_000, start=1, length=100))
        _write_meta(genome_dir, "chr1")
        storage = UploadStorage(tmp_path)
        svc = GenomeService(UploadRepository(storage))

        _ = svc.get_features(genome_id, seqid="chr1", offset=0, limit=50, annotation_track="reference")

        for window_kb in [10, 20, 50]:
            samples = []
            for _ in range(30):
                t0 = time.perf_counter()
                result = svc.get_features(
                    genome_id,
                    seqid="chr1",
                    region_start=1,
                    region_end=window_kb * 1000,
                    offset=0,
                    limit=500,
                    annotation_track="reference",
                )
                t1 = time.perf_counter()
                assert result.get("total") == window_kb * 10
                samples.append((t1 - t0) * 1000)
            stats = _summarize(samples)
            print(f"\n  [service hit window={window_kb}kb dense-50k] {stats}")


class TestMeta:
    def test_metric_naming_contract(self):
        """Guards the C07 naming contract in this file's docstrings/output."""
        source = Path(__file__).read_text(encoding="utf-8")
        assert "python_alloc_peak_bytes" in source
        assert "first_load" in source
        # The corrected labels must exist; the misleading ones must not.
        # (Forbidden strings are built at runtime so this guard does not
        # contain them literally.)
        forbidden = ["[" + "rss", "rss" + "_current", "rss" + "_peak"]
        for needle in forbidden:
            assert needle not in source, f"misleading metric label present: {needle}"
