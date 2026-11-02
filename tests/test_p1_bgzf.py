"""P1: BGZF (``.bgz``/``.bgzf``) end-to-end support and decompression-bomb guards.

Covered behaviour:

* ``primer3/web/genome/bgzf.py`` (new) parses standard BGZF blocks, builds a
  compact block index without decompressing, and reads a base range by
  decompressing only the blocks that range touches.
* ``fasta_stream`` / ``fasta_indexer`` index and read a ``.bgz`` FASTA in place,
  producing byte-for-byte the same sequence as the identical plain FASTA.
* ``storage/uploads.py`` accepts ``.bgz``/``.bgzf``, stores the compressed
  payload without materialising a ``.decompressed`` copy, and falls back to the
  existing expansion path for a normal single-member gzip that merely carries a
  ``.bgz`` name.
* Both expansion limits (expanded total and expanded/compressed ratio) are
  enforced on the expanding path, on streaming validation, and on the in-place
  BGZF random-access path.

The BGZF writer below is a test-local helper: it emits ordinary gzip members
with a ``BC`` extra subfield and a correct ``BSIZE``, which is exactly what
``bgzip`` produces.  No third-party dependency is used; the single test that
shells out to a real ``bgzip`` is skipped when the binary is absent.
"""
from __future__ import annotations

import gzip
import random
import shutil
import struct
import subprocess
import zlib
from io import BytesIO
from pathlib import Path

import pytest

from primer3.web.errors import FileTooLargeError, ValidationError
from primer3.web.genome import bgzf as bgzf_module
from primer3.web.genome.bgzf import (
    BGZF_EOF,
    BgzfReader,
    build_block_index,
    is_bgzf,
)
from primer3.web.genome.fasta_indexer import index_fasta_with_backend
from primer3.web.genome.fasta_stream import index_fasta, read_sequence
from primer3.web.storage.uploads import (
    UploadStorage,
    _claimed_format,
    _is_gzip_upload,
    _without_gzip_suffix,
)

# bgzip splits at 0xFF00-byte boundaries so a worst-case (incompressible) block
# still fits below the 65536-byte BGZF block ceiling.
BLOCK = 0xFF00


# ---------------------------------------------------------------------------
# test-local BGZF writer
# ---------------------------------------------------------------------------

def _bgzf_block(payload: bytes) -> bytes:
    compressor = zlib.compressobj(6, zlib.DEFLATED, -15)
    compressed = compressor.compress(payload) + compressor.flush()
    total = 12 + 6 + len(compressed) + 8
    assert total <= 65536, "a single BGZF block must stay within 65536 bytes"
    header = struct.pack("<BBBBIBBH", 0x1F, 0x8B, 0x08, 0x04, 0, 0, 0xFF, 6)
    extra = b"BC" + struct.pack("<HH", 2, total - 1)
    trailer = struct.pack("<II", zlib.crc32(payload) & 0xFFFFFFFF, len(payload) & 0xFFFFFFFF)
    return header + extra + compressed + trailer


def _bgzf_bytes(data: bytes, *, chunk: int = BLOCK, eof: bool = True) -> bytes:
    out = bytearray()
    for start in range(0, len(data), chunk):
        out += _bgzf_block(data[start:start + chunk])
    if not data:
        out += _bgzf_block(b"")
    if eof:
        out += BGZF_EOF
    return bytes(out)


def _write_bgzf(path: Path, data: bytes, *, chunk: int = BLOCK, eof: bool = True) -> None:
    path.write_bytes(_bgzf_bytes(data, chunk=chunk, eof=eof))


# ---------------------------------------------------------------------------
# fixtures / helpers
# ---------------------------------------------------------------------------

def _sequence(length: int, seed: int = 7) -> str:
    rng = random.Random(seed)
    return "".join(rng.choice("ACGT") for _ in range(length))


def _fasta_record(seqid: str, seq: str, width: int = 60) -> str:
    lines = [f">{seqid} synthetic bgzf test contig"]
    for start in range(0, len(seq), width):
        lines.append(seq[start:start + width])
    return "\n".join(lines) + "\n"


def _storage(tmp_path: Path, monkeypatch) -> UploadStorage:
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    return UploadStorage(tmp_path / "uploads")


def _assert_no_partial_files(storage: UploadStorage) -> None:
    """No staging temp and no half-written ``.decompressed`` may survive."""
    residue = sorted(str(path) for path in storage.tmp_dir.rglob("*"))
    residue += sorted(str(path) for path in storage.uploads_dir.rglob("*.decompressed"))
    assert residue == [], residue


def _assert_upload_rejected_cleanly(storage: UploadStorage) -> None:
    _assert_no_partial_files(storage)
    assert [str(path) for path in storage.uploads_dir.rglob("*")] == []


def _sample_payload(seed: int = 1) -> bytes:
    return (
        _fasta_record("chr1", _sequence(200_000, seed))
        + _fasta_record("chr2", _sequence(70_000, seed + 1))
    ).encode("ascii")


# ---------------------------------------------------------------------------
# 1 + 2. block parsing, index, and random-access equivalence
# ---------------------------------------------------------------------------

def test_bgzf_block_index_is_compact_and_reports_totals(tmp_path):
    text = _sample_payload()
    packed = tmp_path / "ref.fa.bgz"
    _write_bgzf(packed, text)

    index = build_block_index(packed)

    assert is_bgzf(packed) is True
    assert index.uncompressed_size == len(text)
    assert index.compressed_size == packed.stat().st_size
    # Data blocks plus the standard 28-byte EOF marker block.
    assert index.block_count == (len(text) + BLOCK - 1) // BLOCK + 1


def test_bgzf_reader_decompresses_only_requested_blocks(tmp_path):
    text = _sample_payload()
    packed = tmp_path / "ref.fa.bgz"
    _write_bgzf(packed, text)

    reader = BgzfReader(packed)
    try:
        start = 2 * BLOCK + 123
        reader.seek(start)
        chunk = reader.read(40)
        assert chunk == text[start:start + 40]
        # A 40-byte read never decompresses more than the two blocks it spans.
        assert reader.blocks_decompressed <= 2
    finally:
        reader.close()


@pytest.mark.parametrize("eof", [True, False], ids=["with-eof", "without-eof"])
def test_bgzf_random_access_matches_plain_fasta(tmp_path, eof):
    seq_a = _sequence(200_000, 1)
    seq_b = _sequence(70_000, 2)
    text = (_fasta_record("chr1", seq_a) + _fasta_record("chr2", seq_b)).encode("ascii")

    plain = tmp_path / "ref.fa"
    plain.write_bytes(text)
    packed = tmp_path / "ref.fa.bgz"
    _write_bgzf(packed, text, eof=eof)

    plain_index = index_fasta(plain)
    bgzf_index = index_fasta(packed)

    assert bgzf_index.seqids() == plain_index.seqids()
    for seqid in plain_index.seqids():
        reference = plain_index.get_entry(seqid)
        candidate = bgzf_index.get_entry(seqid)
        # Offsets are uncompressed-stream coordinates, so they must match the
        # plain FASTA exactly.
        assert (
            candidate.length,
            candidate.offset,
            candidate.line_width,
            candidate.line_bytes,
        ) == (
            reference.length,
            reference.offset,
            reference.line_width,
            reference.line_bytes,
        )

    # Windows that land on the file start/end, exactly on a block boundary,
    # across a boundary, inside the final short block, and outside the contig.
    windows: list[tuple[int, int]] = [(-5, 10), (0, 1), (0, 61), (5, 5), (10, 4000)]
    for pos in (BLOCK - 5, BLOCK, BLOCK + 7, 2 * BLOCK, 2 * BLOCK + 1, 3 * BLOCK):
        windows.append((pos, pos + 137))
    for seqid, seq in (("chr1", seq_a), ("chr2", seq_b)):
        reference = plain_index.get_entry(seqid)
        candidate = bgzf_index.get_entry(seqid)
        windows.extend([
            (0, len(seq)),
            (len(seq) - 1, len(seq)),
            (len(seq) - 500, len(seq)),
            (len(seq), len(seq) + 50),
        ])
        for start, end in windows:
            expected = read_sequence(plain, reference, start, end)
            assert read_sequence(packed, candidate, start, end) == expected
            clamped_start = max(0, min(start, len(seq)))
            clamped_end = max(clamped_start, min(end, len(seq)))
            assert expected == seq[clamped_start:clamped_end].upper()


def test_bgzf_index_matches_python_backend_end_to_end(tmp_path):
    seq_a, seq_b = _sequence(200_000, 11), _sequence(70_000, 12)
    text = (_fasta_record("chr1", seq_a) + _fasta_record("chr2", seq_b)).encode("ascii")
    packed = tmp_path / "ref.fa.bgz"
    _write_bgzf(packed, text)

    index, metadata = index_fasta_with_backend(packed, backend="python")

    assert metadata["backend"] == "python"
    assert index.sequence_count == 2
    entry = index.get_entry("chr1")
    assert entry.length == len(seq_a)
    assert read_sequence(packed, entry, 0, 120) == seq_a[:120]
    assert read_sequence(packed, entry, entry.length - 10, entry.length + 99) == seq_a[-10:]


def test_is_bgzf_detects_content_not_extension(tmp_path):
    bgzf_named_fa = tmp_path / "actually_bgzf.fa"
    _write_bgzf(bgzf_named_fa, b">c1\nACGTACGT\n")
    assert is_bgzf(bgzf_named_fa) is True

    gzip_named_bgz = tmp_path / "actually_gzip.bgz"
    gzip_named_bgz.write_bytes(gzip.compress(b">c1\nACGTACGT\n"))
    assert is_bgzf(gzip_named_bgz) is False


# ---------------------------------------------------------------------------
# 3. upload acceptance and format inference
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("filename", "payload", "expected_format"),
    [
        ("genes.fa.bgz", b">chr1 demo\nACGTACGTACGT\n", "fasta"),
        (
            "genes.gff3.bgz",
            b"##gff-version 3\nchr1\tsrc\tgene\t1\t10\t.\t+\t.\tID=g1\n",
            # The upload validator reports the parser family ("gff"); the
            # .gff3 claim itself is asserted in test_bgz_suffix_helpers.
            "gff",
        ),
        ("genes.bed.bgz", b"chr1\t0\t10\tgene-1\t500\t+\n", "bed"),
    ],
)
def test_bgz_biological_uploads_are_accepted(
    tmp_path, monkeypatch, filename, payload, expected_format
):
    storage = _storage(tmp_path, monkeypatch)

    result = storage.save_stream(
        filename, BytesIO(_bgzf_bytes(payload)), "application/gzip", None
    )

    assert result["detected_format"] == expected_format
    assert result["filename"] == filename
    assert Path(result["stored_path"]).read_bytes() == _bgzf_bytes(payload)


def test_bgz_suffix_helpers_are_case_insensitive():
    assert _is_gzip_upload("genes.fa.bgz") is True
    assert _is_gzip_upload("genes.fa.BGZF") is True
    assert _is_gzip_upload("genes.fa.bgz", "text/plain") is True
    assert _is_gzip_upload("genes.fa", "application/gzip") is True

    assert _without_gzip_suffix("genes.gff3.bgz") == "genes.gff3"
    assert _without_gzip_suffix("GENES.GFF3.BGZF") == "GENES.GFF3"
    assert _without_gzip_suffix("genes.fa.gz") == "genes.fa"
    assert _without_gzip_suffix("genes.fa") == "genes.fa"

    assert _claimed_format("genes.gff3.bgz", "application/gzip") == "gff3"
    assert _claimed_format("genes.bed.bgzf", "application/gzip") == "bed"
    assert _claimed_format("genes.fa.bgz") == "fasta"


def test_annotation_format_inference_strips_bgz_suffix():
    from primer3.web.services.genome_service import _annotation_format_from_filename

    assert _annotation_format_from_filename("genes.gff3.bgz") == "gff3"
    assert _annotation_format_from_filename("genes.gff3.bgzf") == "gff3"
    assert _annotation_format_from_filename("genes.bed.bgz") == "bed"
    assert _annotation_format_from_filename("genes.gtf.BGZ") == "gtf"
    assert _annotation_format_from_filename("genes.gff3.gz") == "gff3"
    assert _annotation_format_from_filename("refseq.txt") is None


# ---------------------------------------------------------------------------
# 4. no materialised expansion for a genuine BGZF FASTA
# ---------------------------------------------------------------------------

def test_bgzf_fasta_is_stored_and_indexed_in_place(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    seq_a, seq_b = _sequence(200_000, 3), _sequence(70_000, 4)
    text = (_fasta_record("chr1", seq_a) + _fasta_record("chr2", seq_b)).encode("ascii")
    packed = _bgzf_bytes(text)

    result = storage.save_stream(
        "genome.fa.bgz", BytesIO(packed), "application/gzip", "fasta"
    )

    assert result["detected_format"] == "fasta"
    assert result["compressed"] is True
    assert result.get("bgzf") is True
    assert result["filename"] == "genome.fa.bgz"
    assert result["file_size"] == len(text)
    assert result["compressed_file_size"] == len(packed)

    stored = Path(result["stored_path"])
    # The compressed payload is stored unchanged: no decompressed copy exists.
    assert stored.read_bytes() == packed
    assert sorted(stored.parent.glob("*.decompressed")) == []
    _assert_no_partial_files(storage)

    index, _ = index_fasta_with_backend(stored, backend="python")
    assert read_sequence(stored, index.get_entry("chr1"), 0, 200) == seq_a[:200]
    assert read_sequence(stored, index.get_entry("chr2"), 0, 30) == seq_b[:30]
    assert read_sequence(stored, index.get_entry("chr2"), len(seq_b) - 5, len(seq_b) + 5) == seq_b[-5:]


def test_bgzf_indexing_leaves_no_decompressed_sidecar(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    text = _sample_payload(seed=5)
    result = storage.save_stream(
        "ref.fa.bgz", BytesIO(_bgzf_bytes(text)), "application/gzip", "fasta"
    )

    stored = Path(result["stored_path"])
    index_fasta(stored)
    read_sequence(stored, index_fasta(stored).get_entry("chr1"), 0, 64)

    assert list(storage.uploads_dir.rglob("*.decompressed")) == []
    assert list(storage.tmp_dir.rglob("*.decompressed")) == []


# ---------------------------------------------------------------------------
# 5. fallback for a plain single-member gzip that carries a .bgz name
# ---------------------------------------------------------------------------

def test_single_member_gzip_named_bgz_falls_back_to_expansion(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    text = b">chr1 demo\nACGTACGTACGT\nACGT\n"
    packed = gzip.compress(text)

    result = storage.save_stream("genome.fa.bgz", BytesIO(packed), "application/gzip", "fasta")

    assert result["detected_format"] == "fasta"
    assert result["compressed"] is True
    assert result.get("bgzf") is not True
    # The fallback expands to a seekable payload and strips the compression suffix.
    assert result["filename"] == "genome.fa"
    assert result["file_size"] == len(text)
    stored = Path(result["stored_path"])
    assert stored.read_bytes() == text
    _assert_no_partial_files(storage)

    index, _ = index_fasta_with_backend(stored, backend="python")
    assert read_sequence(stored, index.get_entry("chr1"), 0, 12) == "ACGTACGTACGT"


# ---------------------------------------------------------------------------
# 6. decompression-bomb guards
# ---------------------------------------------------------------------------

def _cap_env(monkeypatch, *, parse: int = 1024, expanded: int, ratio: int) -> None:
    monkeypatch.setenv("PRIMER_MAX_PARSE_SIZE", str(parse))
    monkeypatch.setenv("PRIMER_MAX_EXPANDED_SIZE", str(expanded))
    monkeypatch.setenv("PRIMER_MAX_COMPRESSION_RATIO", str(ratio))


def test_expanded_size_cap_rejects_in_place_bgzf_without_residue(tmp_path, monkeypatch):
    _cap_env(monkeypatch, expanded=4096, ratio=1000)
    storage = _storage(tmp_path, monkeypatch)
    packed = _bgzf_bytes(_fasta_record("chr1", _sequence(20_000, 6)).encode())

    with pytest.raises(FileTooLargeError):
        storage.save_stream("bomb.fa.bgz", BytesIO(packed), "application/gzip", "fasta")

    _assert_upload_rejected_cleanly(storage)


def test_expanded_size_cap_rejects_expanding_gzip_without_residue(tmp_path, monkeypatch):
    _cap_env(monkeypatch, expanded=4096, ratio=1000)
    storage = _storage(tmp_path, monkeypatch)
    packed = gzip.compress(_fasta_record("chr1", _sequence(20_000, 7)).encode())

    with pytest.raises(FileTooLargeError):
        storage.save_stream("bomb.fa.gz", BytesIO(packed), "application/gzip", "fasta")

    _assert_upload_rejected_cleanly(storage)


def test_expanded_size_cap_covers_streaming_validation(tmp_path, monkeypatch):
    _cap_env(monkeypatch, expanded=4096, ratio=1000)
    storage = _storage(tmp_path, monkeypatch)
    packed = gzip.compress(_fasta_record("chr1", _sequence(20_000, 8)).encode())

    with pytest.raises(FileTooLargeError):
        storage.validate_stream(BytesIO(packed), "bomb.fa.gz", "application/gzip", "fasta")


def test_expanded_size_cap_covers_bgzf_random_access_path(tmp_path, monkeypatch):
    text = _sample_payload(seed=9)
    packed = tmp_path / "ref.fa.bgz"
    _write_bgzf(packed, text)
    _cap_env(monkeypatch, expanded=4096, ratio=1000)

    with pytest.raises(FileTooLargeError):
        index_fasta(packed)
    with pytest.raises(FileTooLargeError):
        build_block_index(packed, max_expanded_size=4096)
    with pytest.raises(FileTooLargeError):
        BgzfReader(packed, max_expanded_size=4096)


def test_compression_ratio_cap_rejects_bgzf_bomb(tmp_path, monkeypatch):
    # The production floor keeps tiny files from being misjudged; patch it down
    # so a small, extremely compressible payload exercises the ratio branch.
    monkeypatch.setattr(bgzf_module, "MIN_RATIO_SAMPLE_BYTES", 16)
    _cap_env(monkeypatch, expanded=512 * 1024 * 1024, ratio=4)
    storage = _storage(tmp_path, monkeypatch)
    repetitive = _fasta_record("chr1", "ACGT" * 8000).encode()
    packed = _bgzf_bytes(repetitive)
    assert len(packed) >= 16

    with pytest.raises(ValidationError, match="ratio"):
        storage.save_stream("bomb.fa.bgz", BytesIO(packed), "application/gzip", "fasta")

    _assert_upload_rejected_cleanly(storage)


def test_compression_ratio_cap_covers_expansion_and_streaming(tmp_path, monkeypatch):
    monkeypatch.setattr(bgzf_module, "MIN_RATIO_SAMPLE_BYTES", 16)
    _cap_env(monkeypatch, expanded=512 * 1024 * 1024, ratio=4)
    storage = _storage(tmp_path, monkeypatch)
    packed = gzip.compress(_fasta_record("chr1", "ACGT" * 8000).encode())

    with pytest.raises(ValidationError, match="ratio"):
        storage.save_stream("bomb.fa.gz", BytesIO(packed), "application/gzip", "fasta")
    _assert_upload_rejected_cleanly(storage)

    with pytest.raises(ValidationError, match="ratio"):
        storage.validate_stream(BytesIO(packed), "bomb.fa.gz", "application/gzip", "fasta")


def test_ratio_floor_keeps_small_highly_compressible_fasta_acceptable(tmp_path, monkeypatch):
    # With the production 1 MiB floor, a small repetitive FASTA must not be
    # rejected even when its expansion ratio is far above max_compression_ratio.
    _cap_env(monkeypatch, expanded=512 * 1024 * 1024, ratio=2)
    storage = _storage(tmp_path, monkeypatch)
    payload = _fasta_record("chr1", "ACGT" * 8000).encode()

    plain = storage.save_stream("small.fa", BytesIO(payload), "text/plain", "fasta")
    assert plain["detected_format"] == "fasta"
    packed = storage.save_stream(
        "small.fa.gz", BytesIO(gzip.compress(payload)), "application/gzip", "fasta"
    )
    assert packed["detected_format"] == "fasta"
    assert packed["file_size"] == len(payload)


# ---------------------------------------------------------------------------
# 7. regressions: plain and gzip reads are unchanged
# ---------------------------------------------------------------------------

def test_plain_and_gzip_fasta_reads_are_unchanged(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    payload = b">c1\nACGTACGT\nACGT\n>c2 description\nTTTTAAAA\n"

    plain = storage.save_stream("plain.fa", BytesIO(payload), "text/plain", "fasta")
    assert plain["detected_format"] == "fasta"
    plain_path = Path(plain["stored_path"])
    assert plain_path.read_bytes() == payload
    plain_index, _ = index_fasta_with_backend(plain_path, backend="python")
    assert read_sequence(plain_path, plain_index.get_entry("c1")) == "ACGTACGTACGT"
    assert read_sequence(plain_path, plain_index.get_entry("c2"), 2, 7) == "TTAAA"

    packed = storage.save_stream(
        "packed.fa.gz", BytesIO(gzip.compress(payload)), "application/gzip", "fasta"
    )
    assert packed["filename"] == "packed.fa"
    gz_path = Path(packed["stored_path"])
    assert gz_path.read_bytes() == payload
    gz_index, _ = index_fasta_with_backend(gz_path, backend="python")
    assert read_sequence(gz_path, gz_index.get_entry("c1"), 0, 4) == "ACGT"
    assert read_sequence(gz_path, gz_index.get_entry("c2"), 0, 8) == "TTTTAAAA"


# ---------------------------------------------------------------------------
# 8. optional round-trip against the real bgzip encoder
# ---------------------------------------------------------------------------

@pytest.mark.skipif(shutil.which("bgzip") is None, reason="bgzip is optional")
def test_real_bgzip_output_reads_identically_to_plain_fasta(tmp_path, monkeypatch):
    seq_a, seq_b = _sequence(400_000, 21), _sequence(120_000, 22)
    text = (_fasta_record("chrA", seq_a) + _fasta_record("chrB", seq_b)).encode("ascii")
    plain = tmp_path / "real.fa"
    plain.write_bytes(text)
    subprocess.run(["bgzip", "-k", str(plain)], check=True, capture_output=True)
    bgz = tmp_path / "real.fa.gz"
    assert is_bgzf(bgz)

    storage = _storage(tmp_path, monkeypatch)
    result = storage.save_stream(
        "real.fa.bgz", BytesIO(bgz.read_bytes()), "application/gzip", "fasta"
    )
    assert result.get("bgzf") is True
    stored = Path(result["stored_path"])
    assert stored.read_bytes() == bgz.read_bytes()
    _assert_no_partial_files(storage)

    index, metadata = index_fasta_with_backend(stored)
    # Auto mode deliberately uses the in-process block-index reader for BGZF.
    assert metadata["backend"] == "python"
    assert metadata["compression"] == "bgzf"
    entry = index.get_entry("chrA")
    for start, end in [(0, 90), (69, 141), (len(seq_a) - 5, len(seq_a) + 40)]:
        assert read_sequence(stored, entry, start, end) == seq_a[max(0, start):min(end, len(seq_a))]

    reader = BgzfReader(stored)
    try:
        position = index.get_entry("chrB").offset - 3
        reader.seek(position)
        assert reader.read(10) == text[position:position + 10]
        assert reader.blocks_decompressed <= 2
    finally:
        reader.close()


def test_unparseable_bgzf_framing_falls_back_to_expansion(tmp_path, monkeypatch):
    # A valid BGZF member whose BSIZE is corrupted: the header still claims
    # BGZF, the block walk fails, and the upload must fall back to whole-stream
    # gzip expansion (BSIZE is only framing; gzip itself does not need it).
    payload = b">chr1 demo\nACGTACGTACGT\nACGT\n"
    broken = bytearray(_bgzf_bytes(payload, eof=False))
    assert broken[12:14] == b"BC"
    broken[16:18] = struct.pack("<H", 0xFFFF)

    storage = _storage(tmp_path, monkeypatch)
    result = storage.save_stream("broken.fa.bgz", BytesIO(bytes(broken)), "application/gzip", "fasta")

    assert result["detected_format"] == "fasta"
    assert result.get("bgzf") is not True
    stored = Path(result["stored_path"])
    assert stored.read_bytes() == payload
    _assert_no_partial_files(storage)

    index, _ = index_fasta_with_backend(stored, backend="python")
    assert read_sequence(stored, index.get_entry("chr1"), 0, 12) == "ACGTACGTACGT"
