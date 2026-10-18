from __future__ import annotations

import gzip
import json
import shutil
from types import SimpleNamespace

import pytest

from primer3.web.errors import FileTooLargeError, ValidationError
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


def test_genome_info_refreshes_annotation_count_from_partition_manifest(tmp_path):
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    write_feature_partitions(
        genome_dir / "gff_features_by_seqid",
        [
            {"feature_id": "a", "seqid": "chr1", "start": 10, "end": 20},
            {"feature_id": "b", "seqid": "chr2", "start": 30, "end": 40},
            {"feature_id": "c", "seqid": "chr2", "start": 50, "end": 60},
        ],
    )
    (genome_dir / "genome_meta.json").write_text(json.dumps({
        "genome_id": "genome-1",
        "indexed": False,
        "has_gff": True,
        "features_count": 0,
    }), encoding="utf-8")

    uploads = SimpleNamespace(genome_dir=lambda _genome_id: genome_dir, get_genome_dir=lambda _genome_id: genome_dir)

    info = GenomeService(upload_repo=uploads).get_genome_info("genome-1")

    assert info["features_count"] == 3
    assert info["has_gff"] is True






def test_annotation_refresh_preserves_counts_for_unavailable_manifests(tmp_path):
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    write_feature_partitions(
        genome_dir / "bed_features_by_seqid",
        [{"feature_id": "bed-1", "seqid": "chr1", "start": 10, "end": 20}],
    )
    (genome_dir / "genome_meta.json").write_text(json.dumps({
        "genome_id": "genome-1",
        "indexed": False,
        "has_gff": True,
        "has_bed": True,
        "annotation_feature_counts": {"gff": 7, "bed": 0},
        "features_count": 7,
    }), encoding="utf-8")

    uploads = SimpleNamespace(genome_dir=lambda _genome_id: genome_dir, get_genome_dir=lambda _genome_id: genome_dir)
    info = GenomeService(upload_repo=uploads).get_genome_info("genome-1")

    # A transient missing/corrupt GFF manifest must not rewrite the persisted
    # attached-asset count when the readable BED manifest is refreshed.
    assert info["has_gff"] is True
    assert info["annotation_feature_counts"] == {"gff": 7, "bed": 1}
    assert info["features_count"] == 8

def test_annotation_metadata_tracks_gff_and_bed_separately(tmp_path):
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    (genome_dir / "genome_meta.json").write_text(json.dumps({
        "genome_id": "genome-1", "name": "reference.fa", "file_size": 20, "indexed": False,
    }), encoding="utf-8")
    uploads = SimpleNamespace(genome_dir=lambda _genome_id: genome_dir, get_genome_dir=lambda _genome_id: genome_dir)
    service = GenomeService(upload_repo=uploads)

    service.add_annotation(
        "genome-1",
        b"##gff-version 3\nchr1\tsource\tgene\t1\t10\t.\t+\t.\tID=gene-1\n",
        "reference.gff3",
        fmt="gff3",
    )
    service.add_annotation(
        "genome-1",
        b"chr1\t10\t20\ttarget-1\n",
        "targets.annotation",
        fmt="bed",
    )

    info = service.get_genome_info("genome-1")
    assert info["annotation_filenames"] == {"gff": "reference.gff3", "bed": "targets.annotation"}
    assert info["annotation_formats"] == {"gff": "gff3", "bed": "bed"}
    assert info["annotation_feature_counts"] == {"gff": 1, "bed": 1}
    assert info["features_count"] == 2
    # Kept for legacy callers only; it no longer implies the aggregate count.
    assert info["annotation_filename"] == "targets.annotation"


def test_repeat_annotation_coexists_with_gene_models_and_queries_independently(tmp_path):
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    (genome_dir / "genome_meta.json").write_text(json.dumps({
        "genome_id": "genome-1", "name": "reference.fa", "file_size": 20, "indexed": True,
    }), encoding="utf-8")
    uploads = SimpleNamespace(genome_dir=lambda _genome_id: genome_dir, get_genome_dir=lambda _genome_id: genome_dir)
    service = GenomeService(upload_repo=uploads)

    service.add_annotation(
        "genome-1",
        b"##gff-version 3\nchr1\tsource\tgene\t100\t300\t.\t+\t.\tID=gene-1;description=repair factor\n",
        "genes.gff3",
        fmt="gff3",
    )
    repeat_result = service.add_annotation(
        "genome-1",
        b"chr1\t399\t450\tDNA_hAT\t0\t-\nchr1\t149\t220\tLTR_Gypsy\t0\t+\n",
        "repeats.bed",
        fmt="bed",
        role="repeat",
    )

    assert repeat_result == {"feature_count": 2, "type": "repeat", "format": "bed", "role": "repeat"}
    info = service.get_genome_info("genome-1")
    assert info["has_gff"] is True
    assert info["has_repeat"] is True
    assert info["annotation_filenames"] == {"gff": "genes.gff3", "repeat": "repeats.bed"}
    assert info["annotation_feature_counts"] == {"gff": 1, "repeat": 2}
    assert info["annotation_filename"] == "genes.gff3"
    assert (genome_dir / "gff_features_by_seqid" / "manifest.json").exists()
    assert (genome_dir / "repeat_features_by_seqid" / "manifest.json").exists()

    reference = service.get_features(
        "genome-1", seqid="chr1", region_start=150, region_end=220,
        page=1, page_size=50, annotation_track="reference",
    )
    repeats = service.get_features(
        "genome-1", seqid="chr1", region_start=150, region_end=220,
        page=1, page_size=50, annotation_track="repeat",
    )
    assert [item["feature_id"] for item in reference["items"]] == ["gene-1"]
    assert [item["feature_id"] for item in repeats["items"]] == ["LTR_Gypsy"]
    assert repeats["items"][0]["annotation_track"] == "repeat"
    leftmost = service.get_features(
        "genome-1", seqid="chr1", region_start=1, region_end=500,
        page=1, page_size=1, annotation_track="repeat",
    )
    assert [item["feature_id"] for item in leftmost["items"]] == ["LTR_Gypsy"]
    assert leftmost["has_more"] is True
    # BED [149, 220) is normalized to the same 1-based inclusive bases 150..220.
    assert (repeats["items"][0]["start"], repeats["items"][0]["end"]) == (150, 220)

    # A different Host worker can replace the store; manifest generations make
    # this service discard its process-local chromosome cache on the next read.
    writer = GenomeService(upload_repo=uploads)
    writer.add_annotation(
        "genome-1",
        b"chr1\t179\t240\tLINE_L1\t0\t+\n",
        "replacement-repeats.bed",
        fmt="bed",
        role="repeat",
    )
    refreshed = service.get_features(
        "genome-1", seqid="chr1", region_start=150, region_end=250,
        page=1, page_size=50, annotation_track="repeat",
    )
    assert [item["feature_id"] for item in refreshed["items"]] == ["LINE_L1"]
    assert service.get_genome_info("genome-1")["annotation_filenames"]["repeat"] == "replacement-repeats.bed"


def test_streamed_annotation_uses_upload_limit_not_parse_limit(monkeypatch, tmp_path):
    from primer3.web.services import genome_service

    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    (genome_dir / "genome_meta.json").write_text(json.dumps({
        "genome_id": "genome-1", "name": "reference.fa", "file_size": 20, "indexed": True,
    }), encoding="utf-8")
    payload = b"chr1\t9\t20\tTE1\n" * 8
    monkeypatch.setattr(
        genome_service,
        "get_settings",
        lambda: SimpleNamespace(max_parse_size=8, max_upload_size=len(payload)),
    )
    service = GenomeService(upload_repo=SimpleNamespace(genome_dir=lambda _genome_id: genome_dir, get_genome_dir=lambda _genome_id: genome_dir))

    result = service.add_annotation("genome-1", payload, "repeats.bed", fmt="bed", role="repeat")

    assert result["feature_count"] == 8
    assert (genome_dir / "repeat-repeats.bed").read_bytes() == payload
    with pytest.raises(FileTooLargeError):
        service.add_annotation("genome-1", payload + b"x", "too-large.bed", fmt="bed", role="repeat")


def test_failed_repeat_replacement_preserves_current_raw_source(tmp_path):
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    (genome_dir / "genome_meta.json").write_text(json.dumps({
        "genome_id": "genome-1", "name": "reference.fa", "file_size": 20, "indexed": True,
    }), encoding="utf-8")
    service = GenomeService(upload_repo=SimpleNamespace(genome_dir=lambda _genome_id: genome_dir, get_genome_dir=lambda _genome_id: genome_dir))
    valid = gzip.compress(b"chr1\t9\t20\tTE1\n")
    service.add_annotation("genome-1", valid, "repeats.bed.gz", role="repeat")
    raw_path = genome_dir / "repeat-repeats.bed.gz"

    with pytest.raises(ValidationError, match="decompress"):
        service.add_annotation("genome-1", b"not-gzip", "repeats.bed.gz", role="repeat")

    assert raw_path.read_bytes() == valid
    assert not list(genome_dir.glob(".repeat-repeats.bed.gz.*"))


def test_unscoped_repeat_query_streams_only_the_requested_page(monkeypatch, tmp_path):
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    features = [
        {"feature_id": f"te-{index}", "seqid": "chr1", "type": "repeat_region", "start": index + 1, "end": index + 2}
        for index in range(1000)
    ]
    (genome_dir / "repeat_features.json").write_text(json.dumps({"features": features}), encoding="utf-8")
    service = GenomeService(upload_repo=SimpleNamespace(genome_dir=lambda _genome_id: genome_dir, get_genome_dir=lambda _genome_id: genome_dir))
    monkeypatch.setattr(
        service,
        "_load_annotation_features",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("whole repeat store must not be materialized")),
    )

    result = service.get_features(
        "genome-1", annotation_track="repeat", page=3, page_size=10,
    )

    assert result["total"] == 1000
    assert [item["feature_id"] for item in result["items"]] == [f"te-{index}" for index in range(20, 30)]
    assert all(item["annotation_track"] == "repeat" for item in result["items"])


def _window_repeat_service(monkeypatch, tmp_path):
    """A streamed repeat store whose window fixtures straddle both edges.

    100..300 is the requested window. Two records touch an edge exactly (a
    1-based closed overlap keeps them), two stop one base short of it, and one
    is on another chromosome entirely.
    """
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    features = [
        {"feature_id": "inside", "seqid": "chr1", "type": "repeat_region", "start": 150, "end": 220},
        {"feature_id": "touches-left-edge", "seqid": "chr1", "type": "repeat_region", "start": 50, "end": 100},
        {"feature_id": "touches-right-edge", "seqid": "chr1", "type": "repeat_region", "start": 300, "end": 400},
        {"feature_id": "ends-before-window", "seqid": "chr1", "type": "repeat_region", "start": 10, "end": 99},
        {"feature_id": "starts-after-window", "seqid": "chr1", "type": "repeat_region", "start": 301, "end": 390},
        {"feature_id": "other-chromosome", "seqid": "chr9", "type": "repeat_region", "start": 9901, "end": 9950},
    ]
    (genome_dir / "repeat_features.json").write_text(json.dumps({"features": features}), encoding="utf-8")
    service = GenomeService(upload_repo=SimpleNamespace(
        genome_dir=lambda _genome_id: genome_dir, get_genome_dir=lambda _genome_id: genome_dir,
    ))
    monkeypatch.setattr(
        service,
        "_load_annotation_features",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("whole repeat store must not be materialized")),
    )
    return service


@pytest.mark.parametrize("track", ["repeat", "te"])
def test_unscoped_repeat_query_keeps_only_records_overlapping_the_window(monkeypatch, tmp_path, track):
    """A whole-genome repeat page still has to honour the requested window.

    `track=repeat/te` without `seqid` takes the streaming path, which never ran
    the reference iterator's overlap predicate, so a 100..300 window returned
    every chromosome's records.
    """
    service = _window_repeat_service(monkeypatch, tmp_path)

    result = service.get_features(
        "genome-1", annotation_track=track, region_start=100, region_end=300, page=1, page_size=50,
    )

    # Closed-interval overlap: touching either edge still overlaps, one base
    # beyond it does not.
    assert [item["feature_id"] for item in result["items"]] == [
        "inside", "touches-left-edge", "touches-right-edge",
    ]
    assert result["total"] == 3
    assert result["total_pages"] == 1
    assert result["has_more"] is False
    assert all(item["annotation_track"] == "repeat" for item in result["items"])


def test_unscoped_repeat_window_pagination_counts_only_matching_records(monkeypatch, tmp_path):
    """`total`/`total_pages`/`has_more` must describe the window, not the store."""
    service = _window_repeat_service(monkeypatch, tmp_path)

    first = service.get_features(
        "genome-1", annotation_track="repeat", region_start=100, region_end=300, page=1, page_size=2,
    )
    second = service.get_features(
        "genome-1", annotation_track="repeat", region_start=100, region_end=300, page=2, page_size=2,
    )
    empty = service.get_features(
        "genome-1", annotation_track="repeat", region_start=5000, region_end=6000, page=1, page_size=2,
    )

    assert [item["feature_id"] for item in first["items"]] == ["inside", "touches-left-edge"]
    assert first["total"] == 3
    assert first["page"] == 1
    assert first["page_size"] == 2
    assert first["total_pages"] == 2
    assert first["has_more"] is True
    assert [item["feature_id"] for item in second["items"]] == ["touches-right-edge"]
    assert second["total"] == 3
    assert second["page"] == 2
    assert second["total_pages"] == 2
    assert second["has_more"] is False
    assert empty["items"] == []
    assert empty["total"] == 0
    assert empty["total_pages"] == 0
    assert empty["has_more"] is False


def test_unscoped_repeat_query_without_region_keeps_whole_genome_pages(monkeypatch, tmp_path):
    """The unscoped path is only narrowed when a window was actually requested."""
    service = _window_repeat_service(monkeypatch, tmp_path)

    first = service.get_features("genome-1", annotation_track="repeat", page=1, page_size=4)
    second = service.get_features("genome-1", annotation_track="repeat", page=2, page_size=4)

    assert [item["feature_id"] for item in first["items"]] == [
        "inside", "touches-left-edge", "touches-right-edge", "ends-before-window",
    ]
    assert first["total"] == 6
    assert first["page"] == 1
    assert first["total_pages"] == 2
    assert first["has_more"] is True
    assert [item["feature_id"] for item in second["items"]] == ["starts-after-window", "other-chromosome"]
    assert second["total"] == 6
    assert second["has_more"] is False


def _page_service(tmp_path, features, name="repeat_features.json"):
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    (genome_dir / name).write_text(json.dumps({"features": features}), encoding="utf-8")
    return GenomeService(upload_repo=SimpleNamespace(
        genome_dir=lambda _genome_id: genome_dir,
        get_genome_dir=lambda _genome_id: genome_dir,
    ))


def test_paging_copies_only_the_records_on_the_requested_page(tmp_path):
    """Enrichment must happen after slicing, not once per stored record.

    A page of 200 out of 400k records used to copy all 400k before the page was
    cut, so the copy count was independent of page size.
    """
    features = [
        {"feature_id": f"f-{index}", "seqid": "chr1", "type": "repeat_region",
         "start": index + 1, "end": index + 2, "strand": "+", "source": "test"}
        for index in range(5000)
    ]
    service = _page_service(tmp_path, features)

    original_count = [0]

    real_enrich = service._enrich_feature

    def counting_enrich(feature, provenance):
        original_count[0] += 1
        return real_enrich(feature, provenance)

    service._enrich_feature = counting_enrich

    small = service.get_features("genome-1", seqid="chr1", page=1, page_size=10)
    small_copies = original_count[0]
    original_count[0] = 0
    large = service.get_features("genome-1", seqid="chr1", page=1, page_size=100)

    assert small["total"] == 5000
    assert len(small["items"]) == 10
    assert len(large["items"]) == 100
    # Ten times the page must not cost ten times the whole store, and neither
    # may cost anything close to the full 5000 records.
    assert small_copies == 10
    assert original_count[0] == 100


def test_page_items_keep_track_and_format_labels_after_lazy_enrichment(tmp_path):
    features = [
        {"feature_id": f"g-{index}", "seqid": "chr1", "type": "gene",
         "start": index * 10 + 1, "end": index * 10 + 9, "strand": "+"}
        for index in range(300)
    ]
    service = _page_service(tmp_path, features, name="gff_features.json")

    page = service.get_features("genome-1", seqid="chr1", page=2, page_size=50)

    assert page["total"] == 300
    assert [item["feature_id"] for item in page["items"]] == [f"g-{index}" for index in range(50, 100)]
    assert all(item["annotation_track"] == "reference" for item in page["items"])
    assert all(item["annotation_format"] == "gff" for item in page["items"])


def test_window_and_filter_paths_still_enrich_every_returned_record(tmp_path):
    features = [
        {"feature_id": f"g-{index}", "seqid": "chr1", "type": "gene",
         "start": index * 10 + 1, "end": index * 10 + 9, "strand": "+"}
        for index in range(300)
    ]
    service = _page_service(tmp_path, features, name="gff_features.json")

    windowed = service.get_features(
        "genome-1", seqid="chr1", region_start=100, region_end=160, page=1, page_size=500,
    )
    strand = service.get_features("genome-1", seqid="chr1", strand="+", page=1, page_size=5)
    searched = service.get_features("genome-1", seqid="chr1", search="g-7", page=1, page_size=500)

    assert [item["feature_id"] for item in windowed["items"]] == ["g-10", "g-11", "g-12", "g-13", "g-14", "g-15"]
    assert all("annotation_track" in item for item in windowed["items"])
    assert [item["feature_id"] for item in searched["items"]] == [
        "g-7", *[f"g-{index}" for index in range(70, 80)]
    ]
    assert all("annotation_format" in item for item in strand["items"])


def test_page_provenance_is_request_local_and_never_mutates_cached_records(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    service = GenomeService(upload_repo=SimpleNamespace())
    stores = {
        "gff": [{"feature_id": "g", "seqid": "chr1", "type": "gene", "start": 1, "end": 9}],
        "repeat": [{"feature_id": "r", "seqid": "chr1", "type": "repeat_region", "start": 2, "end": 8}],
    }
    baseline = json.dumps(stores, sort_keys=True)
    monkeypatch.setattr(service, "_load_feature_file", lambda _gid, kind, _seqid: stores.get(kind, []))

    def query(track):
        return service.get_features("g", seqid="chr1", annotation_track=track, page_size=1)["items"][0]

    tracks = ["reference", "repeat"] * 100
    with ThreadPoolExecutor(max_workers=8) as pool:
        for track, item in zip(tracks, pool.map(query, tracks), strict=True):
            assert item["annotation_track"] == track
            assert item["feature_id"] == ("g" if track == "reference" else "r")
            assert item.get("annotation_format") == ("gff" if track == "reference" else None)
    assert json.dumps(stores, sort_keys=True) == baseline
    assert not hasattr(service, "_last_annotation_provenance")


def test_filtered_page_provenance_stays_with_its_source(monkeypatch):
    service = GenomeService(upload_repo=SimpleNamespace())
    stores = {
        "gff": [{"feature_id": "skip", "type": "gene", "start": 1, "end": 9}],
        "cds": [{"feature_id": "keep", "type": "CDS", "start": 11, "end": 19}],
    }
    monkeypatch.setattr(service, "_load_feature_file", lambda _gid, kind, _seqid: stores.get(kind, []))
    item = service.get_features("g", feature_type="cds")["items"][0]
    assert item["feature_id"] == "keep"
    assert item["annotation_track"] == "derived"
    assert "annotation_format" not in item


def test_genome_service_canonicalizes_aliases_for_cache_mutations_and_deletion(tmp_path):
    genome_id = "a" * 64
    uploads_dir = tmp_path / "uploads"
    genome_dir = uploads_dir / genome_id[:2] / genome_id
    genome_dir.mkdir(parents=True)
    (genome_dir / "genome_meta.json").write_text(json.dumps({
        "genome_id": genome_id, "name": "reference.fa", "file_size": 20, "indexed": False,
    }), encoding="utf-8")

    class Uploads:
        storage = SimpleNamespace(uploads_dir=uploads_dir)

        def resolve_genome_id(self, value):
            return genome_id if value == "legacy-reference" else value

        def genome_dir(self, value):
            assert value == genome_id
            return genome_dir

        def get_genome_dir(self, value):
            return self.genome_dir(value)

        def delete_genome(self, value):
            assert value == genome_id
            shutil.rmtree(genome_dir)
            return True

    service = GenomeService(upload_repo=Uploads())
    assert service.list_genomes()[0]["name"] == "reference.fa"
    renamed = service.rename_genome("legacy-reference", "renamed-reference.fa")
    assert renamed["genome_id"] == genome_id
    assert service.list_genomes()[0]["name"] == "renamed-reference.fa"
    renamed["name"] = "caller-mutation"
    assert service.get_genome_info("legacy-reference")["name"] == "renamed-reference.fa"
    assert service.delete_genome("legacy-reference") == {"genome_id": genome_id, "deleted": True}


def test_genome_service_filters_cds_by_selected_region(tmp_path):
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    (genome_dir / "gff_features.json").write_text(json.dumps({"features": [
        {"feature_id": "outside", "seqid": "chr1", "type": "gene", "start": 1, "end": 50},
        {"feature_id": "inside", "seqid": "chr1", "type": "CDS", "start": 100, "end": 160},
        {"feature_id": "spanning", "seqid": "chr1", "type": "CDS", "start": 100, "end": 260},
        {"feature_id": "other-chromosome", "seqid": "chr2", "type": "CDS", "start": 100, "end": 160},
    ]}), encoding="utf-8")
    (genome_dir / "cds_features.json").write_text(json.dumps({"features": [
        {"feature_id": "orf-inside", "seqid": "chr1", "source": "orf", "start": 150, "end": 220},
        {"feature_id": "orf-outside", "seqid": "chr1", "source": "orf", "start": 300, "end": 340},
    ]}), encoding="utf-8")

    uploads = SimpleNamespace(genome_dir=lambda _genome_id: genome_dir, get_genome_dir=lambda _genome_id: genome_dir)
    service = GenomeService(upload_repo=uploads)
    result = service.get_features(
        "genome-1", feature_type="cds", seqid="chr1",
        region_start=140, region_end=200, page=1, page_size=50,
    )

    assert {item["feature_id"] for item in result["items"]} == {"inside", "spanning", "orf-inside"}
    spanning = next(item for item in result["items"] if item["feature_id"] == "spanning")
    assert spanning["start"] == 100
    assert spanning["end"] == 260
    assert (genome_dir / "gff_features_by_seqid" / "manifest.json").exists()
    assert (genome_dir / "cds_features_by_seqid" / "manifest.json").exists()


def test_genome_context_includes_annotation_parents_after_paginated_page(tmp_path):
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    child_features = [
        {
            "feature_id": f"cds-{index}", "seqid": "chr1", "type": "CDS", "start": 100 + index, "end": 101 + index,
            "attributes": {"ID": f"protein-{index}", "Parent": "tx-target", "protein_id": f"protein-{index}"},
        }
        for index in range(500)
    ]
    (genome_dir / "gff_features.json").write_text(json.dumps({"features": [
        *child_features,
        {"feature_id": "tx-target", "seqid": "chr1", "type": "mRNA", "start": 1, "end": 1000, "attributes": {"ID": "tx-target", "Parent": "gene-target", "transcript_id": "tx-target"}},
        {"feature_id": "gene-target", "seqid": "chr1", "type": "gene", "start": 1, "end": 1000, "attributes": {"ID": "gene-target", "description": "target function"}},
    ]}), encoding="utf-8")

    service = GenomeService(upload_repo=SimpleNamespace(genome_dir=lambda _genome_id: genome_dir, get_genome_dir=lambda _genome_id: genome_dir))
    without_context = service.get_features("genome-1", seqid="chr1", region_start=1, region_end=1000, page=1, page_size=500)
    assert {item["feature_id"] for item in without_context["items"]}.isdisjoint({"tx-target", "gene-target"})

    result = service.get_features(
        "genome-1", seqid="chr1", region_start=1, region_end=1000,
        page=1, page_size=500, include_ancestors=True,
    )

    assert result["total"] == 502
    assert {item["feature_id"] for item in result["items"]}.issuperset({"tx-target", "gene-target"})
    assert result["annotation_context"] == {
        "ancestors_included": 2,
        "unresolved_parent_ids": [],
        "complete": True,
    }


def test_partition_writer_bounds_open_handles(tmp_path):
    partition_dir = tmp_path / "many_features_by_seqid"
    features = ({"feature_id": str(index), "seqid": f"scaf_{index}", "start": 1, "end": 3} for index in range(300))
    manifest = write_feature_partitions(partition_dir, features)

    assert manifest["feature_count"] == 300
    assert load_feature_partition(partition_dir, "scaf_0")[0]["feature_id"] == "0"
    assert load_feature_partition(partition_dir, "scaf_299")[0]["feature_id"] == "299"


def test_genome_index_prepares_blast_and_defers_bowtie(monkeypatch, tmp_path):
    from primer3.web.services import blast_service, bowtie_service, genome_service

    fasta_path = tmp_path / "reference.fa"
    fasta_path.write_text(">chr1\n" + "ACGT" * 100, encoding="ascii")
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()

    class Uploads:
        storage = SimpleNamespace(uploads_dir=tmp_path)

        def get_path(self, _genome_id):
            return fasta_path

        def genome_dir(self, _genome_id):
            return genome_dir

        def get_genome_dir(self, _genome_id):
            return genome_dir

    class FakeBowtie:
        def __init__(self, upload_repo=None):
            pass

        def availability(self):
            return {"available": True}

        def prepare_genome_index(self, genome_id):
            raise AssertionError("Bowtie indexing is reserved for explicit Bowtie checks")

    class FakeBlast:
        def __init__(self, upload_repo=None):
            pass

        def availability(self):
            return {"available": True}

        def prepare_genome_database(self, genome_id):
            return {"status": "ready", "engine": "NCBI BLAST+", "version": "2.17.0+"}

    monkeypatch.setattr(genome_service, "get_settings", lambda: SimpleNamespace(
        fasta_indexer="python", samtools_bin=None, seqkit_bin=None,
    ))
    monkeypatch.setattr(bowtie_service, "BowtieService", FakeBowtie)
    monkeypatch.setattr(blast_service, "BlastService", FakeBlast)

    info = GenomeService(upload_repo=Uploads()).index_genome("genome-1")

    assert info["indexed"] is True
    assert info["specificity_indexes"] == {
        "bowtie": {"status": "not_prepared", "engine": "Bowtie 1"},
        "blast": {"status": "ready", "engine": "NCBI BLAST+", "version": "2.17.0+"},
    }


def test_genome_info_refreshes_specificity_index_state_from_manifests(monkeypatch, tmp_path):
    from primer3.web.services import blast_service, bowtie_service

    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    (genome_dir / "genome_meta.json").write_text(json.dumps({
        "genome_id": "genome-1",
        "name": "reference.fa",
        "file_size": 400,
        "indexed": True,
        # Preserve versions written by the index jobs; metadata GET must only
        # inspect manifests and never run a version subprocess.
        "specificity_indexes": {
            "bowtie": {"engine": "Bowtie 1", "version": "1.3.1"},
            "blast": {"engine": "NCBI BLAST+", "version": "2.17.0+"},
        },
    }), encoding="utf-8")

    class Uploads:
        def genome_dir(self, _genome_id):
            return genome_dir

        def get_genome_dir(self, _genome_id):
            return genome_dir

    class FakeBowtie:
        def __init__(self, upload_repo=None):
            pass

        def index_status(self, genome_id):
            assert genome_id == "genome-1"
            return {"status": "ready", "scope": "whole_genome", "format": "ebwt"}

        def availability(self):
            raise AssertionError("metadata GET must not resolve executable versions")

    class FakeBlast:
        def __init__(self, upload_repo=None):
            pass

        def index_status(self, genome_id):
            assert genome_id == "genome-1"
            return {"status": "ready", "scope": "whole_genome", "format": "v5"}

        def availability(self):
            raise AssertionError("metadata GET must not resolve executable versions")

    monkeypatch.setattr(bowtie_service, "BowtieService", FakeBowtie)
    monkeypatch.setattr(blast_service, "BlastService", FakeBlast)

    service = GenomeService(upload_repo=Uploads())
    info = service.get_genome_info("genome-1")
    # List reads the same lightweight manifest state and returns a detached copy.
    service._list_cache = [info]
    listed = service.list_genomes()[0]

    assert listed["specificity_indexes"] == info["specificity_indexes"]
    info["specificity_indexes"]["bowtie"]["status"] = "caller-mutated"
    assert service.get_genome_info("genome-1")["specificity_indexes"]["bowtie"]["status"] == "ready"
    assert listed["specificity_indexes"] == {
        "bowtie": {
            "status": "ready", "scope": "whole_genome", "format": "ebwt",
            "engine": "Bowtie 1", "version": "1.3.1",
        },
        "blast": {
            "status": "ready", "scope": "whole_genome", "format": "v5",
            "engine": "NCBI BLAST+", "version": "2.17.0+",
        },
    }


def test_feature_cache_budget_follows_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PRIMER_FEATURE_CACHE_MAX_MB", "0")
    (tmp_path / "disabled").mkdir()
    disabled = _page_service(tmp_path / "disabled", [{"feature_id": "g1", "seqid": "chr1", "type": "gene", "start": 1, "end": 10}])
    assert disabled._feature_cache_max_bytes == 0
    disabled.get_features("genome-1", seqid="chr1", page=1, page_size=10)
    assert disabled._feature_cache == {}, "0 budget must keep partitions out of resident cache"

    monkeypatch.setenv("PRIMER_FEATURE_CACHE_MAX_MB", "128")
    (tmp_path / "enabled").mkdir()
    service = _page_service(tmp_path / "enabled", [{"feature_id": "g1", "seqid": "chr1", "type": "gene", "start": 1, "end": 10}])
    assert service._feature_cache_max_bytes == 128 * 1024 * 1024
