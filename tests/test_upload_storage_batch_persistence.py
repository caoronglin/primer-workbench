"""Focused regression tests for biological uploads and persisted batch results."""
from __future__ import annotations

import gzip
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest

from primer3.web.errors import ValidationError
from primer3.web.repositories.job_repository import JobRepository
from primer3.web.services.batch_service import BatchService
from primer3.web.storage.uploads import UploadStorage
from primer3.web.workers.executor import JobExecutor


def _storage(tmp_path, monkeypatch) -> UploadStorage:
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    return UploadStorage(tmp_path / "uploads")


def test_chunk_completion_rejects_malformed_fasta_without_committing(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    payload = b"not-a-fasta-header\nACGTNN\n"
    upload = storage.init_upload(
        "bad-genome.bin",
        len(payload),
        "application/octet-stream",
        format_hint="fasta",
    )
    storage.write_chunk(upload["upload_id"], 0, payload)

    with pytest.raises(ValidationError, match="FASTA"):
        storage.complete_upload(upload["upload_id"])

    assert not (storage.tmp_dir / upload["upload_id"]).exists()
    assert not list(storage.uploads_dir.rglob("bad-genome.bin"))


def test_direct_gzip_fasta_is_decompressed_before_index_storage(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    plain = b">chr1 demo\nACGTACGTACGT\n"
    result = storage.save_stream(
        "genome.fasta.gz", BytesIO(gzip.compress(plain)), "application/gzip", "fasta"
    )

    assert result["detected_format"] == "fasta"
    assert result["compressed"] is True
    assert result["filename"] == "genome.fasta"
    assert result["file_size"] == len(plain)
    assert Path(result["stored_path"]).read_bytes() == plain


def test_chunked_gzip_fasta_is_decompressed_before_index_storage(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    plain = b">chr1 demo\nACGTACGTACGT\n"
    packed = gzip.compress(plain)
    upload = storage.init_upload("genome.fa.gz", len(packed), "application/gzip", "fasta")
    storage.write_chunk(upload["upload_id"], 0, packed)

    result = storage.complete_upload(upload["upload_id"])

    assert result["detected_format"] == "fasta"
    assert result["compressed"] is True
    assert result["filename"] == "genome.fa"
    assert Path(result["stored_path"]).read_bytes() == plain


@pytest.mark.parametrize(
    ("filename", "payload", "expected_format"),
    [
        ("bad.bed", b"chr1\t100\t50\n", "BED"),
        ("bad-thick.bed", b"chr1\t0\t10\tname\t0\t+\tbad\t10\n", "BED"),
        ("bad-rgb.bed", b"chr1\t0\t10\tname\t0\t+\t0\t10\t256,0,0\n", "BED"),
        ("bad.gff3", b"chr1\tsource\tgene\tone\t10\t.\t+\t.\tID=g1\n", "GFF"),
        ("bad.gtf", b"chr1\tsource\tgene\t1\t10\t.\t+\t.\tgene_id=g1\n", "GTF"),
    ],
)
def test_direct_upload_rejects_malformed_annotation(
    tmp_path,
    monkeypatch,
    filename,
    payload,
    expected_format,
):
    storage = _storage(tmp_path, monkeypatch)

    with pytest.raises(ValidationError, match=expected_format):
        storage.save_stream(filename, BytesIO(payload), "text/plain")

    assert not list(storage.tmp_dir.glob("direct-*"))
    assert not list(storage.uploads_dir.rglob(filename))


@pytest.mark.parametrize(
    ("filename", "payload", "expected_format"),
    [
        ("genes.bed", b"chr1\t0\t10\tgene-1\t500\t+\n", "bed"),
        ("genes.gff", b"##gff-version 2\nchr1\tsrc\tgene\t1\t10\t.\t+\t.\tID g1;\n", "gff"),
        ("genes.gff3", b"##gff-version 3\nchr1\tsrc\tgene\t1\t10\t.\t+\t.\tID=g1\n", "gff"),
        ("genes.gtf", b"chr1\tsrc\tgene\t1\t10\t.\t+\t.\tgene_id \"g1\";\n", "gtf"),
    ],
)
def test_direct_upload_accepts_valid_biological_annotations(
    tmp_path,
    monkeypatch,
    filename,
    payload,
    expected_format,
):
    storage = _storage(tmp_path, monkeypatch)

    result = storage.save_stream(filename, BytesIO(payload), "text/plain")

    assert result["detected_format"] == expected_format
    assert storage.get_path(result["file_hash"]).read_bytes() == payload


def test_explicit_annotation_validation_uses_content_and_restores_stream(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    stream = BytesIO(b"chr1\tsource\tgene\t1\t10\t.\t+\t.\tgene_id\n")
    stream.seek(4)

    with pytest.raises(ValidationError, match="GFF"):
        storage.validate_stream(
            stream,
            "annotation.txt",
            "text/plain",
            format_hint="gff",
        )

    assert stream.tell() == 4


def test_rejects_malformed_embedded_fasta_and_empty_header(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    embedded = (
        b"##gff-version 3\n"
        b"chr1\tsrc\tgene\t1\t10\t.\t+\t.\tID=g1\n"
        b"##FASTA\n>contig\nACGT1\n"
    )
    with pytest.raises(ValidationError, match="embedded FASTA"):
        storage.save_stream("bad.gff3", BytesIO(embedded), "text/plain")

    with pytest.raises(ValidationError, match="empty header"):
        storage.save_stream("bad.fa", BytesIO(b">   \nACGT\n"), "text/plain")


def test_mime_claim_is_validated_without_breaking_generic_uploads(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)

    with pytest.raises(ValidationError, match="FASTA"):
        storage.save_stream(
            "upload.bin",
            BytesIO(b"not biological content"),
            "text/fasta",
        )

    generic = storage.save_stream(
        "upload.bin",
        BytesIO(b"not biological content"),
        "application/octet-stream",
    )
    assert generic["detected_format"] is None


def test_direct_upload_streams_and_validates_fasta_content(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    payload = b">contig-1\nACGTNNRY\n>contig-2\nggccaatt\n"

    result = storage.save_stream(
        "genome.fa",
        BytesIO(payload),
        "application/octet-stream",
    )

    assert result["detected_format"] == "fasta"
    assert result["file_size"] == len(payload)
    assert storage.get_path(result["file_hash"]).read_bytes() == payload


def test_batch_result_and_export_survive_executor_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))

    class FakePresetRepository:
        def get_preset_global_args(self, preset_id):
            return {}

    class FakeRunner:
        def design_primers(self, sequence_args, global_args):
            return {"PRIMER_PAIR_NUM_RETURNED": 1}

    pair = {
        "pair_id": 0,
        "left_seq": "ACGTACGT",
        "right_seq": "TGCATGCA",
        "left_tm": 60.0,
        "right_tm": 60.5,
        "left_gc": 50.0,
        "right_gc": 50.0,
        "product_size": 120,
        "pair_penalty": 0.2,
        "quality": "good",
    }
    monkeypatch.setattr(
        "primer3.web.services.batch_service.get_runner",
        lambda: FakeRunner(),
    )
    monkeypatch.setattr(
        "primer3.web.services.batch_service._primer_results_to_pairs",
        lambda runner, result: [pair.copy()],
    )

    first_executor = JobExecutor(max_workers=1)
    try:
        service = BatchService(
            preset_repo=FakePresetRepository(),
            job_repo=JobRepository(first_executor),
        )
        job = first_executor.submit(
            "batch_design",
            service.process_batch,
            table_data=pd.DataFrame(
                [{"name": "row-1", "sequence": "ACGT" * 30}]
            ),
            params={"sequence_column": "sequence", "name_column": "name"},
        )
        job._future.result(timeout=5)
        assert job.status == "completed"
        batch_result = job.result
        assert batch_result["successful_rows"] == 1

        wrapped_job = first_executor.submit(
            "batch_design",
            lambda job: {"data": batch_result},
        )
        wrapped_job._future.result(timeout=5)
        assert wrapped_job.status == "completed"
    finally:
        first_executor.shutdown()

    restarted_executor = JobExecutor(max_workers=1)
    try:
        service = BatchService(
            preset_repo=FakePresetRepository(),
            job_repo=JobRepository(restarted_executor),
        )
        assert service.get_result(job.job_id) == batch_result
        assert service.get_result(wrapped_job.job_id) == batch_result

        content, media_type, filename = service.export_results(job.job_id, "csv")
        assert media_type == "text/csv"
        assert filename.endswith(".csv")
        assert b"ACGTACGT" in content
    finally:
        restarted_executor.shutdown()
