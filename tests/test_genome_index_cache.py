"""Validated FASTA indexes are cached per process instead of re-hashing the payload per read.

A newly indexed genome records a SHA-256 source fingerprint; before the cache,
every coordinate read re-hashed the whole payload (the 4.4 GiB tobacco reference
cost ~3.7 s per call).  The cache key includes the index/payload stat identity so
re-indexing or replacement invalidates immediately.
"""
from __future__ import annotations

import io
import json
import time
from pathlib import Path

import pytest

from primer3.web.errors import ValidationError
from primer3.web.genome.fasta_stream import index_fasta, save_index
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services import genome_service as module
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage

FASTA = b">chr1\n" + b"ACGT" * 300 + b"\n"


def _service_with_indexed_genome(tmp_path, monkeypatch) -> tuple[GenomeService, str, Path]:
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    storage = UploadStorage(tmp_path / "data" / "uploads")
    stored = storage.save_stream("ref.fa", io.BytesIO(FASTA), "text/plain", "fasta")
    genome_id = stored["file_hash"]
    genome_dir = storage.genome_dir(genome_id)
    fasta_path = Path(stored["stored_path"])
    index = index_fasta(fasta_path)
    stat = fasta_path.stat()
    index.metadata = {"source": {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}}
    save_index(index, genome_dir / "fasta_index.json")
    (genome_dir / "genome_meta.json").write_text(
        json.dumps({"genome_id": genome_id, "name": "ref.fa", "indexed": True}), encoding="utf-8"
    )
    service = GenomeService(upload_repo=UploadRepository(storage))
    return service, genome_id, fasta_path


def test_second_read_reuses_the_validated_index(tmp_path, monkeypatch):
    service, genome_id, _fasta = _service_with_indexed_genome(tmp_path, monkeypatch)
    calls = {"count": 0}
    real_match = module.index_source_matches

    def counting_match(index, fasta_path):
        calls["count"] += 1
        return real_match(index, fasta_path)

    monkeypatch.setattr(module, "index_source_matches", counting_match)

    assert service.read_sequence_region(genome_id, "chr1", 0, 10) == "ACGTACGTAC"
    assert service.read_sequence_region(genome_id, "chr1", 100, 110) == "ACGTACGTAC"
    assert calls["count"] == 1, "the validated index must be reused across reads"


def test_index_file_change_invalidates_the_cache(tmp_path, monkeypatch):
    service, genome_id, fasta_path = _service_with_indexed_genome(tmp_path, monkeypatch)
    calls = {"count": 0}
    real_match = module.index_source_matches

    def counting_match(index, path):
        calls["count"] += 1
        return real_match(index, path)

    monkeypatch.setattr(module, "index_source_matches", counting_match)
    service.read_sequence_region(genome_id, "chr1", 0, 10)
    assert calls["count"] == 1
    # Re-indexing rewrites the index file (new stat identity) -> revalidate.
    index = index_fasta(fasta_path)
    stat = fasta_path.stat()
    index.metadata = {"source": {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}}
    save_index(index, fasta_path.parent / "fasta_index.json")
    assert service.read_sequence_region(genome_id, "chr1", 0, 10) == "ACGTACGTAC"
    assert calls["count"] == 2


def test_payload_change_is_still_rejected(tmp_path, monkeypatch):
    service, genome_id, fasta_path = _service_with_indexed_genome(tmp_path, monkeypatch)
    service.read_sequence_region(genome_id, "chr1", 0, 10)  # warm the cache
    with fasta_path.open("ab") as handle:
        handle.write(b"ACGT\n")
    with pytest.raises(ValidationError, match="FASTA changed after indexing"):
        service.read_sequence_region(genome_id, "chr1", 0, 10)


def test_zero_ttl_env_disables_the_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_INDEX_CACHE_TTL_SECONDS", "0")
    service, genome_id, _fasta = _service_with_indexed_genome(tmp_path, monkeypatch)
    calls = {"count": 0}
    real_match = module.index_source_matches

    def counting_match(index, path):
        calls["count"] += 1
        return real_match(index, path)

    monkeypatch.setattr(module, "index_source_matches", counting_match)
    service.read_sequence_region(genome_id, "chr1", 0, 10)
    service.read_sequence_region(genome_id, "chr1", 0, 10)
    assert calls["count"] == 2, "0 TTL must verify on every read"


def test_cache_ttl_forces_revalidation(tmp_path, monkeypatch):
    service, genome_id, _fasta = _service_with_indexed_genome(tmp_path, monkeypatch)
    calls = {"count": 0}
    real_match = module.index_source_matches

    def counting_match(index, path):
        calls["count"] += 1
        return real_match(index, path)

    monkeypatch.setattr(module, "index_source_matches", counting_match)
    clock = {"now": time.monotonic()}
    monkeypatch.setattr(module.time, "monotonic", lambda: clock["now"])
    service.read_sequence_region(genome_id, "chr1", 0, 10)
    assert calls["count"] == 1
    clock["now"] += service._index_cache_ttl_seconds + 1
    service.read_sequence_region(genome_id, "chr1", 0, 10)
    assert calls["count"] == 2


def test_newly_indexed_genome_skips_the_first_read_rehash(tmp_path, monkeypatch):
    """index_genome already verified the payload; its first read must not re-hash it."""
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    storage = UploadStorage(tmp_path / "data" / "uploads")
    stored = storage.save_stream("ref.fa", io.BytesIO(FASTA), "text/plain", "fasta")
    service = GenomeService(upload_repo=UploadRepository(storage))
    service.index_genome(stored["file_hash"])

    calls = {"count": 0}
    real_match = module.index_source_matches

    def counting_match(index, path):
        calls["count"] += 1
        return real_match(index, path)

    monkeypatch.setattr(module, "index_source_matches", counting_match)
    assert service.read_sequence_region(stored["file_hash"], "chr1", 0, 10) == "ACGTACGTAC"
    assert calls["count"] == 0, "the index this process just built is already validated"


def test_concurrent_reads_share_one_validation(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    service, genome_id, _fasta = _service_with_indexed_genome(tmp_path, monkeypatch)
    calls = {"count": 0}
    real_match = module.index_source_matches
    lock_holder = __import__("threading").Lock()

    def counting_match(index, path):
        with lock_holder:
            calls["count"] += 1
        return real_match(index, path)

    monkeypatch.setattr(module, "index_source_matches", counting_match)

    def read(_index):
        return service.read_sequence_region(genome_id, "chr1", 0, 10)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(read, range(8)))
    assert all(result == "ACGTACGTAC" for result in results)
    assert calls["count"] == 1


def test_index_cache_evicts_least_recently_used_entries(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "_INDEX_CACHE_MAX_ENTRIES", 2)
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    storage = UploadStorage(tmp_path / "data" / "uploads")

    genome_ids = []
    for name, sequence in (("a.fa", b">chr1\n" + b"ACGT" * 100 + b"\n"),
                           ("b.fa", b">chr1\n" + b"TGCA" * 100 + b"\n"),
                           ("c.fa", b">chr1\n" + b"GATC" * 100 + b"\n")):
        stored = storage.save_stream(name, io.BytesIO(sequence), "text/plain", "fasta")
        genome_id = stored["file_hash"]
        index = index_fasta(Path(stored["stored_path"]))
        stat = Path(stored["stored_path"]).stat()
        index.metadata = {"source": {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}}
        save_index(index, storage.genome_dir(genome_id) / "fasta_index.json")
        genome_ids.append(genome_id)

    service = GenomeService(upload_repo=UploadRepository(storage))
    calls = {"count": 0}
    real_match = module.index_source_matches

    def counting_match(index, path):
        calls["count"] += 1
        return real_match(index, path)

    monkeypatch.setattr(module, "index_source_matches", counting_match)
    for genome_id in genome_ids:
        service.read_sequence_region(genome_id, "chr1", 0, 10)
    assert calls["count"] == 3
    # The first entry was evicted by the two later ones, so it revalidates once.
    service.read_sequence_region(genome_ids[0], "chr1", 0, 10)
    assert calls["count"] == 4
