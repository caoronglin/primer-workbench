"""P1/E: on-demand plain FASTA for external aligners when the genome is BGZF.

BGZF support stores a ``.bgz`` genome in place, so ``uploads.get_path()`` hands
the *compressed* bytes to whoever asks.  FASTA random access is BGZF-aware, but
the external indexers ``makeblastdb`` (BLAST+) and ``bowtie-build`` (Bowtie 1)
read plain text and fail on a BGZF member (``Input file ... does NOT appear to
be FASTA``).  Before this unit, that surfaced as
``specificity_indexes.blast.status == "error"`` and silently removed BLAST
specificity evidence for BGZF genomes.

The fix is ``primer3.web.genome.bgzf.plain_fasta_for_tools``:

* a non-BGZF path is yielded unchanged -- no stat, no copy, no temp file;
* a BGZF path is stream-decompressed to a temp plain FASTA in
  ``get_settings().tmp_dir`` under the existing decompression-bomb budget, and
  the temp file is removed on every exit path.

These tests exercise the **real** vendored binaries; the engine tests skip only
when the tool is genuinely absent.
"""
from __future__ import annotations

import gzip
import json
import os
import shutil
import struct
import zlib
from pathlib import Path

import pytest

from primer3.web.errors import FileTooLargeError
from primer3.web.genome import index_fasta_with_backend, save_index
from primer3.web.genome.bgzf import is_bgzf, plain_fasta_for_tools
from primer3.web.services.blast_service import _database_format
from primer3.web.services.bowtie_service import BowtieService
from primer3.web.services.genome_service import GenomeService

ROOT = Path(__file__).resolve().parents[1]

# bgzip splits at 0xFF00-byte boundaries so a worst-case (incompressible) block
# still fits below the 65536-byte BGZF block ceiling.  This is the same
# test-local writer used by tests/test_p1_bgzf.py.
BLOCK = 0xFF00
BGZF_EOF = bytes.fromhex("1f8b08040000000000ff0600424302001b0003000000000000000000")


def _bgzf_block(payload: bytes) -> bytes:
    compressor = zlib.compressobj(6, zlib.DEFLATED, -15)
    compressed = compressor.compress(payload) + compressor.flush()
    total = 12 + 6 + len(compressed) + 8
    assert total <= 65536, "a single BGZF block must stay within 65536 bytes"
    header = struct.pack("<BBBBIBBH", 0x1F, 0x8B, 0x08, 0x04, 0, 0, 0xFF, 6)
    extra = b"BC" + struct.pack("<HH", 2, total - 1)
    trailer = struct.pack("<II", zlib.crc32(payload) & 0xFFFFFFFF, len(payload) & 0xFFFFFFFF)
    return header + extra + compressed + trailer


def _bgzf_bytes(data: bytes, *, chunk: int = BLOCK) -> bytes:
    out = bytearray()
    for start in range(0, len(data), chunk):
        out += _bgzf_block(data[start:start + chunk])
    if not data:
        out += _bgzf_block(b"")
    out += BGZF_EOF
    return bytes(out)


def _write_bgzf(path: Path, data: bytes) -> None:
    path.write_bytes(_bgzf_bytes(data, chunk=BLOCK))


def _sequence(length: int, seed: int = 11) -> str:
    state = seed
    out = []
    for _ in range(length):
        state = (state * 1103515245 + 12345) & 0x7FFFFFFF
        out.append("ACGT"[(state >> 16) & 3])
    return "".join(out)


def _fasta_text(*records: tuple[str, str]) -> str:
    lines = []
    for seqid, sequence in records:
        lines.append(f">{seqid} synthetic bgzf aligner reference")
        lines.extend(sequence[start:start + 60] for start in range(0, len(sequence), 60))
    return "\n".join(lines) + "\n"


def _genome_text() -> str:
    return _fasta_text(("chr1", _sequence(4_000, 3)), ("chr2", _sequence(2_000, 5)))


# ---------------------------------------------------------------------------
# engine discovery (no side effects: never triggers an archive extraction)
# ---------------------------------------------------------------------------

def _real_blast_binaries() -> tuple[Path, Path] | None:
    roots: list[Path] = []
    home = os.environ.get("PRIMER_BLAST_HOME")
    if home:
        roots.extend([Path(home), Path(home) / "bin"])
    roots.append(ROOT / "primer-data" / "tools" / "ncbi-blast-2.17.0+" / "bin")
    for root in roots:
        binary, makeblastdb = root / "blastn", root / "makeblastdb"
        if binary.is_file() and makeblastdb.is_file():
            return binary, makeblastdb
    return None


def _real_bowtie_binaries() -> tuple[Path, Path] | None:
    for root in (ROOT / "bin" / "bowtie" / "bin", ROOT / "bin" / "bowtie"):
        binary, builder = root / "bowtie", root / "bowtie-build"
        if binary.is_file() and builder.is_file():
            return binary, builder
    system_binary, system_builder = shutil.which("bowtie"), shutil.which("bowtie-build")
    if system_binary and system_builder:
        return Path(system_binary), Path(system_builder)
    return None


_BLAST_BINARIES = _real_blast_binaries()
_BOWTIE_BINARIES = _real_bowtie_binaries()

requires_blast = pytest.mark.skipif(
    _BLAST_BINARIES is None, reason="vendored NCBI BLAST+ blastn/makeblastdb are not available"
)
requires_bowtie = pytest.mark.skipif(
    _BOWTIE_BINARIES is None, reason="bowtie/bowtie-build are not available"
)


class _Repo:
    """Minimal UploadRepository surface used by the aligner services."""

    def __init__(self, fasta: Path, genome_dir: Path):
        self._fasta = fasta
        self._genome_dir = genome_dir

    def get_path(self, _genome_id: str) -> Path:
        return self._fasta

    def genome_dir(self, _genome_id: str) -> Path:
        return self._genome_dir

    def get_genome_dir(self, _genome_id: str) -> Path:
        self._genome_dir.mkdir(parents=True, exist_ok=True)
        return self._genome_dir

    def resolve_genome_id(self, genome_id: str) -> str:
        return genome_id


def _use_test_data_dir(tmp_path: Path, monkeypatch) -> Path:
    """Point Settings at a throwaway data volume and return its tmp_dir."""
    data_dir = tmp_path / "data"
    monkeypatch.setenv("PRIMER_DATA_DIR", str(data_dir))
    return data_dir / "tmp"


def _write_index(source: Path, genome_dir: Path) -> None:
    index, _metadata = index_fasta_with_backend(source, backend="python")
    save_index(index, genome_dir / "fasta_index.json")


def _tmp_residue(tmp_dir: Path) -> list[str]:
    if not tmp_dir.exists():
        return []
    return sorted(str(path.relative_to(tmp_dir)) for path in tmp_dir.rglob("*"))


def _tree_snapshot(root: Path) -> dict[str, tuple[int, int]]:
    if not root.exists():
        return {}
    return {
        str(path.relative_to(root)): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


# ---------------------------------------------------------------------------
# 1. helper contract: streaming, bounded, self-cleaning
# ---------------------------------------------------------------------------

def test_helper_streams_bgzf_to_a_plain_temp_fasta_and_removes_it(tmp_path, monkeypatch):
    tmp_dir = _use_test_data_dir(tmp_path, monkeypatch)
    text = _genome_text()
    packed = tmp_path / "ref.fa.bgz"
    _write_bgzf(packed, text.encode("ascii"))
    assert is_bgzf(packed)

    with plain_fasta_for_tools(packed) as tool_fasta:
        assert tool_fasta != packed
        assert tool_fasta.parent == tmp_dir
        assert tool_fasta.read_text(encoding="ascii") == text

    assert _tmp_residue(tmp_dir) == []


def test_helper_returns_non_bgzf_input_unchanged_with_zero_filesystem_work(tmp_path, monkeypatch):
    plain = tmp_path / "ref.fa"
    payload = _genome_text().encode("ascii")
    plain.write_bytes(payload)
    before_tree = _tree_snapshot(tmp_path)
    before_stat = plain.stat()

    with plain_fasta_for_tools(plain) as tool_fasta:
        assert tool_fasta == plain
        # Nothing was created while the context was open either.
        assert _tree_snapshot(tmp_path) == before_tree
        # Settings (and therefore the data volume) were never touched.
        assert not (tmp_path / "data").exists()

    assert _tree_snapshot(tmp_path) == before_tree
    after_stat = plain.stat()
    assert (after_stat.st_size, after_stat.st_mtime_ns) == (before_stat.st_size, before_stat.st_mtime_ns)


def test_helper_cleans_up_when_the_body_raises(tmp_path, monkeypatch):
    tmp_dir = _use_test_data_dir(tmp_path, monkeypatch)
    packed = tmp_path / "ref.fa.bgz"
    _write_bgzf(packed, _genome_text().encode("ascii"))

    with pytest.raises(RuntimeError, match="boom"):
        with plain_fasta_for_tools(packed) as tool_fasta:
            assert tool_fasta.read_text(encoding="ascii").startswith(">chr1")
            raise RuntimeError("boom")

    assert _tmp_residue(tmp_dir) == []


# ---------------------------------------------------------------------------
# 3. decompression-bomb budget is reused, with no residue on rejection
# ---------------------------------------------------------------------------

def test_helper_rejects_bgzf_over_the_expanded_size_cap_without_residue(tmp_path, monkeypatch):
    tmp_dir = _use_test_data_dir(tmp_path, monkeypatch)
    monkeypatch.setenv("PRIMER_MAX_PARSE_SIZE", "1024")
    monkeypatch.setenv("PRIMER_MAX_EXPANDED_SIZE", "4096")
    monkeypatch.setenv("PRIMER_MAX_COMPRESSION_RATIO", "1000")
    packed = tmp_path / "bomb.fa.bgz"
    _write_bgzf(packed, _fasta_text(("chr1", _sequence(20_000, 7))).encode("ascii"))

    with pytest.raises(FileTooLargeError):
        with plain_fasta_for_tools(packed):
            raise AssertionError("an over-budget BGZF must never be materialised")

    assert _tmp_residue(tmp_dir) == []


def test_alignment_index_build_surfaces_the_existing_bomb_error(tmp_path, monkeypatch):
    if _BLAST_BINARIES is None:
        pytest.skip("vendored NCBI BLAST+ blastn/makeblastdb are not available")
    tmp_dir = _use_test_data_dir(tmp_path, monkeypatch)
    monkeypatch.setenv("PRIMER_BLASTN_BIN", str(_BLAST_BINARIES[0]))
    monkeypatch.setenv("PRIMER_MAKEBLASTDB_BIN", str(_BLAST_BINARIES[1]))
    monkeypatch.setenv("PRIMER_MAX_PARSE_SIZE", "1024")
    monkeypatch.setenv("PRIMER_MAX_EXPANDED_SIZE", "4096")
    monkeypatch.setenv("PRIMER_MAX_COMPRESSION_RATIO", "1000")
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    packed = tmp_path / "bomb.fa.bgz"
    _write_bgzf(packed, _fasta_text(("chr1", _sequence(20_000, 9))).encode("ascii"))
    # The cap also rejects the in-place BGZF index, so satisfy the "indexed"
    # precondition directly; the guard under test fires while converting the
    # genome for makeblastdb.
    (genome_dir / "fasta_index.json").write_text("{}", encoding="utf-8")

    from primer3.web.services.blast_service import BlastService

    service = BlastService(upload_repo=_Repo(packed, genome_dir))
    with pytest.raises(FileTooLargeError):
        service.prepare_genome_database("genome-1")

    assert _tmp_residue(tmp_dir) == []
    assert not (genome_dir / "blastdb").exists()


# ---------------------------------------------------------------------------
# 1 + 2. real makeblastdb: BGZF succeeds exactly like plain FASTA
# ---------------------------------------------------------------------------

def _blast_index_status(fasta: Path, genome_dir: Path) -> dict:
    """Run the real product status path that used to report ``error``."""
    service = GenomeService(upload_repo=_Repo(fasta, genome_dir))
    prepared = service._prepare_specificity_indexes("genome-1")
    return prepared["blast"]


@requires_blast
def test_real_makeblastdb_indexes_a_bgzf_genome(tmp_path, monkeypatch):
    tmp_dir = _use_test_data_dir(tmp_path, monkeypatch)
    monkeypatch.setenv("PRIMER_BLASTN_BIN", str(_BLAST_BINARIES[0]))
    monkeypatch.setenv("PRIMER_MAKEBLASTDB_BIN", str(_BLAST_BINARIES[1]))
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    packed = tmp_path / "ref.fa.bgz"
    _write_bgzf(packed, _genome_text().encode("ascii"))
    _write_index(packed, genome_dir)

    status = _blast_index_status(packed, genome_dir)

    assert status["status"] != "error", status
    assert status["status"] == "ready", status
    assert "does NOT appear to be FASTA" not in json.dumps(status)
    database_dir = genome_dir / "blastdb"
    assert _database_format(database_dir) in {"v5", "legacy"}
    assert (database_dir / "manifest.json").is_file()
    assert sorted(path.name for path in database_dir.glob("genome.*")) != []
    # The temporary plain FASTA was streamed, consumed, and removed.
    assert _tmp_residue(tmp_dir) == []


@requires_blast
def test_real_makeblastdb_plain_fasta_control_creates_no_temp_files(tmp_path, monkeypatch):
    tmp_dir = _use_test_data_dir(tmp_path, monkeypatch)
    monkeypatch.setenv("PRIMER_BLASTN_BIN", str(_BLAST_BINARIES[0]))
    monkeypatch.setenv("PRIMER_MAKEBLASTDB_BIN", str(_BLAST_BINARIES[1]))
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    plain = tmp_path / "ref.fa"
    plain.write_text(_genome_text(), encoding="ascii")
    _write_index(plain, genome_dir)

    status = _blast_index_status(plain, genome_dir)

    assert status["status"] == "ready", status
    assert _database_format(genome_dir / "blastdb") in {"v5", "legacy"}
    # The plain path never materialises a temp copy at all.
    assert _tmp_residue(tmp_dir) == []


# ---------------------------------------------------------------------------
# 4. real bowtie-build over a BGZF genome (skipped when Bowtie is absent)
# ---------------------------------------------------------------------------

@requires_bowtie
def test_real_bowtie_build_indexes_a_bgzf_genome(tmp_path, monkeypatch):
    tmp_dir = _use_test_data_dir(tmp_path, monkeypatch)
    monkeypatch.setenv("PRIMER_BOWTIE_BIN", str(_BOWTIE_BINARIES[0]))
    monkeypatch.setenv("PRIMER_BOWTIE_BUILD", str(_BOWTIE_BINARIES[1]))
    genome_dir = tmp_path / "genome"
    genome_dir.mkdir()
    packed = tmp_path / "ref.fa.bgz"
    _write_bgzf(packed, _genome_text().encode("ascii"))
    _write_index(packed, genome_dir)

    service = BowtieService(upload_repo=_Repo(packed, genome_dir))
    result = service.prepare_genome_index("genome-1")

    assert result["status"] == "ready", result
    assert service.index_status("genome-1")["status"] == "ready"
    index_dir = genome_dir / "bowtie_index"
    assert sorted(path.name for path in index_dir.glob("genome.*.ebwt*")) != []
    assert _tmp_residue(tmp_dir) == []


# ---------------------------------------------------------------------------
# 5. regression: the non-BGZF upload path is byte-for-byte untouched
# ---------------------------------------------------------------------------

def test_single_member_gzip_named_bgz_is_not_treated_as_bgzf(tmp_path, monkeypatch):
    # A plain gzip stream is expanded at upload time, so the aligner path must
    # still see an ordinary file and never attempt a BGZF decompression.
    tmp_dir = _use_test_data_dir(tmp_path, monkeypatch)
    plain = tmp_path / "expanded.fa"
    plain.write_text(_genome_text(), encoding="ascii")
    gzip_copy = tmp_path / "actually_gzip.bgz"
    gzip_copy.write_bytes(gzip.compress(plain.read_bytes()))

    assert is_bgzf(gzip_copy) is False
    with plain_fasta_for_tools(plain) as tool_fasta:
        assert tool_fasta == plain
    assert _tmp_residue(tmp_dir) == []
