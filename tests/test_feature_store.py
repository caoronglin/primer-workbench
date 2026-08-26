from __future__ import annotations

import json
from types import SimpleNamespace

from primer3.web.genome.feature_store import (
    build_feature_partitions_from_json,
    load_feature_partition,
    write_feature_partitions,
)
from primer3.web.services.genome_service import GenomeService


def test_feature_json_migration_partitions_by_seqid(tmp_path):
    source = tmp_path / "features.json"
    source.write_text(json.dumps({"features": [
        {"feature_id": "a", "seqid": "chr1", "start": 10, "end": 20},
        {"feature_id": "b", "seqid": "chr2", "start": 30, "end": 40},
        {"feature_id": "c", "seqid": "chr1", "start": 50, "end": 60},
    ]}), encoding="utf-8")

    partition_dir = tmp_path / "gff_features_by_seqid"
    manifest = build_feature_partitions_from_json(partition_dir, source)

    assert manifest["feature_count"] == 3
    assert [item["feature_id"] for item in load_feature_partition(partition_dir, "chr1")] == ["a", "c"]
    assert load_feature_partition(partition_dir, "chrX") == []


def test_feature_partition_writer_accepts_streams(tmp_path):
    partition_dir = tmp_path / "cds_features_by_seqid"
    write_feature_partitions(
        partition_dir,
        ({"feature_id": str(index), "seqid": "chr1", "start": index, "end": index + 1} for index in range(3)),
    )

    assert len(load_feature_partition(partition_dir, "chr1")) == 3


def test_genome_service_filters_cds_by_selected_region(tmp_path):
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    (genome_dir / "gff_features.json").write_text(json.dumps({"features": [
        {"feature_id": "outside", "seqid": "chr1", "type": "gene", "start": 1, "end": 50},
        {"feature_id": "inside", "seqid": "chr1", "type": "CDS", "start": 100, "end": 160},
        {"feature_id": "other-chromosome", "seqid": "chr2", "type": "CDS", "start": 100, "end": 160},
    ]}), encoding="utf-8")
    (genome_dir / "cds_features.json").write_text(json.dumps({"features": [
        {"feature_id": "orf-inside", "seqid": "chr1", "source": "orf", "start": 150, "end": 220},
        {"feature_id": "orf-outside", "seqid": "chr1", "source": "orf", "start": 300, "end": 340},
    ]}), encoding="utf-8")

    uploads = SimpleNamespace(get_genome_dir=lambda _genome_id: genome_dir)
    service = GenomeService(upload_repo=uploads)
    result = service.get_features(
        "genome-1", feature_type="cds", seqid="chr1",
        region_start=140, region_end=200, page=1, page_size=50,
    )

    assert {item["feature_id"] for item in result["items"]} == {"inside", "orf-inside"}
    assert (genome_dir / "gff_features_by_seqid" / "manifest.json").exists()
    assert (genome_dir / "cds_features_by_seqid" / "manifest.json").exists()


def test_partition_writer_bounds_open_handles(tmp_path):
    partition_dir = tmp_path / "many_features_by_seqid"
    features = ({"feature_id": str(index), "seqid": f"scaf_{index}", "start": 1, "end": 3} for index in range(300))
    manifest = write_feature_partitions(partition_dir, features)

    assert manifest["feature_count"] == 300
    assert load_feature_partition(partition_dir, "scaf_0")[0]["feature_id"] == "0"
    assert load_feature_partition(partition_dir, "scaf_299")[0]["feature_id"] == "299"
