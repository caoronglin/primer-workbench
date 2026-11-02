"""Regression tests for annotation attach and canonical payload resolution.

Reported defect: ``POST /api/v1/genomes/<unknown 64-hex id>/annotations``
answered 200 and materialised ``uploads/<xx>/<id>/`` whose only file was the
annotation.  ``list_genomes`` then reported the uploaded ``genes.gff3`` as a
genome with ``indexed: false``, because ``get_genome_info`` found no
``genome_meta.json`` and ``UploadStorage.get_path`` returned the annotation
sidecar as the "biological payload".

The contract pinned here is:

* an annotation (reference or repeat role) may only be attached to a genome
  that genuinely exists (metadata and/or a biological payload);
* an unknown id answers 404 ``not_found`` and leaves the storage tree byte-for-
  byte unchanged, including ``GET /genomes``;
* ``get_path`` never resolves an annotation/index sidecar as the payload, but
  still resolves a real payload with or without an upload manifest.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from primer3.web.errors import NotFoundError
from primer3.web.storage.uploads import UploadStorage

UNKNOWN_ID = "e" * 64

GFF3 = (
    "##gff-version 3\n"
    "chr1\ttest\tgene\t1\t28\t.\t+\t.\tID=gene1\n"
    "chr1\ttest\tCDS\t1\t24\t.\t+\t0\tID=cds1;Parent=gene1\n"
)
TINY_SEQUENCE = "ACGTACGTACGTACGTACGTACGTACGTACGTACGT"


def _use_tmp_data_dir(tmp_path: Path, monkeypatch) -> Path:
    """Point settings *and* the module singletons at a throwaway data volume."""
    data_dir = tmp_path / "data"
    monkeypatch.setenv("PRIMER_DATA_DIR", str(data_dir))
    from primer3.web.repositories import upload_repository
    from primer3.web.services import genome_service as genome_service_module

    monkeypatch.setattr(upload_repository, "_repo", None)
    monkeypatch.setattr(genome_service_module, "_service", None)
    return data_dir


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Real TestClient bound to a temp data dir (shadows the session fixture)."""
    _use_tmp_data_dir(tmp_path, monkeypatch)
    from primer3.web.app import create_app

    with TestClient(create_app()) as c:
        yield c


def _uploads_dir() -> Path:
    from primer3.web.repositories.upload_repository import get_upload_repository

    return get_upload_repository().storage.uploads_dir


def _tree(root: Path) -> set[str]:
    if not root.exists():
        return set()
    return {str(path.relative_to(root)) for path in root.rglob("*")}


def _genome_dir(genome_id: str) -> Path:
    return _uploads_dir() / genome_id[:2] / genome_id


def _storage(tmp_path, monkeypatch) -> UploadStorage:
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    return UploadStorage(tmp_path / "uploads")


# ---------------------------------------------------------------------------
# HTTP: annotating an unknown genome must 404 and create nothing
# ---------------------------------------------------------------------------


class TestAnnotationRequiresExistingGenome:
    @pytest.mark.parametrize(
        ("route", "annotation_type", "filename"),
        [
            ("/api/v1/genomes/{genome_id}/annotations", "gff3", "genes.gff3"),
            ("/api/v1/genomes/{genome_id}/repeat-annotations", "gff3", "te.gff3"),
        ],
        ids=["reference-role", "repeat-role"],
    )
    def test_unknown_genome_is_404_and_creates_no_state(
        self, client, route, annotation_type, filename,
    ):
        uploads = _uploads_dir()
        before_tree = _tree(uploads)
        before_list = client.get("/api/v1/genomes").json()

        response = client.post(
            route.format(genome_id=UNKNOWN_ID),
            files={"file": (filename, GFF3.encode(), "text/plain")},
            data={"annotation_type": annotation_type},
        )

        assert response.status_code == 404, response.text
        body = response.json()
        assert body["error"]["code"] == "not_found"
        assert body["error"]["details"]["id"] == UNKNOWN_ID
        assert UNKNOWN_ID in body["error"]["message"]
        # No directory, no lock file, no annotation, and no phantom genome list
        # entry may survive a rejected attach.
        assert _tree(uploads) == before_tree
        assert not _genome_dir(UNKNOWN_ID).exists()
        assert client.get("/api/v1/genomes").json() == before_list
        assert client.get(f"/api/v1/genomes/{UNKNOWN_ID}").status_code == 404

    def test_existing_genome_still_accepts_annotation(self, client):
        from primer3.web.services.genome_service import get_genome_service

        service = get_genome_service()
        saved = service.save_sequence_as_genome("tiny-reference", TINY_SEQUENCE)
        genome_id = saved["file_hash"]

        response = client.post(
            f"/api/v1/genomes/{genome_id}/annotations",
            files={"file": ("genes.gff3", GFF3.encode(), "text/plain")},
            data={"annotation_type": "gff3"},
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["feature_count"] == 2
        assert payload["type"] == "gff"
        assert payload["role"] == "reference"
        info = client.get(f"/api/v1/genomes/{genome_id}").json()
        assert info["has_gff"] is True
        assert info["features_count"] == 2
        assert info["annotation_feature_counts"] == {"gff": 2}
        assert info["annotation_filenames"] == {"gff": "genes.gff3"}

    def test_existing_genome_accepts_repeat_without_replacing_gene_models(self, client):
        from primer3.web.services.genome_service import get_genome_service

        service = get_genome_service()
        genome_id = service.save_sequence_as_genome("tiny-reference", TINY_SEQUENCE)["file_hash"]

        reference = client.post(
            f"/api/v1/genomes/{genome_id}/annotations",
            files={"file": ("genes.gff3", GFF3.encode(), "text/plain")},
            data={"annotation_type": "gff3"},
        )
        assert reference.status_code == 200, reference.text

        repeat = client.post(
            f"/api/v1/genomes/{genome_id}/repeat-annotations",
            files={"file": ("te.gff3", GFF3.encode(), "text/plain")},
            data={"annotation_type": "gff3"},
        )
        assert repeat.status_code == 200, repeat.text
        assert repeat.json()["role"] == "repeat"
        info = client.get(f"/api/v1/genomes/{genome_id}").json()
        assert info["annotation_feature_counts"] == {"gff": 2, "repeat": 2}
        assert info["annotation_filenames"] == {"gff": "genes.gff3", "repeat": "te.gff3"}
        assert info["features_count"] == 4


# ---------------------------------------------------------------------------
# Storage: the fallback must never resolve an annotation/index as the payload
# ---------------------------------------------------------------------------


class TestPayloadFallback:
    def test_annotation_only_directory_has_no_payload(self, tmp_path, monkeypatch):
        storage = _storage(tmp_path, monkeypatch)
        genome_dir = storage.get_genome_dir(UNKNOWN_ID)
        (genome_dir / "genes.gff3").write_text(GFF3, encoding="utf-8")
        (genome_dir / "fasta_index.json").write_text("{}", encoding="utf-8")
        (genome_dir / "reference.fa.fai").write_text("chr1\t4\t6\t4\t5\n", encoding="utf-8")

        assert storage.get_path(UNKNOWN_ID) is None

    @pytest.mark.parametrize(
        "sidecar",
        ["genes.gff", "genes.gtf", "regions.bed", "regions.tsv", "regions.csv",
         "meta2.json", "genes.gff3.gz", "regions.bed.bgz"],
    )
    def test_never_resolves_an_annotation_or_index_sidecar(self, tmp_path, monkeypatch, sidecar):
        storage = _storage(tmp_path, monkeypatch)
        genome_dir = storage.get_genome_dir(UNKNOWN_ID)
        (genome_dir / sidecar).write_text("chr1\t0\t10\n", encoding="utf-8")

        assert storage.get_path(UNKNOWN_ID) is None

    def test_bare_fasta_payload_without_manifest_still_resolves(self, tmp_path, monkeypatch):
        storage = _storage(tmp_path, monkeypatch)
        genome_dir = storage.get_genome_dir(UNKNOWN_ID)
        payload = genome_dir / "reference.fa"
        payload.write_text(">chr1\nACGT\n", encoding="ascii")
        # Sidecars written before/after must not win over the payload.
        (genome_dir / "genes.gff3").write_text(GFF3, encoding="utf-8")
        (genome_dir / "fasta_index.json").write_text("{}", encoding="utf-8")

        assert storage.get_path(UNKNOWN_ID) == payload

    @pytest.mark.parametrize(
        "payload_name",
        ["reference.fasta", "reference.fna", "reference.fas", "reference.ffn",
         "reference.frn", "reference.mpfa", "reference.seq", "reference.txt",
         "reference.fa.gz", "reference.fa.bgz", "reference.fa.bgzf", "reference.2bit"],
    )
    def test_known_biological_suffixes_resolve(
        self, tmp_path, monkeypatch, payload_name,
    ):
        storage = _storage(tmp_path, monkeypatch)
        genome_dir = storage.get_genome_dir(UNKNOWN_ID)
        payload = genome_dir / payload_name
        payload.write_bytes(b">chr1\nACGT\n")

        assert storage.get_path(UNKNOWN_ID) == payload

    def test_genome_meta_named_payload_resolves(self, tmp_path, monkeypatch):
        storage = _storage(tmp_path, monkeypatch)
        genome_dir = storage.get_genome_dir(UNKNOWN_ID)
        payload = genome_dir / "named-payload.fa"
        payload.write_text(">chr1\nACGT\n", encoding="ascii")
        (genome_dir / "genes.gff3").write_text(GFF3, encoding="utf-8")
        (genome_dir / "genome_meta.json").write_text(
            json.dumps({"genome_id": UNKNOWN_ID, "stored_path": str(payload)}),
            encoding="utf-8",
        )

        assert storage.get_path(UNKNOWN_ID) == payload

    @pytest.mark.parametrize("named", ["genes.gff3", "genes.gff3.gz", "regions.bed.gz"])
    def test_genome_meta_naming_a_sidecar_is_rejected(self, tmp_path, monkeypatch, named):
        storage = _storage(tmp_path, monkeypatch)
        genome_dir = storage.get_genome_dir(UNKNOWN_ID)
        sidecar = genome_dir / named
        sidecar.write_text("chr1\t0\t10\n", encoding="utf-8")
        (genome_dir / "genome_meta.json").write_text(
            json.dumps({"genome_id": UNKNOWN_ID, "stored_path": str(sidecar)}),
            encoding="utf-8",
        )

        assert storage.get_path(UNKNOWN_ID) is None

    def test_manifest_still_wins_over_a_later_payload_suffix_file(self, tmp_path, monkeypatch):
        storage = _storage(tmp_path, monkeypatch)
        genome_dir = storage.get_genome_dir(UNKNOWN_ID)
        payload = genome_dir / "canonical.fa"
        payload.write_text(">chr1\nACGT\n", encoding="ascii")
        (genome_dir / "decoy.fasta").write_text(">chr2\nTTTT\n", encoding="ascii")
        (genome_dir / "meta.json").write_text(
            json.dumps({"stored_path": str(payload)}), encoding="utf-8"
        )

        assert storage.get_path(UNKNOWN_ID) == payload


# ---------------------------------------------------------------------------
# Service: metadata for a genome deleted mid-read must not be cached forever
# ---------------------------------------------------------------------------


class TestDeletedGenomeMetadataIsNotReCached:
    @pytest.mark.parametrize("warm_cache", [True, False], ids=["warm", "cold"])
    def test_metadata_gone_between_version_read_and_cache_write_is_not_served(
        self, tmp_path, monkeypatch, warm_cache,
    ):
        """Simulate the delete window with ``_metadata_file_version -> None``.

        A cold call exercises the refreshed-snapshot cache write; a warm call
        exercises the "meta_path.exists()" cache write overwriting a good
        version with ``None``.  Either way, once the directory is really gone,
        the next read must be a 404 rather than a permanently cached genome.
        """
        _use_tmp_data_dir(tmp_path, monkeypatch)
        from primer3.web.services import genome_service as genome_service_module
        from primer3.web.services.genome_service import get_genome_service

        service = get_genome_service()
        genome_id = service.save_sequence_as_genome("tiny-reference", TINY_SEQUENCE)["file_hash"]
        if warm_cache:
            assert service.get_genome_info(genome_id)["name"] == "tiny-reference"
        else:
            service._genome_meta.clear()
            service._genome_meta_versions.clear()

        with monkeypatch.context() as patch:
            # The metadata is still readable, but its version already reads as
            # absent: exactly the delete-between-read-and-cache ordering.
            patch.setattr(genome_service_module, "_metadata_file_version", lambda _path: None)
            during_delete = service.get_genome_info(genome_id)
        assert during_delete["genome_id"] == genome_id

        # The delete wins: remove the directory the way delete_genome() does.
        assert service._uploads.delete_genome(genome_id) is True

        with pytest.raises(NotFoundError):
            service.get_genome_info(genome_id)
        assert service.list_genomes() == []
