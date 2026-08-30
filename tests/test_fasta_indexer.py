import shutil
from pathlib import Path

import pytest

from primer3.web.errors import ValidationError
from primer3.web.genome import (
    fasta_indexer,
    index_fasta_with_backend,
    index_source_matches,
    load_index,
    read_sequence,
    save_index,
    stream_sequences,
)


def _write_fasta(path: Path) -> None:
    path.write_text(">chr1 description here\nACGTACGT\nACGT\n>chr2\nTTTTAAAA\n", encoding="ascii")


def test_python_index_persists_metadata_and_region_boundaries(tmp_path):
    fasta = tmp_path / "reference.fa"
    _write_fasta(fasta)
    index, metadata = index_fasta_with_backend(fasta, backend="python")
    assert metadata["backend"] == "python"
    assert metadata["tool"] == "python"
    assert metadata["tool_version"]
    assert index.sequence_count == 2
    assert read_sequence(fasta, index.get_entry("chr1"), -5, 999) == "ACGTACGTACGT"
    assert read_sequence(fasta, index.get_entry("chr1"), 3, 3) == ""

    index_path = tmp_path / "fasta_index.json"
    save_index(index, index_path)
    loaded = load_index(index_path, fasta)
    assert loaded.metadata["source"]["size"] == fasta.stat().st_size
    assert index_source_matches(loaded, fasta)
    fasta.write_text(fasta.read_text(encoding="ascii") + "A", encoding="ascii")
    assert not index_source_matches(loaded, fasta)


def test_duplicate_fasta_identifiers_are_rejected(tmp_path):
    fasta = tmp_path / "duplicate.fa"
    fasta.write_text(">chr1\nAAAA\n>chr1\nTTTT\n", encoding="ascii")
    with pytest.raises(ValidationError, match="Duplicate FASTA"):
        index_fasta_with_backend(fasta, backend="python")


def test_tool_version_parsing(monkeypatch):
    class Completed:
        stdout = "samtools 1.20"
        stderr = ""

    monkeypatch.setattr(fasta_indexer.subprocess, "run", lambda *args, **kwargs: Completed())

    assert fasta_indexer._tool_version(Path("samtools"), "samtools") == "1.20"


def test_stream_sequences_yields_bounded_record_chunks(tmp_path):
    fasta = tmp_path / "reference.fa"
    _write_fasta(fasta)
    records = []
    for seqid, description, chunks in stream_sequences(fasta, chunk_size=3):
        records.append((seqid, description, list(chunks)))
    assert records == [
        ("chr1", "description here", [b"ACG", b"TAC", b"GTA", b"CGT"]),
        ("chr2", "", [b"TTT", b"TAA", b"AA"]),
    ]


def test_bundled_indexer_resolution_uses_bin_tree(tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    executable = bundle / "bin" / "samtools" / "samtools"
    executable.parent.mkdir(parents=True)
    executable.write_text("#!/bin/sh\n", encoding="ascii")
    executable.chmod(0o755)
    monkeypatch.setattr(fasta_indexer.sys, "_MEIPASS", str(bundle), raising=False)

    assert fasta_indexer._binary(None, "samtools", "samtools") == executable


@pytest.mark.skipif(shutil.which("samtools") is None, reason="samtools is optional")
def test_samtools_backend_reads_standard_fai(tmp_path):
    fasta = tmp_path / "reference.fa"
    _write_fasta(fasta)
    index, metadata = index_fasta_with_backend(
        fasta,
        backend="samtools",
        sidecar_path=tmp_path / "stored.fai",
    )
    assert metadata["format"] == "fai"
    assert (tmp_path / "stored.fai").exists()
    assert index.get_entry("chr2").length == 8
    assert read_sequence(fasta, index.get_entry("chr2"), 2, 7) == "TTAAA"
