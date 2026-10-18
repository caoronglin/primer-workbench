"""Focused regression tests for biological uploads and persisted batch results."""
from __future__ import annotations

import gzip
import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from primer3.web.errors import AppError, ValidationError
from primer3.web.repositories.job_repository import JobRepository
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.batch_service import BatchService
from primer3.web.storage.uploads import UploadStorage
from primer3.web.workers.executor import JobExecutor


def _storage(tmp_path, monkeypatch) -> UploadStorage:
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    return UploadStorage(tmp_path / "uploads")


def test_upload_repository_resolves_unique_legacy_b73_v5_name(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    genome_id = "a" * 64
    genome_dir = storage.get_genome_dir(genome_id)
    payload = genome_dir / "Zm-B73-REFERENCE-NAM-5.0.fa"
    payload.write_text(">chr1\nACGT\n", encoding="ascii")
    (genome_dir / "meta.json").write_text(json.dumps({"stored_path": str(payload)}), encoding="utf-8")
    (genome_dir / "genome_meta.json").write_text(json.dumps({
        "genome_id": genome_id,
        "name": "mazie_b73_v5_gnome",
        "indexed": True,
    }), encoding="utf-8")

    repository = UploadRepository(storage)

    assert repository.resolve_genome_id("玉米B73_V5_genome") == genome_id
    assert repository.resolve_genome_id("mazie_b73_v5_gnome") == genome_id
    assert repository.get_path("玉米B73_V5_genome") == payload
    assert repository.get_genome_dir("玉米B73_V5_genome") == genome_dir
    # Arbitrary strings containing B73/V5 must not guess a biological reference.
    assert repository.resolve_genome_id("some-B73-v5-reference") == "some-B73-v5-reference"
    assert repository.resolve_genome_id("B73 V5 typo") == "B73 V5 typo"
    assert repository.delete_genome("玉米B73_V5_genome") is True
    assert not genome_dir.exists()


def test_specificity_api_canonicalizes_legacy_genome_name(monkeypatch):
    from primer3.web.api.v1 import specificity

    canonical_id = "b" * 64

    class Repository:
        def resolve_genome_id(self, value):
            assert value == "玉米B73_V5_genome"
            return canonical_id

    monkeypatch.setattr(specificity, "get_upload_repository", lambda: Repository())

    assert specificity._resolve_genome_id("玉米B73_V5_genome") == canonical_id




def test_genome_specificity_form_rejects_invalid_or_unbounded_pairs(monkeypatch):
    from primer3.web.api.v1 import specificity

    monkeypatch.setattr(specificity, "_resolve_genome_id", lambda value: value)
    invalid_payloads = [
        ("{", 0),
        (json.dumps({"pair_id": "not-a-list"}), 0),
        (json.dumps("not-a-list"), 0),
        (json.dumps([{"pair_id": index} for index in range(201)]), 0),
        (json.dumps([{"pair_id": "pair-1"}]), 6),
    ]
    for pairs_json, max_mismatches in invalid_payloads:
        with pytest.raises(ValidationError):
            specificity.genome_specificity("a" * 64, pairs_json, max_mismatches)


def test_genome_specificity_form_queues_validated_canonical_payload(monkeypatch):
    from primer3.web.api.v1 import specificity

    canonical_id = "c" * 64
    submitted = {}

    class Executor:
        def submit(self, *args, **kwargs):
            submitted["args"] = args
            submitted["kwargs"] = kwargs
            return SimpleNamespace(job_id="job-1", status="queued")

    service = SimpleNamespace(genome_check=lambda **_kwargs: None)
    monkeypatch.setattr(specificity, "_resolve_genome_id", lambda value: canonical_id if value == "legacy-name" else value)
    monkeypatch.setattr(specificity, "get_specificity_service", lambda: service)
    monkeypatch.setattr(specificity, "get_executor", lambda: Executor())

    response = specificity.genome_specificity("legacy-name", json.dumps([{"pair_id": "pair-1"}]), 3)

    assert response == {"job_id": "job-1", "status": "queued"}
    assert submitted["kwargs"]["genome_id"] == canonical_id
    assert submitted["kwargs"]["params"] == {"max_mismatches": 3}
    assert submitted["kwargs"]["metadata"]["pair_count"] == 1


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


def test_chunk_upload_tracks_received_bytes_when_replacing_a_chunk(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    upload = storage.init_upload("reference.fa", 8, format_hint="fasta")
    upload_id = upload["upload_id"]

    assert upload["received_bytes"] == 0
    assert storage.write_chunk(upload_id, 0, b">chr1\n")["received_bytes"] == 6
    assert storage.write_chunk(upload_id, 0, b">c1\n")["received_bytes"] == 4
    assert storage.write_chunk(upload_id, 1, b"ACGT")["received_bytes"] == 8

    result = storage.complete_upload(upload_id)
    assert Path(result["stored_path"]).read_bytes() == b">c1\nACGT"
    assert storage.cancel_upload(upload_id) is False
    assert Path(result["stored_path"]).exists()


def test_staged_chunk_replacement_updates_legacy_upload_accounting(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    upload = storage.init_upload("reference.fa", 8, format_hint="fasta")
    upload_id = upload["upload_id"]
    storage.write_chunk(upload_id, 0, b">chr1\n")

    # Sessions initialized before received_bytes was introduced remain resumable.
    meta = storage._read_meta(upload_id)
    meta.pop("received_bytes")
    storage._write_meta(upload_id, meta)

    staged = tmp_path / "replacement.chunk"
    staged.write_bytes(b">c1\n")
    response = storage.write_chunk_file(upload_id, 0, staged)
    assert response["received_bytes"] == 4
    assert not staged.exists()
    assert storage.write_chunk(upload_id, 1, b"ACGT")["received_bytes"] == 8
    assert Path(storage.complete_upload(upload_id)["stored_path"]).read_bytes() == b">c1\nACGT"


def test_cancel_upload_removes_only_temporary_chunks(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    upload = storage.init_upload("reference.fa", 8, format_hint="fasta")
    upload_id = upload["upload_id"]
    storage.write_chunk(upload_id, 0, b">chr1\nA")

    assert storage.cancel_upload(upload_id) is True
    assert not (storage.tmp_dir / upload_id).exists()
    assert storage.cancel_upload(upload_id) is False


@pytest.mark.parametrize(
    ("declared_size", "expected_sha256", "error_code"),
    [
        (8, None, "upload_size_mismatch"),
        (7, "0" * 64, "upload_hash_mismatch"),
    ],
)
def test_terminal_chunk_completion_integrity_failures_remove_staging(
    tmp_path, monkeypatch, declared_size, expected_sha256, error_code,
):
    storage = _storage(tmp_path, monkeypatch)
    payload = b">chr1\nA"
    upload = storage.init_upload("reference.fa", declared_size, format_hint="fasta")
    storage.write_chunk(upload["upload_id"], 0, payload)

    with pytest.raises(AppError) as error:
        storage.complete_upload(upload["upload_id"], expected_sha256=expected_sha256)

    assert error.value.error_code == error_code
    assert not (storage.tmp_dir / upload["upload_id"]).exists()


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


@pytest.mark.parametrize("via", ["save_stream", "chunked"])
def test_reidentical_upload_replaces_payload_without_unlinking_it(
    tmp_path, monkeypatch, via,
):
    """Re-publishing identical content must not delete the live payload first.

    Both write paths used to ``unlink()`` the existing content-addressed payload
    before moving the new copy over it, so a concurrent reader that opened that
    path in the gap got ``FileNotFoundError``. Instrument ``Path.unlink`` for the
    second save: the destination payload may be replaced atomically, but it must
    never be removed. It must also stay readable and keep its content hash.
    """
    storage = _storage(tmp_path, monkeypatch)
    payload = b">chr1\nACGTACGT\n"

    def publish():
        if via == "save_stream":
            return storage.save_stream("reference.fa", BytesIO(payload), "text/plain", "fasta")
        upload = storage.init_upload("reference.fa", len(payload), "text/plain", "fasta")
        storage.write_chunk(upload["upload_id"], 0, payload)
        return storage.complete_upload(upload["upload_id"])

    first = publish()
    stored = Path(first["stored_path"])
    assert stored.read_bytes() == payload

    unlinked: list[Path] = []
    original_unlink = Path.unlink

    def recording_unlink(self, *args, **kwargs):
        unlinked.append(self)
        return original_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", recording_unlink)
    second = publish()

    assert second["file_hash"] == first["file_hash"]
    assert Path(second["stored_path"]) == stored
    assert stored not in unlinked, "the live payload was deleted before its atomic replacement"
    assert stored.read_bytes() == payload
    assert storage.get_path(second["file_hash"]) == stored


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

    # Direct streams share the genome directory with later annotation sidecars.
    # Reorder entries to prove resolution comes from the persisted canonical
    # payload manifest rather than incidental directory iteration order.
    payload_path = Path(result["stored_path"])
    payload_path.unlink()
    (payload_path.parent / "repeat-annotation.bed").write_text(
        "chr1\t0\t10\trepeat\n", encoding="ascii"
    )
    payload_path.write_bytes(payload)

    manifest = json.loads((payload_path.parent / "meta.json").read_text(encoding="utf-8"))
    assert manifest["stored_path"] == str(payload_path)
    assert storage.get_path(result["file_hash"]) == payload_path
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
        lambda runner, result, **kwargs: [pair.copy()],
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


@pytest.mark.parametrize("compressed", [False, True])
def test_completion_preserves_raw_and_canonical_digests(tmp_path, monkeypatch, compressed):
    """Compressed transport and canonical storage must retain distinct identities."""
    import hashlib

    storage = _storage(tmp_path, monkeypatch)
    payload = b">chr1\n" + b"ACGT" * 100 + b"\n"
    raw = gzip.compress(payload) if compressed else payload
    upload = storage.init_upload("reference.fa.gz" if compressed else "reference.fa", len(raw))
    upload_id = upload["upload_id"]
    storage.write_chunk(upload_id, 0, raw[:10])
    storage.write_chunk(upload_id, 1, raw[10:])
    result = storage.complete_upload(upload_id, hashlib.sha256(raw).hexdigest().upper())
    assert result["file_hash"] == hashlib.sha256(payload).hexdigest()
    assert Path(result["stored_path"]).read_bytes() == payload
    assert not (storage.tmp_dir / upload_id).exists()


def test_concurrent_chunked_uploads_complete_without_cross_talk(tmp_path, monkeypatch):
    """Eight simultaneous chunked uploads keep their own staging/locks/result."""
    import gzip
    from concurrent.futures import ThreadPoolExecutor

    from primer3.web.storage.uploads import UploadStorage

    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    storage = UploadStorage()

    payloads = []
    for index in range(8):
        plain = (b">chr%d concurrent\n" % index) + (b"ACGT" * (2000 + index * 137)) + b"\n"
        payloads.append(gzip.compress(plain, compresslevel=1))

    def upload_one(packed: bytes, filename: str):
        upload = storage.init_upload(filename, len(packed), "application/gzip", "fasta")
        boundary = len(packed) // 3
        storage.write_chunk(upload["upload_id"], 0, packed[:boundary])
        storage.write_chunk(upload["upload_id"], 1, packed[boundary:2 * boundary])
        storage.write_chunk(upload["upload_id"], 2, packed[2 * boundary:])
        return storage.complete_upload(upload["upload_id"])

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(upload_one, payloads, [f"concurrent-{i}.fasta.gz" for i in range(8)]))

    assert len({result["file_hash"] for result in results}) == 8
    assert len({result["stored_path"] for result in results}) == 8
    for index, result in enumerate(results):
        stored = Path(result["stored_path"]).read_bytes()
        assert stored.startswith(b">chr%d concurrent" % index)
        assert result["compressed"] is True
    assert list(storage.tmp_dir.rglob("*")) == []
    assert len(list(storage.uploads_dir.rglob("genome_meta.json"))) == 0  # chunked finalize never writes here
