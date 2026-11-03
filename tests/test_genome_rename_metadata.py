"""A rename must survive an index pass that read the metadata before it started.

The upload flow indexes a genome in the background while the user can already
rename it. The index pass reads `genome_meta.json` before it builds the index
and publishes that snapshot when it finishes, so without care it writes the old
display name back and silently undoes the rename.
"""
from __future__ import annotations

import io
import json

from primer3.web.genome.fasta_stream import index_fasta, save_index
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.services.genome_service import GenomeService
from primer3.web.storage.uploads import UploadStorage

FASTA = b">chr1\n" + b"ACGT" * 300 + b"\n"


def _service_with_indexed_genome(tmp_path, monkeypatch) -> tuple[GenomeService, str]:
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    storage = UploadStorage(tmp_path / "data" / "uploads")
    stored = storage.save_stream("ref.fa", io.BytesIO(FASTA), "text/plain", "fasta")
    genome_id = stored["file_hash"]
    genome_dir = storage.genome_dir(genome_id)
    fasta_path = storage.get_path(genome_id)
    index = index_fasta(fasta_path)
    stat = fasta_path.stat()
    index.metadata = {"source": {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}}
    save_index(index, genome_dir / "fasta_index.json")
    (genome_dir / "genome_meta.json").write_text(
        json.dumps({"genome_id": genome_id, "name": "ref.fa", "indexed": True}), encoding="utf-8"
    )
    return GenomeService(upload_repo=UploadRepository(storage)), genome_id


def test_index_pass_keeps_a_rename_that_landed_while_it_was_running(tmp_path, monkeypatch):
    """The index pass reads the name, then loses the publish race to a rename.

    The pass captured ``genome_meta.json`` before the rename and only reaches
    the publish afterwards, so publishing its snapshot would put the old name
    back. The publish must take the name that is on disk at that moment.
    """
    service, genome_id = _service_with_indexed_genome(tmp_path, monkeypatch)
    monkeypatch.setattr(service, "_prepare_specificity_indexes", lambda *_a, **_k: {})

    original_publish = service._publish_genome_metadata
    renamed = {"done": False}

    def publish_after_rename(genome_id_arg, info, **kwargs):
        if not renamed["done"]:
            renamed["done"] = True
            # The user renames the genome between the index pass reading the
            # metadata and the index pass publishing its snapshot.
            service.rename_genome(genome_id, "Renamed")
        try:
            return original_publish(genome_id_arg, info, **kwargs)
        except TypeError:
            # Pre-fix signature: publish without the name-preserving argument
            # so the assertion below fails on the stale name, not on a keyword.
            return original_publish(genome_id_arg, info)

    monkeypatch.setattr(service, "_publish_genome_metadata", publish_after_rename)

    service.index_genome(genome_id)

    assert service.get_genome_info(genome_id)["name"] == "Renamed"
    assert service.list_genomes()[0]["name"] == "Renamed"


def test_late_index_snapshot_cannot_overwrite_the_current_display_name(tmp_path, monkeypatch):
    service, genome_id = _service_with_indexed_genome(tmp_path, monkeypatch)
    service.rename_genome(genome_id, "Renamed")

    # The index pass published the snapshot it read before the rename.
    service._publish_genome_metadata(
        genome_id,
        {"genome_id": genome_id, "name": "ref.fa", "indexed": True},
        preserve_name=True,
    )

    assert service.list_genomes()[0]["name"] == "Renamed"


def test_an_explicit_rename_still_wins_over_the_preserved_name(tmp_path, monkeypatch):
    service, genome_id = _service_with_indexed_genome(tmp_path, monkeypatch)

    service._publish_genome_metadata(
        genome_id,
        {"genome_id": genome_id, "name": "Explicit", "indexed": True},
    )

    assert service.list_genomes()[0]["name"] == "Explicit"
