"""Whole-genome feature streaming prefers the line-oriented partitions."""
from __future__ import annotations

from types import SimpleNamespace

from primer3.web.genome.feature_store import iter_feature_store, write_feature_store
from primer3.web.services.genome_service import GenomeService

FEATURES = [
    {"feature_id": f"g-{i}", "seqid": "chr1" if i % 2 else "chr2", "type": "gene", "start": i * 10 + 1, "end": i * 10 + 5}
    for i in range(20)
]


def test_stream_uses_partitions_and_falls_back_to_the_monolithic_payload(tmp_path):
    partition_dir = tmp_path / "gff_features_by_seqid"
    source = tmp_path / "gff_features.json"
    write_feature_store(partition_dir, source, iter(FEATURES))

    streamed = list(iter_feature_store(partition_dir, source))
    assert sorted(f["feature_id"] for f in streamed) == sorted(f["feature_id"] for f in FEATURES)
    assert source.is_file()

    import shutil

    shutil.rmtree(partition_dir)
    fallback = list(iter_feature_store(partition_dir, source))
    assert sorted(f["feature_id"] for f in fallback) == sorted(f["feature_id"] for f in FEATURES)


def test_repeat_unscoped_stream_reads_partitions_instead_of_the_monolith(tmp_path, monkeypatch):
    genome_dir = tmp_path / "genome"
    repeat_dir = genome_dir / "repeat_features_by_seqid"
    (genome_dir).mkdir()
    write_feature_store(repeat_dir, genome_dir / "repeat_features.json", iter(FEATURES))
    service = GenomeService(upload_repo=SimpleNamespace(
        genome_dir=lambda _genome_id: genome_dir,
        get_genome_dir=lambda _genome_id: genome_dir,
    ))

    from primer3.web.genome import feature_store

    real_iter = feature_store.iter_feature_json

    def guarded(path):
        if path.name == "repeat_features.json":
            raise AssertionError("the monolithic repeat JSON must not be streamed when partitions exist")
        yield from real_iter(path)

    monkeypatch.setattr(feature_store, "iter_feature_json", guarded)
    streamed = list(service._iter_unscoped_repeat_features("g1"))
    assert sorted(f["feature_id"] for f in streamed) == sorted(f["feature_id"] for f in FEATURES)
