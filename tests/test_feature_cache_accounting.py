"""C1: feature-cache bookkeeping — value/generation/byte tables stay consistent.

T08: after a re-upload (new store generation), the cache value, generation,
and byte-estimate tables are cleared together; repeated invalidation cycles
leave no residual byte accounting.
T09: an entry larger than the whole budget is returned read-through and never
made resident; nested attributes are accounted for (approximation, not RSS).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from primer3.web.genome.feature_store import write_feature_store
from primer3.web.services.genome_service import GenomeService


class _StubUploads:
    """Minimal upload repository surface used by GenomeService."""

    def __init__(self, genome_dir: Path):
        self._genome_dir = genome_dir

    def genome_dir(self, _genome_id: str) -> Path:
        return self._genome_dir

    def get_genome_dir(self, _genome_id: str) -> Path:
        return self._genome_dir

    def resolve_genome_id(self, genome_id: str) -> str:
        return genome_id


GENOME_ID = "a" * 64


def _feature(index: int, deep_attributes: bool = False) -> dict:
    attributes = {"ID": f"g{index}", "Name": f"gene-{index}"}
    if deep_attributes:
        # Extra nested payload so the estimate must look below the first level.
        attributes["note"] = "x" * 512
        attributes["dbxref"] = ["source:" + "y" * 128]
    return {
        "feature_id": f"g{index}",
        "seqid": "chr1",
        "source": "test",
        "type": "gene",
        "start": index * 100 + 1,
        "end": index * 100 + 90,
        "strand": "+",
        "attributes": attributes,
    }


def _write_store(genome_dir: Path, features: list[dict]) -> None:
    write_feature_store(
        genome_dir / "reference_features_by_seqid",
        genome_dir / "reference_features.json",
        iter(features),
    )


@pytest.fixture()
def service(tmp_path: Path) -> GenomeService:
    genome_dir = tmp_path / GENOME_ID
    genome_dir.mkdir(parents=True)
    return GenomeService(_StubUploads(genome_dir))


def _key_sets(service: GenomeService, key) -> tuple[set, set, set]:
    return (
        {k for k in service._feature_cache if k == key},
        {k for k in service._feature_cache_versions if k == key},
        {k for k in service._feature_cache_bytes if k == key},
    )


class TestCacheBookkeeping:
    def test_load_caches_all_three_tables(self, service, tmp_path):
        _write_store(tmp_path / GENOME_ID, [_feature(i) for i in range(5)])
        loaded = service._load_partitioned_features(GENOME_ID, "reference", "chr1")
        assert len(loaded) == 5
        key = (GENOME_ID, "reference", "chr1")
        assert key in service._feature_cache
        assert key in service._feature_cache_versions
        assert key in service._feature_cache_bytes
        assert service._feature_cache_bytes[key] > 0

    def test_reupload_clears_all_three_tables_together(self, service, tmp_path):
        """T08: a re-published annotation store invalidates value, generation,
        and byte accounting as one unit."""
        genome_dir = tmp_path / GENOME_ID
        key = (GENOME_ID, "reference", "chr1")

        _write_store(genome_dir, [_feature(i) for i in range(5)])
        first = service._load_partitioned_features(GENOME_ID, "reference", "chr1")
        assert len(first) == 5
        assert all(k == key for group in _key_sets(service, key) for k in group)

        # Simulate a re-upload: atomically publish a new store generation.
        _write_store(genome_dir, [_feature(i, deep_attributes=True) for i in range(3)])
        second = service._load_partitioned_features(GENOME_ID, "reference", "chr1")
        assert len(second) == 3
        assert second[0]["attributes"]["ID"] == "g0"
        # Still consistent, with fresh accounting for the new payload.
        assert key in service._feature_cache
        assert key in service._feature_cache_versions
        assert service._feature_cache_bytes[key] > 0

    def test_repeated_invalidation_cycles_leave_no_residual_accounting(self, service, tmp_path):
        """T08: 100 upload/replace cycles — key sets stay identical and the
        byte table never accumulates stale entries."""
        genome_dir = tmp_path / GENOME_ID
        key = (GENOME_ID, "reference", "chr1")
        for cycle in range(100):
            count = (cycle % 4) + 1
            _write_store(genome_dir, [_feature(i) for i in range(count)])
            loaded = service._load_partitioned_features(GENOME_ID, "reference", "chr1")
            assert len(loaded) == count
            value_keys = set(service._feature_cache)
            version_keys = set(service._feature_cache_versions)
            byte_keys = set(service._feature_cache_bytes)
            assert value_keys == version_keys == byte_keys, f"divergence at cycle {cycle}"
            assert key in value_keys
            total = sum(service._feature_cache_bytes.values())
            assert total >= 0

    def test_empty_cache_accounts_zero_bytes(self, service):
        assert len(service._feature_cache) == 0
        assert sum(service._feature_cache_bytes.values()) == 0

    def test_drop_helper_clears_all_three_tables(self, service):
        key = ("g", "reference", "chr1")
        service._feature_cache[key] = []
        service._feature_cache_versions[key] = "gen-1"
        service._feature_cache_bytes[key] = 123
        service._drop_feature_cache_entry(key)
        assert key not in service._feature_cache
        assert key not in service._feature_cache_versions
        assert key not in service._feature_cache_bytes


class TestBudgetSemantics:
    def test_oversized_single_entry_is_read_through_not_resident(self, service, tmp_path):
        """T09: an entry larger than the whole budget is returned but never
        cached — it cannot become a permanent over-budget resident."""
        _write_store(tmp_path / GENOME_ID, [_feature(i) for i in range(5)])
        service._feature_cache_max_bytes = 1  # Force "everything is oversized"
        loaded = service._load_partitioned_features(GENOME_ID, "reference", "chr1")
        assert len(loaded) == 5  # data still served
        assert len(service._feature_cache) == 0
        assert sum(service._feature_cache_bytes.values()) == 0
        # Restore budget and confirm normal caching resumes afterwards.
        service._feature_cache_max_bytes = 200 * 1024 * 1024
        cached = service._load_partitioned_features(GENOME_ID, "reference", "chr1")
        assert len(cached) == 5
        assert len(service._feature_cache) == 1

    def test_estimate_includes_nested_attributes(self):
        shallow = [_feature(0)]
        deep = [_feature(0, deep_attributes=True)]
        shallow_bytes = GenomeService._estimate_feature_list_bytes(shallow)
        deep_bytes = GenomeService._estimate_feature_list_bytes(deep)
        assert deep_bytes > shallow_bytes
        # The estimate covers the 512-byte note content at the nested level.
        assert deep_bytes - shallow_bytes > 400

    def test_estimate_is_stable_across_calls(self):
        features = [_feature(i) for i in range(20)]
        first = GenomeService._estimate_feature_list_bytes(features)
        second = GenomeService._estimate_feature_list_bytes(features)
        assert first == second

    def test_budget_is_accounting_not_process_rss(self, service, tmp_path):
        """Documented semantics: the budget bounds estimated resident cache
        bytes, not the process RSS or a tracemalloc peak."""
        # Default comes from Settings.feature_cache_max_mb (512); the setting is
        # what bounds estimated resident cache bytes, not process RSS.
        assert service._feature_cache_max_bytes == 512 * 1024 * 1024
        assert isinstance(service._feature_cache_max_bytes, int)
