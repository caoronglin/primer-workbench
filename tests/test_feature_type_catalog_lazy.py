"""Legacy annotation stores get a type catalog lazily instead of staying 'unavailable'."""
from __future__ import annotations

import json
from types import SimpleNamespace

from primer3.web.genome.feature_store import (
    build_type_histogram,
    load_type_histogram,
    write_feature_partitions,
)
from primer3.web.services import genome_service as module
from primer3.web.services.genome_service import GenomeService

FEATURES = [
    {"feature_id": "g1", "seqid": "chr1", "type": "gene", "start": 1, "end": 100},
    {"feature_id": "g2", "seqid": "chr1", "type": "gene", "start": 200, "end": 300},
    {"feature_id": "m1", "seqid": "chr1", "type": "mRNA", "start": 1, "end": 100},
    {"feature_id": "g3", "seqid": "chr2", "type": "gene", "start": 1, "end": 50},
]


def _service(tmp_path):
    genome_dir = tmp_path / "genome"
    partition_dir = genome_dir / "gff_features_by_seqid"
    manifest = write_feature_partitions(partition_dir, FEATURES)
    # Simulate a store published before the type histogram existed.
    legacy = {k: v for k, v in manifest.items() if k not in {"type_counts", "types"}}
    (partition_dir / "manifest.json").write_text(json.dumps(legacy), encoding="utf-8")
    service = GenomeService(upload_repo=SimpleNamespace(
        genome_dir=lambda _genome_id: genome_dir,
        get_genome_dir=lambda _genome_id: genome_dir,
    ))
    service.get_genome_info = lambda genome_id: {"genome_id": genome_id, "name": "g1"}
    return service, partition_dir


def test_sequence_scoped_catalog_is_built_from_that_partition_only(tmp_path):
    service, partition_dir = _service(tmp_path)
    catalog = service.get_feature_types("g1", seqid="chr1", annotation_track="reference")
    assert catalog["available"] is True and catalog["rebuild_required"] is False
    assert catalog["total"] == 3
    assert catalog["types"] == [{"type": "gene", "count": 2}, {"type": "mRNA", "count": 1}]
    partial = load_type_histogram(partition_dir, "chr1")
    assert partial is not None and partial["complete"] is False
    # A partial catalog must never be served as the whole-track catalog.
    assert load_type_histogram(partition_dir) is None


def test_whole_track_catalog_builds_a_complete_histogram(tmp_path):
    service, partition_dir = _service(tmp_path)
    service.get_feature_types("g1", seqid="chr1", annotation_track="reference")
    catalog = service.get_feature_types("g1", annotation_track="reference")
    assert catalog["available"] is True
    assert catalog["total"] == 4
    complete = load_type_histogram(partition_dir)
    assert complete is not None and complete["complete"] is True
    assert complete["types"] == {"gene": 3, "mRNA": 1}
    # Subsequent whole-track calls are cheap and stay correct.
    again = service.get_feature_types("g1", annotation_track="reference")
    assert again["total"] == 4


def test_unavailable_legacy_store_falls_back_when_build_fails(tmp_path, monkeypatch):
    service, _partition_dir = _service(tmp_path)
    calls = {"count": 0}

    def fail_build(*_args, **_kwargs):
        calls["count"] += 1
        raise OSError("read-only annotation store")

    monkeypatch.setattr(module, "build_type_histogram", fail_build)
    catalog = service.get_feature_types("g1", seqid="chr1", annotation_track="reference")
    assert catalog["available"] is False
    assert catalog["rebuild_required"] is True
    # A read-only store must not rescan the whole annotation on every poll.
    second = service.get_feature_types("g1", seqid="chr1", annotation_track="reference")
    assert second["available"] is False
    assert calls["count"] == 1


def test_histogram_builder_returns_none_for_a_missing_manifest(tmp_path):
    assert build_type_histogram(tmp_path / "absent") is None


def test_whole_track_build_reuses_sequence_partial_sidecars(tmp_path, monkeypatch):
    service, partition_dir = _service(tmp_path)
    # Visit both sequences individually: each writes a partial sidecar.
    assert service.get_feature_types("g1", seqid="chr1", annotation_track="reference")["total"] == 3
    assert service.get_feature_types("g1", seqid="chr2", annotation_track="reference")["total"] == 1
    assert load_type_histogram(partition_dir) is None

    from primer3.web.genome import feature_store

    calls: list[str] = []
    real_count = feature_store._count_partition_types

    def spy_count(part_dir, seqid):
        calls.append(seqid)
        return real_count(part_dir, seqid)

    monkeypatch.setattr(feature_store, "_count_partition_types", spy_count)
    whole = service.get_feature_types("g1", annotation_track="reference")
    assert whole["available"] is True and whole["total"] == 4
    assert calls == [], "both sequences already have partial sidecars; no partition rescan needed"
    assert load_type_histogram(partition_dir)["complete"] is True
