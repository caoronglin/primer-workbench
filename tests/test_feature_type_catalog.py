"""P2-h: the feature-type catalog for a genome/seqid/track.

The catalog answers "which annotation types exist here and how many of each"
without reading the annotation records: the counts are derived in the same pass
that already writes the per-seqid partitions, so no request may scan the GFF.
Legacy stores written before the histogram existed must say so rather than
invent counts.
"""

from __future__ import annotations

import json

from primer3.web.genome.feature_store import write_feature_store
from primer3.web.repositories.upload_repository import get_upload_repository

FASTA = ">chr1\n" + "ACGT" * 250 + "\n>chr2\n" + "ACGT" * 250 + "\n"


def _gff(rows: str) -> str:
    return "##gff-version 3\n" + rows


GFF = _gff(
    "chr1\ttest\tgene\t101\t200\t.\t+\t.\tID=g1\n"
    "chr1\ttest\tmRNA\t101\t200\t.\t+\t.\tID=g1-T1;Parent=g1\n"
    "chr1\ttest\texon\t101\t140\t.\t+\t.\tID=g1-E1;Parent=g1-T1\n"
    "chr1\ttest\tCDS\t104\t137\t.\t+\t0\tID=g1-C1;Parent=g1-T1\n"
    "chr1\ttest\tcustom_wobble\t150\t160\t.\t+\t.\tID=c1\n"
    "chr2\ttest\tgene\t50\t120\t.\t-\t.\tID=g2\n"
    "chr2\ttest\tCDS\t53\t117\t.\t-\t0\tID=g2-C1;Parent=g2\n"
)
REPEAT = _gff(
    "chr1\ttest\trepeat_region\t10\t80\t.\t+\t.\tID=r1\n"
    "chr1\ttest\tLTR_retrotransposon\t90\t150\t.\t+\t.\tID=r2\n"
)


def _upload_genome(client, gff: str, repeat: str | None = None) -> str:
    response = client.post(
        "/api/v1/genomes",
        files={"file": ("ref.fa", FASTA.encode("utf-8"), "application/octet-stream")},
    )
    assert response.status_code == 200, response.text
    genome_id = response.json()["genome_id"]
    _wait_for_index(client, genome_id)
    files = {"annotation": ("genes.gff3", gff.encode("utf-8"), "text/plain")}
    fields = {"annotation_type": "gff3"}
    if repeat is not None:
        files["repeat_annotation"] = ("repeats.gff3", repeat.encode("utf-8"), "text/plain")
        fields["repeat_annotation_type"] = "gff3"
    attach = client.post(f"/api/v1/genomes/{genome_id}/supporting-files", files=files, data=fields)
    assert attach.status_code == 200, attach.text
    return genome_id


def _wait_for_index(client, genome_id: str) -> None:
    """Indexing is asynchronous; poll the genome itself, which is what a client does."""
    import time

    for _ in range(600):
        info = client.get(f"/api/v1/genomes/{genome_id}").json()
        if info.get("indexed"):
            return
        time.sleep(0.1)
    raise AssertionError("genome index did not finish")


def test_catalog_reports_reference_types_with_whole_seqid_counts(client):
    genome_id = _upload_genome(client, GFF)

    response = client.get(f"/api/v1/genomes/{genome_id}/feature-types")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["available"] is True
    assert body["rebuild_required"] is False
    assert body["track"] == "reference"
    counts = {row["type"]: row["count"] for row in body["types"]}
    # chr1 + chr2 combined: 2 gene, 1 mRNA, 1 exon, 2 CDS, 1 custom type.
    assert counts == {"gene": 2, "mRNA": 1, "exon": 1, "CDS": 2, "custom_wobble": 1}
    # The original annotation spelling is preserved verbatim, never normalized.
    assert "custom_wobble" in counts


def test_catalog_scopes_to_one_seqid_and_keeps_tracks_apart(client):
    genome_id = _upload_genome(client, GFF, REPEAT)

    chr1 = client.get(f"/api/v1/genomes/{genome_id}/feature-types", params={"seqid": "chr1"}).json()
    chr1_counts = {row["type"]: row["count"] for row in chr1["types"]}
    assert chr1_counts == {"gene": 1, "mRNA": 1, "exon": 1, "CDS": 1, "custom_wobble": 1}
    assert chr1["seqid"] == "chr1"

    chr2 = client.get(f"/api/v1/genomes/{genome_id}/feature-types", params={"seqid": "chr2"}).json()
    assert {row["type"]: row["count"] for row in chr2["types"]} == {"gene": 1, "CDS": 1}

    repeat = client.get(f"/api/v1/genomes/{genome_id}/feature-types", params={"track": "repeat"}).json()
    repeat_counts = {row["type"]: row["count"] for row in repeat["types"]}
    assert repeat_counts == {"repeat_region": 1, "LTR_retrotransposon": 1}
    assert repeat["available"] is True


def test_catalog_counts_come_from_the_store_not_from_a_record_scan(client, monkeypatch):
    genome_id = _upload_genome(client, GFF)

    def _forbidden(*args, **kwargs):  # pragma: no cover - must never run
        raise AssertionError("catalog must not read annotation records")

    monkeypatch.setattr(
        "primer3.web.genome.feature_store.load_feature_partition",
        _forbidden,
    )
    monkeypatch.setattr("primer3.web.genome.feature_store.iter_feature_json", _forbidden)

    body = client.get(f"/api/v1/genomes/{genome_id}/feature-types").json()
    assert body["available"] is True
    assert any(row["type"] == "gene" for row in body["types"])


def test_legacy_store_without_a_histogram_builds_one_lazily(client):
    genome_id = _upload_genome(client, GFF)

    # Rewrite the manifest the way a store written before the histogram existed
    # looks: counts and partitions intact, no type_counts at all.
    genome_dir = get_upload_repository().genome_dir(genome_id)
    partition_dir = genome_dir / "gff_features_by_seqid"
    manifest_path = partition_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.pop("type_counts", None)
    manifest.pop("types", None)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert not (partition_dir / "type_histogram.json").exists()

    response = client.get(f"/api/v1/genomes/{genome_id}/feature-types")
    assert response.status_code == 200, response.text
    body = response.json()
    # 2026-10-18: the catalog is rebuilt from the partitions once instead of
    # leaving the type filter permanently unavailable.
    assert body["available"] is True
    assert body["rebuild_required"] is False
    assert sum(row["count"] for row in body["types"]) == manifest["feature_count"]
    assert (partition_dir / "type_histogram.json").exists()

    # The published sidecar answers the next call without another scan.
    second = client.get(f"/api/v1/genomes/{genome_id}/feature-types").json()
    assert second["available"] is True
    assert second["types"] == body["types"]


def test_catalog_returns_an_empty_honest_answer_for_a_genome_without_annotations(client):
    genome_id = _upload_genome(client, GFF, REPEAT)
    # Different bytes: genome ids are content addressed, so reusing the same
    # FASTA would return the annotated genome above.
    plain = ">chrA\n" + "TTGCA" * 100 + "\n"
    upload = client.post(
        "/api/v1/genomes",
        files={"file": ("plain.fa", plain.encode("utf-8"), "application/octet-stream")},
    )
    assert upload.status_code == 200, upload.text
    other = upload.json()["genome_id"]
    _wait_for_index(client, other)

    assert genome_id != other
    body = client.get(f"/api/v1/genomes/{other}/feature-types").json()
    assert body["available"] is True
    assert body["types"] == []
    assert body["total"] == 0


def test_catalog_rejects_an_unknown_track(client):
    genome_id = _upload_genome(client, GFF)
    response = client.get(f"/api/v1/genomes/{genome_id}/feature-types", params={"track": "nope"})
    assert response.status_code == 422


def test_partition_manifest_carries_the_histogram_from_the_same_pass(tmp_path):
    """The histogram is a by-product of the single partitioning pass."""
    from primer3.web.genome.feature_store import load_partition_manifest

    features = [
        {"feature_id": "a", "seqid": "chr1", "type": "gene", "start": 1, "end": 2},
        {"feature_id": "b", "seqid": "chr1", "type": "gene", "start": 3, "end": 4},
        {"feature_id": "c", "seqid": "chr2", "type": "CDS", "start": 5, "end": 6},
    ]
    manifest = write_feature_store(tmp_path / "gff_features_by_seqid", tmp_path / "gff_features.json", features)

    assert manifest["type_counts"] == {"chr1": {"gene": 2}, "chr2": {"CDS": 1}}
    assert manifest["types"] == {"gene": 2, "CDS": 1}
    stored = load_partition_manifest(tmp_path / "gff_features_by_seqid")
    assert stored["type_counts"] == {"chr1": {"gene": 2}, "chr2": {"CDS": 1}}
