"""Whole-genome feature streaming prefers the line-oriented partitions."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from primer3.web.genome.feature_store import iter_feature_store, write_feature_store
from primer3.web.services.genome_service import GenomeService


@pytest.mark.parametrize("suffix", [' {}', ' garbage {}'])
def test_compact_decoder_rejects_trailing_data_after_valid_object(tmp_path, suffix):
    from primer3.web.genome.feature_store import _iter_compact_feature_lines, _NotCompactFormatError

    path = tmp_path / "features.json"
    path.write_text('{"features":[\n{"type":"gene"},\n{"type":"CDS"}' + suffix + '\n]}', encoding="utf-8")
    stream = _iter_compact_feature_lines(path)
    assert next(stream) == {"type": "gene"}
    with pytest.raises(_NotCompactFormatError):
        next(stream)


@pytest.mark.parametrize("layout", ["compact", "pretty", "bare"])
def test_stream_decoder_preserves_unicode_escapes_and_numeric_values(tmp_path, layout):
    from primer3.web.genome.feature_store import iter_feature_json

    rows = [{"type": "CDS", "attributes": {"ID": '基因\\"α', "Parent": "t1,t2"},
             "start": 1, "end": 9, "score": 1.25e-12}, {"type": "gene", "start": 1, "end": 9}]
    payload = rows if layout == "bare" else {"features": rows}
    text = json.dumps(payload, ensure_ascii=True, indent=2)
    if layout == "compact":
        text = '{"features":[\n' + ',\n'.join(json.dumps(row) for row in rows) + '\n]}'
    path = tmp_path / "features.json"
    path.write_text(text, encoding="utf-8")
    assert list(iter_feature_json(path)) == rows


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
