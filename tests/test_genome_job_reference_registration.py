"""Finalize/install jobs must hold the genome reader reference while publishing.

The executor auto-registers a job from its metadata genome keys, but the chunked
finalize job only learns the content hash after it has finalized, and the bundled
resource install job only names the packaged resource.  Both therefore register
explicitly for their publishing window; these tests pin that a DELETE arriving
during that window is refused instead of deleting bytes under the job.
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path

from primer3.web.genome.references import get_genome_reference_registry
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage


def _service(tmp_path, monkeypatch) -> GenomeService:
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    return GenomeService(upload_repo=UploadRepository(UploadStorage(tmp_path / "data" / "uploads")))


def _spy_index(monkeypatch, seen: list[dict]):
    """Replace indexing with a recorder; returns the observed reference state."""
    def fake_index(self, file_hash, filename="", stored_path="", job=None):
        seen.append({
            "genome_id": file_hash,
            "readers": get_genome_reference_registry().readers(file_hash),
            "job_ids": get_genome_reference_registry().job_ids(file_hash),
        })
        # A delete must be refused while the job holds the reference.
        try:
            with get_genome_reference_registry().begin_delete(file_hash):
                seen[-1]["delete_blocked"] = False
        except Exception:
            seen[-1]["delete_blocked"] = True
        return {"genome_id": file_hash, "indexed": True}

    monkeypatch.setattr(GenomeService, "index_uploaded_genome", fake_index)


def _staged_gzip_upload(storage: UploadStorage) -> str:
    plain = b">chr1 reference\n" + b"ACGT" * 500 + b"\n"
    packed = gzip.compress(plain, compresslevel=1)
    upload = storage.init_upload("reference.fasta.gz", len(packed), "application/gzip", "fasta")
    boundary = len(packed) // 2
    storage.write_chunk(upload["upload_id"], 0, packed[:boundary])
    storage.write_chunk(upload["upload_id"], 1, packed[boundary:])
    return upload["upload_id"]


def test_chunked_finalize_job_holds_the_reference_while_indexing(tmp_path, monkeypatch):
    from primer3.web.api.v1.genome import _complete_upload_job
    from primer3.web.repositories.upload_repository import get_upload_repository

    service = _service(tmp_path, monkeypatch)
    monkeypatch.setattr("primer3.web.api.v1.genome.get_genome_service", lambda: service)
    seen: list[dict] = []
    _spy_index(monkeypatch, seen)
    upload_id = _staged_gzip_upload(get_upload_repository().storage)

    result = _complete_upload_job(upload_id, job=None)

    assert len(seen) == 1
    assert seen[0]["readers"], "indexing must run while the reader reference is held"
    assert seen[0]["delete_blocked"] is True
    assert result["genome_id"] == seen[0]["genome_id"]
    # Released after the job finishes, so a later delete is possible.
    assert get_genome_reference_registry().readers(result["genome_id"]) == {}


def test_install_resource_job_holds_the_reference_while_publishing(tmp_path, monkeypatch):
    from primer3.web.services import genome_service as module

    service = _service(tmp_path, monkeypatch)
    seen: list[dict] = []
    _spy_index(monkeypatch, seen)

    fasta = tmp_path / "bundled.fa"
    fasta.write_text(">chr1 bundled\n" + "ACGT" * 200 + "\n", encoding="utf-8")
    resource = {
        "fasta_path": fasta,
        "fasta": "bundled.fa",
        "version": "test",
        "source": "test",
        "is_demo": True,
        "annotation": None,
        "annotation_path": None,
        "annotation_format": "auto",
    }
    monkeypatch.setattr(module, "get_builtin_resource", lambda _resource_id: resource)

    result = service.install_builtin_resource("demo-resource", job=None)

    assert len(seen) == 1
    assert seen[0]["readers"], "publish window must hold the reader reference"
    assert seen[0]["delete_blocked"] is True
    assert result["genome_id"] == seen[0]["genome_id"]
    assert get_genome_reference_registry().readers(result["genome_id"]) == {}
    stored_meta = json.loads(Path(result["genome"] and (tmp_path / "data" / "uploads" / result["genome_id"][:2] / result["genome_id"] / "genome_meta.json")).read_text(encoding="utf-8"))
    assert stored_meta["resource_id"] == "demo-resource"


def _metadata_only_genome(tmp_path, monkeypatch) -> tuple[GenomeService, str, Path]:
    service = _service(tmp_path, monkeypatch)
    genome_id = "a" * 64
    genome_dir = tmp_path / "data" / "uploads" / genome_id[:2] / genome_id
    genome_dir.mkdir(parents=True, exist_ok=True)
    (genome_dir / "genome_meta.json").write_text(
        json.dumps({"genome_id": genome_id, "name": "ref.fa", "indexed": False}), encoding="utf-8"
    )
    return service, genome_id, genome_dir


def _block_delete_on_genome_dir(service: GenomeService, monkeypatch):
    from primer3.web.errors import ResourceBusyError

    observed = {"blocked": False}
    real = service._uploads.get_genome_dir

    def spy(genome_id):
        if not observed["blocked"]:
            try:
                with get_genome_reference_registry().begin_delete(genome_id):
                    pass
            except ResourceBusyError:
                observed["blocked"] = True
        return real(genome_id)

    monkeypatch.setattr(service._uploads, "get_genome_dir", spy)
    return observed


def test_annotation_write_holds_the_genome_reference(tmp_path, monkeypatch):
    service, genome_id, _genome_dir = _metadata_only_genome(tmp_path, monkeypatch)
    observed = _block_delete_on_genome_dir(service, monkeypatch)

    result = service.add_annotation(
        genome_id,
        b"##gff-version 3\nchr1\tsrc\tgene\t1\t100\t.\t+\t.\tID=g1\n",
        "annotation.gff3",
        fmt="gff3",
    )

    assert result["feature_count"] == 1 and result["type"] == "gff"
    assert observed["blocked"] is True, "a DELETE must be refused while the annotation is written"
    assert get_genome_reference_registry().readers(genome_id) == {}


def test_fai_write_holds_the_genome_reference(tmp_path, monkeypatch):
    service, genome_id, _genome_dir = _metadata_only_genome(tmp_path, monkeypatch)
    observed = _block_delete_on_genome_dir(service, monkeypatch)

    result = service.add_fai_stream(
        genome_id, __import__("io").BytesIO(b"chr1\t100\t6\t60\t61\n"), "reference.fai"
    )

    assert result["genome_id"] == genome_id and result["records"] == 1
    assert observed["blocked"] is True, "a DELETE must be refused while the FAI is written"
    assert get_genome_reference_registry().readers(genome_id) == {}
