"""Genome list cache correctness and paginated/filtered list API."""
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from primer3.web import create_app
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage


def _write_genome(uploads_dir: Path, genome_id: str, name: str, **extra) -> Path:
    genome_dir = uploads_dir / genome_id[:2] / genome_id
    genome_dir.mkdir(parents=True, exist_ok=True)
    metadata = {
        "genome_id": genome_id,
        "name": name,
        "file_size": 1234,
        "sequence_count": 2,
        "indexed": True,
        "annotation_filenames": {},
        "specificity_indexes": {},
    }
    metadata.update(extra)
    (genome_dir / "genome_meta.json").write_text(json.dumps(metadata), encoding="utf-8")
    return genome_dir


def _ids(count: int) -> list[str]:
    return [f"{index:064x}" for index in range(1, count + 1)]


def _service(tmp_path) -> GenomeService:
    root = tmp_path / "data"
    root.mkdir(parents=True, exist_ok=True)
    return GenomeService(upload_repo=UploadRepository(UploadStorage(root)))


def test_list_is_sorted_and_reused_until_the_files_change(tmp_path):
    service = _service(tmp_path)
    first_id, second_id = _ids(2)
    uploads_dir = tmp_path / "data"
    _write_genome(uploads_dir, first_id, "zeta")
    second_dir = _write_genome(uploads_dir, second_id, "alpha")

    first = service.list_genomes()
    assert [entry["name"] for entry in first] == ["alpha", "zeta"]
    warm = service.list_genomes()
    assert [entry["genome_id"] for entry in warm] == [entry["genome_id"] for entry in first]

    # A metadata rewrite (new mtime/size) must be picked up even though the
    # cached snapshot was warm.
    metadata = json.loads((second_dir / "genome_meta.json").read_text(encoding="utf-8"))
    metadata["name"] = "beta"
    (second_dir / "genome_meta.json").write_text(json.dumps(metadata), encoding="utf-8")
    assert [entry["name"] for entry in service.list_genomes()] == ["beta", "zeta"]


def test_annotation_partition_created_outside_the_metadata_is_refreshed(tmp_path):
    service = _service(tmp_path)
    genome_id = _ids(1)[0]
    genome_dir = _write_genome(tmp_path / "data", genome_id, "reference")
    service.list_genomes()
    # A partition published by a job that did not bump genome_meta.json still
    # changes the genome directory mtime and must refresh the derived counts.
    previous_stat = genome_dir.stat()
    partition = genome_dir / "gff_features_by_seqid"
    partition.mkdir()
    (partition / "manifest.json").write_text(json.dumps({"feature_count": 7}), encoding="utf-8")
    # Ensure a distinct directory version even on coarse-timestamp CI filesystems.
    os.utime(genome_dir, ns=(previous_stat.st_atime_ns, previous_stat.st_mtime_ns + 2_000_000_000))
    assert genome_dir.stat().st_mtime_ns != previous_stat.st_mtime_ns
    entry = service.list_genomes()[0]
    assert entry["features_count"] == 7
    assert entry["annotation_feature_counts"]["gff"] == 7
    assert entry["has_gff"] is True


def test_rename_invalidates_the_list_cache(tmp_path):
    service = _service(tmp_path)
    genome_id = _ids(1)[0]
    _write_genome(tmp_path / "data", genome_id, "before")
    service.list_genomes()
    service.rename_genome(genome_id, "after")
    assert service.list_genomes()[0]["name"] == "after"


@pytest.fixture
def client(tmp_path, monkeypatch):
    data = tmp_path / "data"
    uploads_dir = data / "uploads"
    for index, genome_id in enumerate(_ids(5)):
        _write_genome(uploads_dir, genome_id, f"species {index}", annotation_filenames={f"notes-{index}.gff3": {}})
    monkeypatch.setenv("PRIMER_DATA_DIR", str(data))
    with TestClient(create_app()) as test_client:
        yield test_client


def test_paginated_list_reports_total_and_slice(client):
    response = client.get("/api/v1/genomes", params={"limit": 2, "offset": 1})
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 5
    assert body["limit"] == 2
    assert body["offset"] == 1
    assert len(body["genomes"]) == 2
    full = client.get("/api/v1/genomes").json()
    assert full["total"] == 5
    assert [entry["genome_id"] for entry in body["genomes"]] == [entry["genome_id"] for entry in full["genomes"][1:3]]


def test_offset_beyond_total_is_an_empty_page(client):
    body = client.get("/api/v1/genomes", params={"limit": 10, "offset": 50}).json()
    assert body["genomes"] == []
    assert body["total"] == 5


def test_query_filter_is_case_insensitive_and_paginated(client):
    body = client.get("/api/v1/genomes", params={"q": "SPECIES 3"}).json()
    assert body["total"] == 1
    assert body["genomes"][0]["name"] == "species 3"
    notes = client.get("/api/v1/genomes", params={"q": "notes-4"}).json()
    assert notes["total"] == 1
    none = client.get("/api/v1/genomes", params={"q": "no-such-name"}).json()
    assert none == {"genomes": [], "total": 0, "limit": None, "offset": 0}


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 501}, {"offset": -1}])
def test_invalid_pagination_is_rejected(client, params):
    response = client.get("/api/v1/genomes", params=params)
    assert response.status_code == 422


def test_name_conflict_markers_are_computed_over_the_whole_library(client, tmp_path):
    # Two entries share a display name; the page still marks the conflict even
    # though both rows are on the same page here, and the count is library-wide.
    data = tmp_path / "data"
    uploads_dir = data / "uploads"
    first_id, second_id = "f" * 64, "e" * 64
    _write_genome(uploads_dir, first_id, "duplicate")
    _write_genome(uploads_dir, second_id, "duplicate")
    # The running client's service already cached the five fixture genomes;
    # its directory scan picks the new entries up on the next cold list.
    service = client.app.state.genome_service if hasattr(client.app.state, "genome_service") else None
    if service is not None:
        service._list_cache = None
    body = client.get("/api/v1/genomes", params={"q": "duplicate", "limit": 1}).json()
    assert body["total"] == 2
    entry = body["genomes"][0]
    assert entry["name_conflict"] is True
    assert entry["name_conflict_count"] == 2


def test_source_filter_separates_bundled_and_uploaded(client, tmp_path):
    uploads_dir = tmp_path / "data" / "uploads"
    reference_id = "a" * 64
    _write_genome(uploads_dir, reference_id, "bundled reference", resource_id="demo-genome")
    service = client.app.state.genome_service if hasattr(client.app.state, "genome_service") else None
    if service is not None:
        service._list_cache = None
    references = client.get("/api/v1/genomes", params={"source": "reference", "limit": 10}).json()
    assert references["total"] == 1
    assert references["genomes"][0]["genome_id"] == reference_id
    uploads = client.get("/api/v1/genomes", params={"source": "upload", "limit": 10}).json()
    assert uploads["total"] == 5
    all_rows = client.get("/api/v1/genomes", params={"source": "all", "limit": 10}).json()
    assert all_rows["total"] == 6


def test_service_page_applies_query_source_and_pagination(tmp_path):
    service = _service(tmp_path)
    uploads_dir = tmp_path / "data"
    ids = _ids(6)
    for index, genome_id in enumerate(ids):
        _write_genome(uploads_dir, genome_id, f"row {index}", resource_id="demo" if index < 2 else None)
    page, total = service.list_genomes_page(limit=2, offset=1, query="row", source="upload")
    assert total == 4
    assert [entry["name"] for entry in page] == ["row 3", "row 4"]
    page, total = service.list_genomes_page(limit=2, offset=0, source="reference")
    assert total == 2
    assert all(entry.get("resource_id") for entry in page)
    page, total = service.list_genomes_page(query="ROW 5")
    assert total == 1 and page[0]["name"] == "row 5"


def test_page_cache_reuses_records_within_ttl_and_service_mutation_invalidates(tmp_path, monkeypatch):
    from primer3.web.services import genome_service as module

    clock = {"now": module.time.monotonic()}
    monkeypatch.setattr(module.time, "monotonic", lambda: clock["now"])
    service = _service(tmp_path)
    genome_id = _ids(1)[0]
    _write_genome(tmp_path / "data", genome_id, "cached-name")
    first, total = service.list_genomes_page(limit=50)
    assert total == 1 and first[0]["name"] == "cached-name"

    # A direct on-disk edit without a service call may lag by the short TTL.
    meta_path = tmp_path / "data" / genome_id[:2] / genome_id / "genome_meta.json"
    previous_stat = meta_path.stat()
    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    metadata["name"] = "disk-edited"
    meta_path.write_text(json.dumps(metadata), encoding="utf-8")
    # The cache uses (mtime_ns, size). These equal-length names must have a
    # distinct file version even on filesystems with coarse timestamp resolution.
    os.utime(meta_path, ns=(previous_stat.st_atime_ns, previous_stat.st_mtime_ns + 2_000_000_000))
    assert meta_path.stat().st_mtime_ns != previous_stat.st_mtime_ns
    cached, _ = service.list_genomes_page(limit=50)
    assert cached[0]["name"] == "cached-name"

    # Advance monotonic time past the TTL: the next page sees the disk edit.
    clock["now"] += module._PAGE_RECORDS_TTL_SECONDS + 0.1
    refreshed, _ = service.list_genomes_page(limit=50)
    assert refreshed[0]["name"] == "disk-edited"

    # A service mutation invalidates the snapshot immediately.
    service.rename_genome(genome_id, "renamed-through-service")
    renamed, _ = service.list_genomes_page(limit=50)
    assert renamed[0]["name"] == "renamed-through-service"


def test_metadata_publish_invalidates_page_cache_after_full_list_rebuild(tmp_path):
    service = _service(tmp_path)
    first_id, second_id = _ids(2)
    _write_genome(tmp_path / "data", first_id, "first")
    _write_genome(tmp_path / "data", second_id, "second")

    # Populate the page snapshot before the rename.
    page, _ = service.list_genomes_page(limit=50)
    assert all(row["name_conflict_count"] == 1 for row in page)

    service.rename_genome(second_id, "first")
    # A concurrent/full-list reader can repopulate _list_cache with the same
    # ids before the next page request. The page snapshot must still be gone.
    full = service.list_genomes()
    assert [row["name"] for row in full] == ["first", "first"]
    # Model the concurrent reader rebuilding the same id order while the old
    # page snapshot is still live. This is the interleaving that makes merely
    # clearing _list_cache insufficient.
    with service._meta_lock:
        service._list_cache = [first_id, second_id]
    page, _ = service.list_genomes_page(limit=50)
    assert {row["genome_id"]: row["name_conflict_count"] for row in page} == {
        first_id: 2,
        second_id: 2,
    }


def test_full_list_stays_eager_while_page_is_cached(tmp_path, monkeypatch):
    service = _service(tmp_path)
    genome_id = _ids(1)[0]
    _write_genome(tmp_path / "data", genome_id, "eager-name")
    service.list_genomes_page(limit=50)  # populate the page cache
    metadata = json.loads((tmp_path / "data" / genome_id[:2] / genome_id / "genome_meta.json").read_text(encoding="utf-8"))
    metadata["name"] = "eager-edited"
    (tmp_path / "data" / genome_id[:2] / genome_id / "genome_meta.json").write_text(json.dumps(metadata), encoding="utf-8")
    # The full list keeps the historical eager-refresh contract.
    assert service.list_genomes()[0]["name"] == "eager-edited"


def test_cold_page_refreshes_only_the_rows_it_returns(tmp_path):
    service = _service(tmp_path)
    ids = _ids(3)
    for index, genome_id in enumerate(ids):
        genome_dir = _write_genome(tmp_path / "data", genome_id, f"cold row {index}")
        if index == 0:
            # Derived state that only the full manifest refresh can report.
            partition = genome_dir / "gff_features_by_seqid"
            partition.mkdir()
            (partition / "manifest.json").write_text(json.dumps({"feature_count": 9}), encoding="utf-8")

    rows, total = service.list_genomes_page(limit=1)
    assert total == 3 and len(rows) == 1
    assert rows[0]["features_count"] == 9
    assert rows[0]["has_gff"] is True
    assert "_PENDING_SNAPSHOT" not in rows[0] and "__pending_snapshot__" not in rows[0]
    # Only the returned row was fully loaded/refreshed; the other two were read
    # as cheap metadata for sorting/filtering.
    assert len(service._genome_meta) == 1


def test_cold_page_rows_match_the_eager_full_list(tmp_path):
    service = _service(tmp_path)
    for index, genome_id in enumerate(_ids(4)):
        _write_genome(tmp_path / "data", genome_id, f"row {index}")
    page, total = service.list_genomes_page(limit=10)
    full = service.list_genomes()
    assert total == len(full)
    for page_row, full_row in zip(page, full):
        assert page_row["genome_id"] == full_row["genome_id"]
        assert page_row["name"] == full_row["name"]
        assert page_row["name_conflict_count"] == full_row["name_conflict_count"]
        assert page_row["features_count"] == full_row["features_count"]


def test_cold_page_source_filter_uses_metadata_flags(tmp_path):
    service = _service(tmp_path)
    upload_id, reference_id = _ids(2)
    _write_genome(tmp_path / "data", upload_id, "plain upload")
    _write_genome(tmp_path / "data", reference_id, "bundled genome", resource_id="resource-1", is_demo_resource=True)
    references, total = service.list_genomes_page(limit=10, source="reference")
    assert total == 1 and references[0]["genome_id"] == reference_id
    uploads_only, total = service.list_genomes_page(limit=10, source="upload")
    assert total == 1 and uploads_only[0]["genome_id"] == upload_id


def test_cold_page_conflict_markers_are_computed_before_refresh(tmp_path):
    service = _service(tmp_path)
    first_id, second_id = _ids(2)
    _write_genome(tmp_path / "data", first_id, "duplicate name")
    _write_genome(tmp_path / "data", second_id, "duplicate name")
    rows, total = service.list_genomes_page(limit=1)
    assert total == 2 and len(rows) == 1
    assert rows[0]["name_conflict"] is True
    assert rows[0]["name_conflict_count"] == 2


def test_ttl_expiry_revalidates_unchanged_rows_without_rereading_metadata(tmp_path, monkeypatch):
    from primer3.web.services import genome_service as module

    service = _service(tmp_path)
    for index, genome_id in enumerate(_ids(3)):
        _write_genome(tmp_path / "data", genome_id, f"row {index}")
    service.list_genomes_page(limit=50)  # cold build: reads all three metadata files

    reads: list[str] = []
    original = service._read_index_metadata
    monkeypatch.setattr(service, "_read_index_metadata", lambda gid, root: (reads.append(gid), original(gid, root))[1])
    clock = {"now": module.time.monotonic()}
    monkeypatch.setattr(module.time, "monotonic", lambda: clock["now"])
    clock["now"] += module._PAGE_RECORDS_TTL_SECONDS + 0.1

    rows, total = service.list_genomes_page(limit=50)
    assert total == 3 and len(rows) == 3
    assert reads == [], "unchanged rows must be kept by metadata version, not re-parsed"


def test_ttl_expiry_notices_externally_added_and_removed_genomes(tmp_path, monkeypatch):
    from primer3.web.services import genome_service as module

    service = _service(tmp_path)
    data = tmp_path / "data"
    ids = _ids(3)
    for index, genome_id in enumerate(ids[:2]):
        _write_genome(data, genome_id, f"row {index}")
    assert service.list_genomes_page(limit=50)[1] == 2

    clock = {"now": module.time.monotonic()}
    monkeypatch.setattr(module.time, "monotonic", lambda: clock["now"])
    clock["now"] += module._PAGE_RECORDS_TTL_SECONDS + 0.1

    _write_genome(data, ids[2], "row 2")  # external addition
    (data / ids[0][:2] / ids[0] / "genome_meta.json").unlink()  # external removal
    rows, total = service.list_genomes_page(limit=50)
    assert total == 2
    assert sorted(entry["name"] for entry in rows) == ["row 1", "row 2"]


def test_cold_list_refresh_lists_each_genome_directory_once(tmp_path, monkeypatch):
    from primer3.web.services import genome_service as module

    service = _service(tmp_path)
    for index, genome_id in enumerate(_ids(3)):
        _write_genome(tmp_path / "data", genome_id, f"row {index}")

    calls: list[str] = []
    real_listdir = module.os.listdir

    def counting_listdir(path):
        calls.append(str(path))
        return real_listdir(path)

    monkeypatch.setattr(module.os, "listdir", counting_listdir)
    assert len(service.list_genomes()) == 3
    # Annotation refresh must inspect each genome directory once, not once per
    # annotation kind (the old path did three manifest existence checks).
    assert len(calls) == 3
    assert len(set(calls)) == 3


def test_partition_manifest_is_found_even_when_metadata_persisted_no_count(tmp_path):
    service = _service(tmp_path)
    genome_id = _ids(1)[0]
    genome_dir = _write_genome(tmp_path / "data", genome_id, "with partition")
    partition = genome_dir / "gff_features_by_seqid"
    partition.mkdir()
    (partition / "manifest.json").write_text(json.dumps({"feature_count": 11}), encoding="utf-8")
    row = service.list_genomes()[0]
    assert row["has_gff"] is True
    assert row["features_count"] == 11
    assert row["annotation_feature_counts"]["gff"] == 11


def test_concurrent_page_reads_are_consistent(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    service = _service(tmp_path)
    for index, genome_id in enumerate(_ids(120)):
        _write_genome(tmp_path / "data", genome_id, f"conc {index:03d}")
    service.list_genomes_page(limit=50)  # cold build once so workers share the TTL snapshot

    def page_worker(worker_index):
        offset = (worker_index % 3) * 50
        rows, total = service.list_genomes_page(limit=50, offset=offset)
        return total, len(rows), offset

    def full_worker(_worker_index):
        return len(service.list_genomes())

    with ThreadPoolExecutor(max_workers=8) as pool:
        page_results = list(pool.map(page_worker, range(48)))
        full_results = list(pool.map(full_worker, range(8)))

    assert all(total == 120 and shown == min(50, 120 - offset) for total, shown, offset in page_results)
    assert all(count == 120 for count in full_results)


def test_api_page_payloads_are_detached_from_the_service_cache(client):
    first = client.get("/api/v1/genomes", params={"limit": 2}).json()
    first["genomes"][0]["annotation_filenames"]["poison.gff3"] = {"feature_count": 1}
    first["genomes"][0]["name"] = "mutated by a caller"
    second = client.get("/api/v1/genomes", params={"limit": 2}).json()
    assert "poison.gff3" not in second["genomes"][0]["annotation_filenames"]
    assert second["genomes"][0]["name"] != "mutated by a caller"


# ---------------------------------------------------------------------------
# summary view (template selectors): selector fields only, no manifest refresh
# ---------------------------------------------------------------------------
def test_summary_view_matches_full_rows_on_selector_fields(client):
    summary = client.get("/api/v1/genomes", params={"view": "summary", "limit": 10}).json()
    full = client.get("/api/v1/genomes", params={"limit": 10}).json()
    assert summary["total"] == full["total"] == 5
    assert [row["genome_id"] for row in summary["genomes"]] == [row["genome_id"] for row in full["genomes"]]
    for summary_row, full_row in zip(summary["genomes"], full["genomes"]):
        for key in ("genome_id", "name", "indexed", "sequence_count",
                    "name_conflict", "name_conflict_count"):
            assert summary_row[key] == full_row.get(key), key
        for key in ("has_gff", "has_fai"):
            if key in full_row:
                assert summary_row[key] == full_row[key], key
        assert summary_row["seqids"] == (full_row.get("seqids") or [])
    # The summary deliberately omits the heavy derived structures and annotation
    # filename maps (selectors get those from the per-genome detail request).
    assert "specificity_indexes" not in summary["genomes"][0]
    assert "annotation_feature_counts" not in summary["genomes"][0]
    assert "annotation_filenames" not in summary["genomes"][0]


def test_summary_view_supports_filters_and_rejects_unknown_view(client):
    assert client.get("/api/v1/genomes", params={"view": "summary", "q": "species 3"}).json()["total"] == 1
    assert client.get("/api/v1/genomes", params={"view": "summary", "source": "reference"}).json()["total"] == 0
    assert client.get("/api/v1/genomes", params={"view": "everything"}).status_code == 422


def test_summary_view_skips_the_manifest_refresh(tmp_path):
    service = _service(tmp_path)
    genome_id = _ids(1)[0]
    genome_dir = _write_genome(tmp_path / "data", genome_id, "selector row")
    partition = genome_dir / "gff_features_by_seqid"
    partition.mkdir()
    (partition / "manifest.json").write_text(json.dumps({"feature_count": 9}), encoding="utf-8")

    # The summary runs first on a cold service: it reports the persisted
    # selector fields without the per-row manifest refresh.
    summary_rows, total = service.list_genomes_summary_page(limit=10)
    assert total == 1
    assert summary_rows[0]["has_gff"] is False
    assert "features_count" not in summary_rows[0]
    # The full page reconciles manifests and reports the attached annotation.
    full_rows, _ = service.list_genomes_page(limit=10)
    assert full_rows[0]["has_gff"] is True
    assert full_rows[0]["features_count"] == 9
