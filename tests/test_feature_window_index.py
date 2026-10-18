"""Byte-offset window indexes: window queries must not deserialize a whole partition."""
from __future__ import annotations

from types import SimpleNamespace

from primer3.web.genome.feature_store import (
    build_window_index_from_partition,
    load_window_index,
    read_window_features,
    window_index_path,
    write_feature_partitions,
)
from primer3.web.services.genome_service import GenomeService

FEATURES = [
    {"feature_id": "ends-before", "seqid": "chr1", "type": "gene", "start": 10, "end": 99},
    {"feature_id": "touches-left", "seqid": "chr1", "type": "gene", "start": 50, "end": 150},
    {"feature_id": "inside", "seqid": "chr1", "type": "gene", "start": 120, "end": 180},
    {"feature_id": "spans-wide", "seqid": "chr1", "type": "gene", "start": 100, "end": 2500},
    {"feature_id": "starts-after", "seqid": "chr1", "type": "gene", "start": 301, "end": 390},
    {"feature_id": "other-chrom", "seqid": "chr2", "type": "gene", "start": 100, "end": 200},
]


def _service(tmp_path, features):
    genome_dir = tmp_path / "genome"
    write_feature_partitions(genome_dir / "gff_features_by_seqid", features)
    return GenomeService(upload_repo=SimpleNamespace(
        genome_dir=lambda _genome_id: genome_dir,
        get_genome_dir=lambda _genome_id: genome_dir,
    )), genome_dir


def test_writer_publishes_offsets_that_read_only_overlapping_features(tmp_path):
    partition_dir = tmp_path / "parts"
    write_feature_partitions(partition_dir, FEATURES)
    entries = load_window_index(partition_dir, "chr1")
    assert entries is not None and len(entries) == 5

    features = read_window_features(partition_dir, "chr1", entries, 100, 200)
    assert [feature["feature_id"] for feature in features] == [
        "touches-left", "inside", "spans-wide",
    ]


def test_legacy_partition_builds_the_index_once_and_is_reusable(tmp_path):
    partition_dir = tmp_path / "parts"
    write_feature_partitions(partition_dir, FEATURES)
    index_path = window_index_path(partition_dir, "chr1")
    index_path.unlink()

    first = build_window_index_from_partition(partition_dir, "chr1")
    assert index_path.is_file()
    second = build_window_index_from_partition(partition_dir, "chr1")
    assert first == second
    assert [feature["feature_id"] for feature in read_window_features(partition_dir, "chr1", second, 100, 200)] == [
        "touches-left", "inside", "spans-wide",
    ]


def test_service_window_query_uses_the_index_without_full_partition_load(tmp_path):
    service, genome_dir = _service(tmp_path, FEATURES)

    loaded_kinds: list[str] = []
    real_load = service._load_partitioned_features

    def spy_load(genome_id, kind, seqid):
        loaded_kinds.append(kind)
        return real_load(genome_id, kind, seqid)

    service._load_partitioned_features = spy_load
    page = service.get_features("g1", seqid="chr1", region_start=100, region_end=200, page=1, page_size=10)
    assert "gff" not in loaded_kinds, "the window query must not load the whole gff partition"

    assert page["total"] == 3
    assert [item["feature_id"] for item in page["items"]] == ["touches-left", "inside", "spans-wide"]
    # The lazy legacy build is lazy on first use and cached afterwards.
    assert window_index_path(genome_dir / "gff_features_by_seqid", "chr1").is_file()
    again = service.get_features("g1", seqid="chr1", region_start=100, region_end=200, page=1, page_size=2)
    assert again["total"] == 3 and len(again["items"]) == 2


def test_window_index_is_invalidated_when_the_partition_generation_changes(tmp_path):
    service, genome_dir = _service(tmp_path, FEATURES)
    assert service.get_features("g1", seqid="chr1", region_start=100, region_end=200, page=1, page_size=10)["total"] == 3
    # Republish the partition (new generation); the old index must not be reused.
    write_feature_partitions(genome_dir / "gff_features_by_seqid", FEATURES[:2])
    page = service.get_features("g1", seqid="chr1", region_start=100, region_end=200, page=1, page_size=10)
    assert page["total"] == 1
    assert page["items"][0]["feature_id"] == "touches-left"


def test_window_query_falls_back_when_the_index_cannot_be_built(tmp_path, monkeypatch):
    service, genome_dir = _service(tmp_path, FEATURES)
    window_index_path(genome_dir / "gff_features_by_seqid", "chr1").unlink()
    from primer3.web.services import genome_service as module

    def fail_build(*_args, **_kwargs):
        raise OSError("read-only annotation store")

    monkeypatch.setattr(module, "build_window_index_from_partition", fail_build)
    page = service.get_features("g1", seqid="chr1", region_start=100, region_end=200, page=1, page_size=10)
    assert page["total"] == 3
    assert [item["feature_id"] for item in page["items"]] == ["touches-left", "inside", "spans-wide"]


def test_index_keeps_a_feature_spanning_many_windows_visible(tmp_path):
    spanning = {"feature_id": "whole-chrom", "seqid": "chr1", "type": "chromosome", "start": 1, "end": 3_000_000}
    service, _genome_dir = _service(tmp_path, [spanning, *FEATURES])
    for start, end in ((100, 200), (2_900_000, 2_950_000), (2_999_000, 3_100_000)):
        page = service.get_features("g1", seqid="chr1", region_start=start, region_end=end, page=1, page_size=10)
        assert "whole-chrom" in [item["feature_id"] for item in page["items"]], (start, end)


def test_corrupt_window_index_falls_back_to_the_full_partition(tmp_path):
    service, genome_dir = _service(tmp_path, FEATURES)
    partition_dir = genome_dir / "gff_features_by_seqid"
    service.get_features("g1", seqid="chr1", region_start=100, region_end=200, page=1, page_size=10)
    index_path = window_index_path(partition_dir, "chr1")
    index_path.write_text("{not json", encoding="utf-8")
    # The in-process cache may still hold the old parsed index; a new service
    # must load the corrupt file, fall back to the full partition and rebuild.
    fresh = GenomeService(upload_repo=service._uploads)
    page = fresh.get_features("g1", seqid="chr1", region_start=100, region_end=200, page=1, page_size=10)
    assert page["total"] == 3
    assert [item["feature_id"] for item in page["items"]] == ["touches-left", "inside", "spans-wide"]


def test_window_query_for_an_unknown_seqid_is_empty_not_an_error(tmp_path):
    service, _genome_dir = _service(tmp_path, FEATURES)
    page = service.get_features("g1", seqid="chrZ", region_start=1, region_end=100, page=1, page_size=10)
    assert page["total"] == 0
    assert page["items"] == []
