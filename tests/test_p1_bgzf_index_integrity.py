"""P1 fix F1: BGZF stale-index integrity and the read-path ``ISIZE`` self-check.

Independent verifier V12 found (report S1) that BGZF random access trusted the
*accumulated* ``ISIZE`` of the block table: after a genome had been indexed, an
in-place edit of one member's ``ISIZE`` trailer -- with the file size and mtime
restored, which is what bit rot, ``cp -p`` or ``rsync -t`` produce -- was still
accepted by the index-reuse check (``index_source_matches`` compared only
``size`` + ``mtime_ns``).  Because ``ISIZE`` is *not* covered by the member
CRC32, reading a later block returned HTTP 200 with a silently shifted sequence
(99 bytes in V12's measurement).

The tests below are written against the fixed contract:

* reuse needs a recorded content fingerprint (SHA-256 of the stored payload,
  the same digest content-addressed uploads already compute) and a mismatch --
  or an unverifiable payload -- must never be trusted;
* the block table itself is verified (per-member CRC32 + ``ISIZE``) before any
  random access relies on its cumulative offsets;
* a block whose real decompressed length disagrees with the block table raises
  an explicit typed error instead of returning bytes.

The BGZF writer/helpers are reused from ``tests/test_p1_bgzf.py`` so the two
files cannot drift apart.
"""
from __future__ import annotations

import hashlib
import os
import time
from array import array
from pathlib import Path

import pytest

from primer3.web.genome import bgzf as bgzf_module
from primer3.web.genome.bgzf import (
    BgzfBlockIndex,
    BgzfFormatError,
    BgzfReader,
    build_block_index,
)
from primer3.web.genome.fasta_indexer import index_fasta_with_backend
from primer3.web.genome.fasta_stream import (
    index_source_matches,
    load_index,
    read_sequence,
    save_index,
)
from tests.test_p1_bgzf import (
    BLOCK,
    _fasta_record,
    _sequence,
    _write_bgzf,
)

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _payload() -> bytes:
    """A FASTA with several full BGZF blocks plus a short tail member."""
    return (
        _fasta_record("chr1", _sequence(2 * BLOCK + 5_000, 31))
        + _fasta_record("chr2", _sequence(4_000, 32))
    ).encode("ascii")


def _iter_members(raw: bytes):
    """Yield ``(offset, member_size)`` for every BGZF member in ``raw``.

    Deliberately independent of the module under test: the tamper helper below
    must not learn its own notion of the layout from ``bgzf``.
    """
    offset = 0
    while offset + 12 <= len(raw):
        if raw[offset:offset + 3] != b"\x1f\x8b\x08":
            break
        extra_len = int.from_bytes(raw[offset + 10:offset + 12], "little")
        position = offset + 12
        end = position + extra_len
        member_size = None
        while position + 4 <= end:
            sub_len = int.from_bytes(raw[position + 2:position + 4], "little")
            if raw[position:position + 2] == b"BC":
                member_size = int.from_bytes(raw[position + 4:position + 6], "little") + 1
            position += 4 + sub_len
        if member_size is None:
            break
        yield offset, member_size
        offset += member_size


def _tamper_isize_in_place(path: Path, member: int, delta: int) -> None:
    """Rewrite one member's ``ISIZE`` trailer, keeping size and mtime intact.

    This is the S1 attack: a 4-byte in-place edit (bit rot / ``cp -p``) that the
    old size+mtime reuse check could not see.  ``os.utime`` restores the mtime;
    on every real filesystem the write still bumps ctime, which is what the fix
    uses to invalidate its in-process verification caches.
    """
    before = path.stat()
    raw = bytearray(path.read_bytes())
    members = list(_iter_members(bytes(raw)))
    assert 0 <= member < len(members), members
    offset, member_size = members[member]
    trailer = offset + member_size - 4
    claimed = int.from_bytes(raw[trailer:trailer + 4], "little")
    raw[trailer:trailer + 4] = (claimed + delta).to_bytes(4, "little")
    assert len(raw) == before.st_size
    path.write_bytes(bytes(raw))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = path.stat()
    assert after.st_size == before.st_size
    # mtime is restored; ctime is not forgeable from userspace.
    assert after.st_mtime_ns == before.st_mtime_ns


def _indexed_bgzf(tmp_path: Path):
    """Return ``(text, plain, packed, index, index_json)`` for one payload."""
    text = _payload()
    plain = tmp_path / "ref.fa"
    plain.write_bytes(text)
    packed = tmp_path / "ref.fa.bgz"
    _write_bgzf(packed, text)

    index, _metadata = index_fasta_with_backend(packed, backend="python")
    index_json = tmp_path / "fasta_index.json"
    save_index(index, index_json)
    return text, plain, packed, index, index_json


# ---------------------------------------------------------------------------
# 1. S1 reproduction: stale index after in-place ISIZE tampering
# ---------------------------------------------------------------------------


def test_inplace_isize_tamper_is_detected_and_never_silently_shifted(tmp_path):
    _text, plain, packed, _index, index_json = _indexed_bgzf(tmp_path)
    loaded = load_index(index_json, packed)
    entry = loaded.get_entry("chr1")
    assert entry is not None

    # Ground truth from the byte-identical plain FASTA.
    ground_truth = read_sequence(plain, entry, 2 * BLOCK, 2 * BLOCK + 240)
    assert read_sequence(packed, entry, 2 * BLOCK, 2 * BLOCK + 240) == ground_truth
    original_digest = hashlib.sha256(packed.read_bytes()).hexdigest()
    assert loaded.metadata["source"]["sha256"] == original_digest

    committed_size, committed_mtime = packed.stat().st_size, packed.stat().st_mtime_ns
    # Member 1 is a full 0xFF00-byte block; shrinking its ISIZE by 100 shifts
    # the accumulated uncompressed offsets of every later member.
    _tamper_isize_in_place(packed, member=1, delta=-100)
    assert packed.stat().st_size == committed_size
    assert packed.stat().st_mtime_ns == committed_mtime

    # (a) The reuse gate must refuse the stale index: content changed even
    #     though size and mtime did not.
    assert index_source_matches(loaded, packed) is False

    # (b) A direct read must either fail loudly or still return the original
    #     bytes.  A shifted sequence is the one forbidden outcome.
    outcome: str | None = None
    failure: BaseException | None = None
    try:
        outcome = read_sequence(packed, entry, 2 * BLOCK, 2 * BLOCK + 240)
    except BgzfFormatError as exc:  # includes BgzfIntegrityError
        failure = exc
    if failure is not None:
        assert "block" in str(failure).lower()
    else:
        assert outcome == ground_truth, "tampered BGZF read silently returned shifted data"


def test_tampered_member_is_rejected_by_the_verified_block_scan(tmp_path):
    _text, _plain, packed, _index, _index_json = _indexed_bgzf(tmp_path)
    _tamper_isize_in_place(packed, member=1, delta=-100)

    # Cold caches: a fresh scan must refuse the corrupt payload, not build a
    # block table from a lying trailer.
    bgzf_module.clear_index_cache()
    with pytest.raises(BgzfFormatError) as caught:
        build_block_index(packed, verify=True)
    assert "integrity" in str(caught.value).lower() or "expected" in str(caught.value).lower()

    with pytest.raises(BgzfFormatError):
        BgzfReader(packed)


def test_tampered_bgzf_cannot_be_reindexed_into_a_trusted_index(tmp_path):
    _text, _plain, packed, _index, _index_json = _indexed_bgzf(tmp_path)
    _tamper_isize_in_place(packed, member=1, delta=-100)
    bgzf_module.clear_index_cache()

    # Rebuilding must fail closed; it must never produce a fresh index that
    # "verifies" the shifted stream.
    with pytest.raises(BgzfFormatError):
        index_fasta_with_backend(packed, backend="python")


def test_plain_fasta_stale_index_is_rejected_then_reindexed(tmp_path):
    payload = b">chr1 demo\nACGTACGT\nACGT\n"
    fasta = tmp_path / "plain.fa"
    fasta.write_bytes(payload)

    index, _metadata = index_fasta_with_backend(fasta, backend="python")
    index_path = tmp_path / "plain_index.json"
    save_index(index, index_path)
    loaded = load_index(index_path, fasta)
    assert index_source_matches(loaded, fasta) is True

    # A same-size, same-mtime in-place substitution must still be caught by the
    # content fingerprint (mtime is restored, as an attacker or `cp -p` would).
    before = fasta.stat()
    # ctime is the cache invalidator while mtime is deliberately restored.
    # Separate writes across filesystem ticks rather than relying on CPU speed.
    time.sleep(0.02)
    fasta.write_bytes(payload.replace(b"ACGTACGT", b"TTTTTTTT", 1))
    os.utime(fasta, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert fasta.stat().st_size == before.st_size
    assert fasta.stat().st_mtime_ns == before.st_mtime_ns
    assert fasta.stat().st_ctime_ns != before.st_ctime_ns
    assert index_source_matches(loaded, fasta) is False

    # Re-indexing the current bytes yields a trusted index again.
    rebuilt, _metadata = index_fasta_with_backend(fasta, backend="python")
    save_index(rebuilt, index_path)
    reloaded = load_index(index_path, fasta)
    assert index_source_matches(reloaded, fasta) is True
    assert read_sequence(fasta, reloaded.get_entry("chr1"), 0, 12) == "TTTTTTTTACGT"


# ---------------------------------------------------------------------------
# 2. read-path self-check: block bytes vs the block table's ISIZE
# ---------------------------------------------------------------------------


def test_read_path_rejects_block_whose_length_disagrees_with_block_table(tmp_path):
    _text, _plain, packed, _index, _index_json = _indexed_bgzf(tmp_path)
    real = build_block_index(packed, verify=True)

    # A block table whose cumulative uncompressed offsets understate member 1:
    # blocks after it are internally consistent but globally shifted, which is
    # exactly the S1 shape.  Reading through it must raise, never shift.
    compressed = array("q", [real.compressed_offset(i) for i in range(real.block_count)])
    uncompressed = array("q", [real.uncompressed_offset(i) for i in range(real.block_count)])
    for i in range(2, len(uncompressed)):
        uncompressed[i] -= 100
    shifted = BgzfBlockIndex(compressed, uncompressed, real.compressed_size, real.uncompressed_size)

    with BgzfReader(packed, index=shifted) as reader:
        with pytest.raises(BgzfFormatError, match="decompressed to .* expected"):
            reader.read_range(real.uncompressed_offset(1), real.uncompressed_offset(1) + 8)


def test_block_table_records_are_self_consistent_for_an_intact_file(tmp_path):
    _text, _plain, packed, _index, _index_json = _indexed_bgzf(tmp_path)
    index = build_block_index(packed, verify=True)
    assert index.verified is True
    assert index.payload_sha256 == hashlib.sha256(packed.read_bytes()).hexdigest()
    total = 0
    for block in range(index.block_count):
        assert index.uncompressed_offset(block) == total
        total += index.uncompressed_size_at(block)
    assert total == index.uncompressed_size


# ---------------------------------------------------------------------------
# 3. regression: untouched inputs behave exactly as before
# ---------------------------------------------------------------------------


def test_plain_and_untampered_bgzf_reads_are_unchanged(tmp_path):
    text = _payload()
    plain = tmp_path / "ref.fa"
    plain.write_bytes(text)
    packed = tmp_path / "ref.fa.bgz"
    _write_bgzf(packed, text)

    plain_index, _ = index_fasta_with_backend(plain, backend="python")
    bgzf_index, metadata = index_fasta_with_backend(packed)
    assert metadata["backend"] == "python"
    assert metadata["compression"] == "bgzf"

    for seqid in plain_index.seqids():
        reference = plain_index.get_entry(seqid)
        candidate = bgzf_index.get_entry(seqid)
        for start, end in [(0, 40), (BLOCK - 3, BLOCK + 5), (2 * BLOCK, 2 * BLOCK + 240)]:
            expected = read_sequence(plain, reference, start, end)
            assert read_sequence(packed, candidate, start, end) == expected


def test_bgzf_random_access_leaves_no_decompressed_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    text = _payload()
    packed = tmp_path / "ref.fa.bgz"
    _write_bgzf(packed, text)

    index, _metadata = index_fasta_with_backend(packed, backend="python")
    save_index(index, tmp_path / "fasta_index.json")
    entry = index.get_entry("chr1")
    read_sequence(packed, entry, 2 * BLOCK, 2 * BLOCK + 120)

    residue = sorted(str(p) for p in tmp_path.rglob("*.decompressed"))
    residue += sorted(str(p) for p in (tmp_path / "data").rglob("*.decompressed"))
    assert residue == []
