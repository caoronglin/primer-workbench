"""Upload IO pass-count and fused digest/validation regressions.

The gzip expansion path materialises ``raw_path + ".decompressed"``.  It used
to read that whole file back twice: once through ``_sha256_file`` for
``file_hash``, and once through ``_validate_path`` for format validation.  Both
passes are now folded into the decompression itself -- the SHA-256 *and* the
format validators consume ``_ExpandedPayloadStream`` while the bytes are being
written.  These tests pin the exact canonical digest (so the shortcut cannot
silently change content identity), pin the ``validation`` dict against the
two-pass reference, prove that the expanded payload is never re-opened, and
keep the corrupt-gzip / expansion-budget cleanup plus the plain and in-place
BGZF branches unchanged.
"""
from __future__ import annotations

import builtins
import gzip
import hashlib
import os
import random
import shutil
import tempfile
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

import pytest

from primer3.web.errors import FileTooLargeError, ValidationError
from primer3.web.storage import uploads
from primer3.web.storage.uploads import UploadStorage

_ACGT = bytes(b"ACGT"[value & 3] for value in range(256))

BED_OK = b"track name=probe\nchr1\t0\t100\nchr1\t10\t20\tfeat\t5\t+\n"
BED_BAD = b"chr1\t0\t100\nchr1\tzz\t20\n"
GFF3_OK = (
    b"##gff-version 3\n"
    b"chr1\tsrc\tgene\t1\t100\t.\t+\t.\tID=g1;Name=gene 1\n"
    b"chr1\tsrc\tgene\t200\t300\t.\t-\t.\tID=g2\n"
)
GFF3_BAD = b"chr1\tsrc\tgene\t1\t100\t.\t+\t.\n"
# The ``##FASTA`` directive makes the GFF validator stop its line loop early and
# hand the very same stream to the FASTA validator, which is the closest thing
# this code has to a validator that stops before EOF.
GFF3_EMBEDDED_FASTA = (
    b"##gff-version 3\n"
    b"chr1\tsrc\tgene\t1\t100\t.\t+\t.\tID=g1\n"
    b"##FASTA\n"
    b">chr1\nACGTACGTACGTACGT\n"
)
GTF_OK = b'chr1\tsrc\texon\t1\t100\t.\t+\t.\tgene_id "g"; transcript_id "t";\n'


def _storage(tmp_path, monkeypatch) -> UploadStorage:
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    return UploadStorage(tmp_path / "uploads")


def _fasta(size: int = 1024 * 1024, seed: int = 11) -> bytes:
    """Deterministic FASTA-like payload, bounded for CI (default 1 MiB)."""
    bases = random.Random(seed).randbytes(size).translate(_ACGT)
    lines = b"\n".join(
        bases[offset:offset + 60] for offset in range(0, len(bases), 60)
    )
    return b">chr1 fused-digest fixture\n" + lines + b"\n"


class _ExpandedIO:
    """Opens and bytes observed on any path named ``*.decompressed``.

    ``counter[0]`` stays the read-byte count so the older assertions in this
    file keep reading naturally.
    """

    def __init__(self) -> None:
        self.read_bytes = 0
        self.read_opens = 0
        self.write_bytes = 0
        self.write_opens = 0

    def __getitem__(self, index: int) -> int:
        return (self.read_bytes, self.read_opens)[index]


@contextmanager
def _count_expanded_reads():
    """Count reads/writes of any path named ``*.decompressed``.

    The production code reaches that path through both ``builtins.open``
    (``_validate_path``, the BGZF header probe) and ``Path.open`` (the expansion
    write), so both entry points are wrapped.  The proxy is otherwise
    transparent and only counts the payload path itself.
    """
    counter = _ExpandedIO()
    real_open = builtins.open
    real_path_open = Path.open

    def is_expanded(file) -> bool:
        try:
            return os.fspath(file).endswith(".decompressed")
        except TypeError:
            return False

    def reading(mode: str) -> bool:
        return "r" in mode or "+" in mode

    def counting(handle, *, writing: bool):
        if writing:
            counter.write_opens += 1
        else:
            counter.read_opens += 1

        class CountingHandle:
            def read(self, *args):
                data = handle.read(*args)
                if not writing:
                    counter.read_bytes += len(data)
                return data

            def readline(self, *args):
                data = handle.readline(*args)
                if not writing:
                    counter.read_bytes += len(data)
                return data

            def readinto(self, buffer):
                count = handle.readinto(buffer)
                if count and not writing:
                    counter.read_bytes += count
                return count

            def write(self, data):
                written = handle.write(data)
                if writing:
                    counter.write_bytes += len(data)
                return written

            def __enter__(self):
                handle.__enter__()
                return self

            def __exit__(self, *exc_info):
                return handle.__exit__(*exc_info)

            def __getattr__(self, name):
                return getattr(handle, name)

        return CountingHandle()

    def patched_open(file, mode="r", *args, **kwargs):
        handle = real_open(file, mode, *args, **kwargs)
        return counting(handle, writing=not reading(mode)) if is_expanded(file) else handle

    def patched_path_open(self, mode="r", *args, **kwargs):
        handle = real_path_open(self, mode, *args, **kwargs)
        return counting(handle, writing=not reading(mode)) if is_expanded(self) else handle

    builtins.open = patched_open
    Path.open = patched_path_open
    try:
        yield counter
    finally:
        builtins.open = real_open
        Path.open = real_path_open


@contextmanager
def _forbid_reopening_expanded():
    """Record every ``_validate_path`` call so the test can inspect the paths."""
    opened: list[str] = []
    real_validate_path = uploads._validate_path

    def spy(path, *args, **kwargs):
        opened.append(os.fspath(path))
        return real_validate_path(path, *args, **kwargs)

    uploads._validate_path = spy
    try:
        yield opened
    finally:
        uploads._validate_path = real_validate_path


def _run_upload(
    storage: UploadStorage,
    filename: str,
    packed: bytes,
    via: str,
    format_hint: str | None = "fasta",
):
    if via == "save_stream":
        return storage.save_stream(filename, BytesIO(packed), "application/gzip", format_hint)
    upload = storage.init_upload(filename, len(packed), "application/gzip", format_hint)
    storage.write_chunk(upload["upload_id"], 0, packed)
    return storage.complete_upload(upload["upload_id"])


def _assert_no_residue(storage: UploadStorage) -> None:
    residue = sorted(str(path) for path in storage.tmp_dir.rglob("*"))
    residue += sorted(str(path) for path in storage.uploads_dir.rglob("*"))
    assert residue == [], residue


def _assert_no_tmp_residue(storage: UploadStorage) -> None:
    assert sorted(str(path) for path in storage.tmp_dir.rglob("*")) == []


# ---------------------------------------------------------------------------
# 1. canonical identity and content-addressed dedupe
# ---------------------------------------------------------------------------
def test_gzip_fasta_file_hash_is_independent_sha256_and_dedupes(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    plain = _fasta()
    packed = gzip.compress(plain, compresslevel=1)
    expected = hashlib.sha256(plain).hexdigest()

    first = storage.save_stream(
        "genome.fasta.gz", BytesIO(packed), "application/gzip", "fasta"
    )

    assert first["file_hash"] == expected
    assert first["file_size"] == len(plain)
    assert first["compressed_file_size"] == len(packed)
    assert first["raw_file_hash"] == hashlib.sha256(packed).hexdigest()
    assert first["bgzf"] is not True
    assert first["created_directory"] is True
    store_dir = storage.uploads_dir / expected[:2] / expected
    stored = store_dir / "genome.fasta"
    assert Path(first["stored_path"]) == stored
    assert stored.read_bytes() == plain
    assert storage.get_path(expected) == stored

    # Identical transport bytes are content-addressed to the same canonical
    # payload and directory: dedupe semantics are unchanged.
    second = storage.save_stream(
        "genome.fasta.gz", BytesIO(packed), "application/gzip", "fasta"
    )
    assert second["file_hash"] == first["file_hash"]
    assert Path(second["stored_path"]) == stored
    assert second["created_directory"] is False
    assert stored.read_bytes() == plain


# ---------------------------------------------------------------------------
# 2. the fused digest: no second full read, but the same value
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("via", ["save_stream", "chunked"])
def test_expanded_digest_is_fused_and_payload_is_read_once(
    tmp_path, monkeypatch, via
):
    storage = _storage(tmp_path, monkeypatch)
    plain = _fasta()
    packed = gzip.compress(plain, compresslevel=1)
    expected = hashlib.sha256(plain).hexdigest()

    sha_calls: list[str] = []
    real_sha256_file = uploads._sha256_file

    def spy(file, *args, **kwargs):
        sha_calls.append(str(getattr(file, "name", "")))
        return real_sha256_file(file, *args, **kwargs)

    monkeypatch.setattr(uploads, "_sha256_file", spy)

    with _count_expanded_reads() as expanded_io:
        result = _run_upload(storage, "genome.fasta.gz", packed, via)

    # The removed second pass: the expanded payload must never be re-read by
    # the old whole-file helper.
    assert sha_calls == []
    # ...while the fused digest is still the canonical identity of the exact
    # uncompressed bytes that were stored.
    assert result["file_hash"] == expected
    stored = Path(result["stored_path"])
    assert stored.read_bytes() == plain
    assert stored == storage.uploads_dir / expected[:2] / expected / "genome.fasta"

    # The expansion writes the payload exactly once and nothing reads it back:
    # the only surviving read is the 18-byte BGZF header probe in
    # ``_is_bgzf_path`` (the pre-change code read one whole extra payload here).
    assert expanded_io.write_opens == 1
    assert expanded_io.write_bytes == len(plain)
    assert expanded_io.read_opens == 1
    assert expanded_io.read_bytes == 18
    assert expanded_io.read_bytes < 0.001 * len(plain)


# ---------------------------------------------------------------------------
# 3. fused validation: same result dict, zero extra pass over the payload
# ---------------------------------------------------------------------------
#: ``(upload filename, format hint, plain payload)`` per validated format.
#: ``None`` as the hint covers the "no format claim" branch, where validation
#: consumes *no* bytes and only the drain in ``finish()`` completes the file.
_FORMAT_CASES = [
    ("genome.fasta.gz", "fasta", "fasta"),
    ("genome.fa.gz", None, "fasta"),
    ("features.bed.gz", "bed", "bed"),
    ("genes.gff3.gz", "gff3", "gff3"),
    ("genes.gff.gz", "gff", "gff3"),
    ("refseq.gtf.gz", "gtf", "gtf"),
    ("embedded.gff3.gz", "gff3", "gff3-embedded"),
    ("blob.gz", None, None),
]
_PAYLOADS = {
    "fasta": _fasta(size=256 * 1024),
    "bed": BED_OK,
    "gff3": GFF3_OK,
    "gff": GFF3_OK,
    "gtf": GTF_OK,
    "gff3-embedded": GFF3_EMBEDDED_FASTA,
    None: b"not a biological format at all, just bytes\n" * 4,
}


@pytest.mark.parametrize("via", ["save_stream", "chunked"])
@pytest.mark.parametrize("filename,format_hint,key", _FORMAT_CASES)
def test_fused_validation_matches_the_two_pass_reference(
    tmp_path, monkeypatch, via, filename, format_hint, key
):
    """The returned validation dict is what ``_validate_path`` would return."""
    storage = _storage(tmp_path, monkeypatch)
    plain = _PAYLOADS[key]
    packed = gzip.compress(plain, compresslevel=1)

    # Reference: exactly what the pre-change code did -- expand, then validate
    # the finished payload with the stored (gzip-suffix-free) filename.
    stored_filename = uploads._sanitize_filename(
        uploads._without_gzip_suffix(filename)
    )
    reference = uploads._validate_plain_claimed_stream(
        BytesIO(plain), stored_filename, None, format_hint
    )

    with _forbid_reopening_expanded() as reopened:
        with _count_expanded_reads() as expanded_io:
            result = _run_upload(storage, filename, packed, via, format_hint)

    # The production path never re-validates through the expanded file ...
    assert [path for path in reopened if path.endswith(".decompressed")] == []
    # ... and never re-reads it either (18 B = the BGZF header probe only).
    assert expanded_io.write_opens == 1
    assert expanded_io.read_bytes == 18

    assert result["file_hash"] == hashlib.sha256(plain).hexdigest()
    assert result["detected_format"] == reference["format"]
    assert result["file_size"] == len(plain)
    assert result["filename"] == stored_filename
    assert result["compressed"] is True
    assert result["bgzf"] is not True
    stored = Path(result["stored_path"])
    assert stored.read_bytes() == plain
    _assert_no_tmp_residue(storage)


def test_fused_validation_dict_and_digest_are_identical_on_disk(
    tmp_path, monkeypatch
):
    """``_materialize_validated_payload`` returns the reference dict and bytes."""
    plain = _fasta(size=512 * 1024)
    packed = gzip.compress(plain, compresslevel=1)
    raw = tmp_path / "upload.gz"
    raw.write_bytes(packed)

    materialized = uploads._materialize_validated_payload(
        raw, "genome.fasta.gz", "application/gzip", "fasta"
    )

    assert materialized.compressed is True
    assert materialized.stored_filename == "genome.fasta"
    assert materialized.payload_size == len(plain)
    assert materialized.expanded_digest == hashlib.sha256(plain).hexdigest()
    assert materialized.validation == {"format": "fasta", "records": 1}
    assert materialized.validation == uploads._validate_plain_claimed_stream(
        BytesIO(plain), "genome.fasta", None, "fasta"
    )
    assert materialized.payload_path.name.endswith(".decompressed")
    assert materialized.payload_path.read_bytes() == plain
    assert list(tmp_path.glob("*.decompressed")) == [materialized.payload_path]


def test_a_validator_that_consumes_nothing_still_stores_the_whole_payload(
    tmp_path, monkeypatch
):
    """``{"format": None}`` reads zero bytes; ``finish()`` must drain the rest."""
    storage = _storage(tmp_path, monkeypatch)
    plain = _fasta(size=256 * 1024)
    packed = gzip.compress(plain, compresslevel=1)

    result = storage.save_stream("payload.bin.gz", BytesIO(packed), "application/gzip", None)

    assert result["detected_format"] is None
    assert result["file_hash"] == hashlib.sha256(plain).hexdigest()
    assert result["file_size"] == len(plain)
    assert Path(result["stored_path"]).read_bytes() == plain


def test_materialize_payload_keeps_its_five_tuple_contract(tmp_path):
    """The no-validation form stays a 5-tuple and never runs a validator."""
    plain = b">chr1\nACGTX\n"  # invalid on purpose: no validation may happen here
    raw = tmp_path / "upload.gz"
    raw.write_bytes(gzip.compress(plain, compresslevel=1))

    materialized = uploads._materialize_payload(raw, "genome.fasta.gz", "application/gzip")

    assert len(materialized) == 5
    payload_path, stored_filename, compressed, payload_size, digest = materialized
    assert (compressed, stored_filename, payload_size) == (True, "genome.fasta", len(plain))
    assert digest == hashlib.sha256(plain).hexdigest()
    assert payload_path.read_bytes() == plain
    # The validated form of the very same bytes still rejects the content.
    with pytest.raises(ValidationError, match="invalid nucleotide"):
        uploads._materialize_validated_payload(raw, "genome.fasta.gz", "application/gzip", "fasta")


def test_expanded_payload_stream_is_forward_only(tmp_path):
    """A backward seek would silently re-expand; it must fail loudly instead."""
    plain = _fasta(size=64 * 1024)
    raw = tmp_path / "upload.gz"
    raw.write_bytes(gzip.compress(plain, compresslevel=1))
    target = tmp_path / "out.decompressed"

    with gzip.open(raw, "rb") as source, target.open("wb") as handle:
        stream = uploads._ExpandedPayloadStream(
            source,
            handle,
            digest=hashlib.sha256(),
            max_expanded_size=None,
            compressed_size=raw.stat().st_size,
            max_compression_ratio=None,
        )
        assert stream.readable() and not stream.seekable() and not stream.writable()
        assert stream.tell() == 0
        head = stream.read(10)
        assert head == plain[:10]
        assert stream.tell() == 10
        with pytest.raises(OSError):
            stream.seek(0)
        size, digest = stream.finish()

    assert size == len(plain)
    assert digest == hashlib.sha256(plain).hexdigest()
    assert target.read_bytes() == plain


# ---------------------------------------------------------------------------
# 4. existing guards survive the fusion: clean failure, no orphan payload
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("via", ["save_stream", "chunked"])
def test_corrupt_gzip_fails_with_the_same_error_and_no_orphan(
    tmp_path, monkeypatch, via
):
    storage = _storage(tmp_path, monkeypatch)
    packed = gzip.compress(_fasta(), compresslevel=1)
    corrupt = packed[: len(packed) // 2]

    with pytest.raises(
        ValidationError,
        match="Invalid gzip biological upload: the compressed stream is unreadable.",
    ):
        _run_upload(storage, "broken.fasta.gz", corrupt, via)

    _assert_no_residue(storage)
    assert list(storage.uploads_dir.rglob("*.decompressed")) == []
    assert list(storage.tmp_dir.rglob("*.decompressed")) == []


@pytest.mark.parametrize("via", ["save_stream", "chunked"])
def test_expansion_budget_rejection_still_cleans_up(tmp_path, monkeypatch, via):
    monkeypatch.setenv("PRIMER_MAX_PARSE_SIZE", "1024")
    monkeypatch.setenv("PRIMER_MAX_EXPANDED_SIZE", "4096")
    monkeypatch.setenv("PRIMER_MAX_COMPRESSION_RATIO", "1000")
    storage = _storage(tmp_path, monkeypatch)
    plain = b">chr1\n" + b"ACGT" * 4000 + b"\n"
    packed = gzip.compress(plain)

    with pytest.raises(FileTooLargeError):
        _run_upload(storage, "bomb.fasta.gz", packed, via)

    _assert_no_residue(storage)
    assert list(storage.uploads_dir.rglob("*.decompressed")) == []
    assert list(storage.tmp_dir.rglob("*.decompressed")) == []


@pytest.mark.parametrize("via", ["save_stream", "chunked"])
@pytest.mark.parametrize(
    "stored_filename,format_hint,plain",
    [
        ("probe.fasta", "fasta", b""),
        ("probe.fasta", "fasta", b">chr1 only a header\n"),
        ("probe.fasta", "fasta", b">chr1 a\n>chr2 b\nACGT\n"),
        ("probe.fasta", "fasta", b">chr1 a\nACGTX\n"),
        ("probe.fasta", "fasta", b"ACGT\n>chr1 a\nACGT\n"),
        ("probe.bed", "bed", BED_BAD),
        ("probe.bed", "bed", b"\n\n"),
        ("probe.gff3", "gff3", GFF3_BAD),
        ("probe.gtf", "gtf", b'chr1\tsrc\texon\t1\t100\t.\t+\t.\tgene_id g; transcript_id\n'),
        (
            "probe.gff3",
            "gff3",
            b"##gff-version 3\nchr1\tsrc\tgene\t1\t100\t.\t+\t.\tID=g1\n"
            b"##FASTA\n>chr1\nACGT?!?\n",
        ),
    ],
)
def test_invalid_expanded_content_raises_the_two_pass_error_and_cleans_up(
    tmp_path, monkeypatch, via, stored_filename, format_hint, plain
):
    """Same message as validating the finished payload, and nothing left over."""
    storage = _storage(tmp_path, monkeypatch)
    packed = gzip.compress(plain, compresslevel=1)

    with pytest.raises(ValidationError) as fused:
        _run_upload(storage, f"{stored_filename}.gz", packed, via, format_hint)

    with pytest.raises(ValidationError) as expected:
        uploads._validate_plain_claimed_stream(
            BytesIO(plain), stored_filename, None, format_hint
        )

    assert str(fused.value) == str(expected.value)

    _assert_no_residue(storage)
    assert list(storage.uploads_dir.rglob("*.decompressed")) == []
    assert list(storage.tmp_dir.rglob("*.decompressed")) == []


@pytest.mark.parametrize("via", ["save_stream", "chunked"])
def test_truncated_gzip_still_wins_over_a_prefix_format_error(tmp_path, monkeypatch, via):
    """Expansion happened first before the fusion, so a bad tail still wins.

    Truncating this gzip one byte into the second record leaves a decompressed
    prefix whose final FASTA record has no sequence -- a format error the fused
    validator sees first.  The pre-change order (expand everything, then
    validate) reported the unreadable stream, so the fused path drains the
    remainder before letting a format error out and reports the same thing.
    """
    storage = _storage(tmp_path, monkeypatch)
    plain = (
        _fasta(size=60_000, seed=3)
        + b">chr2 second record\nACGTACGTACGTACGT\nACGTACGTACGTACGT\n"
    )
    packed = gzip.compress(plain, compresslevel=1)

    # Find the cut whose decompressed prefix is already invalid FASTA.
    import zlib

    cut = None
    for candidate in range(1, len(packed)):
        decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
        try:
            prefix = decompressor.decompress(packed[:candidate])
        except zlib.error:
            continue
        if not prefix:
            continue
        try:
            uploads._validate_plain_claimed_stream(
                BytesIO(prefix), "probe.fasta", None, "fasta"
            )
        except ValidationError:
            cut = candidate
            break
    assert cut is not None, "fixture must have an invalid-but-decompressible prefix"

    with pytest.raises(
        ValidationError,
        match="Invalid gzip biological upload: the compressed stream is unreadable.",
    ):
        _run_upload(storage, "probe.fasta.gz", packed[:cut], via, "fasta")

    _assert_no_residue(storage)
    assert list(storage.tmp_dir.rglob("*.decompressed")) == []


# ---------------------------------------------------------------------------
# 5. plain and in-place BGZF branches keep the raw-bytes digest
# ---------------------------------------------------------------------------
def test_plain_and_bgzf_identity_paths_are_unchanged(tmp_path, monkeypatch):
    from tests.test_p1_bgzf import _bgzf_bytes

    storage = _storage(tmp_path, monkeypatch)
    plain = _fasta(size=256 * 1024)

    plain_result = storage.save_stream(
        "genome.fa", BytesIO(plain), "text/plain", "fasta"
    )
    assert plain_result["file_hash"] == hashlib.sha256(plain).hexdigest()
    assert "compressed" not in plain_result
    assert Path(plain_result["stored_path"]).read_bytes() == plain
    assert plain_result["filename"] == "genome.fa"

    packed = _bgzf_bytes(plain)
    bgzf_result = storage.save_stream(
        "genome.fa.bgz", BytesIO(packed), "application/gzip", "fasta"
    )
    # A genuine BGZF member stays compressed and is identified by the digest of
    # the stored (compressed) bytes, exactly as before.
    assert bgzf_result["bgzf"] is True
    assert bgzf_result["filename"] == "genome.fa.bgz"
    assert bgzf_result["file_hash"] == hashlib.sha256(packed).hexdigest()
    assert bgzf_result["raw_file_hash"] == hashlib.sha256(packed).hexdigest()
    assert bgzf_result["file_size"] == len(plain)
    assert Path(bgzf_result["stored_path"]).read_bytes() == packed
    _assert_no_tmp_residue(storage)
    assert list(storage.uploads_dir.rglob("*.decompressed")) == []


# ---------------------------------------------------------------------------
# 6. single-pass chunked gzip: the concatenated "final" staging copy is gone
# ---------------------------------------------------------------------------
@contextmanager
def _record_final_staging():
    """Record opens/bytes of the exact staging path named ``final``."""
    events = {"write_opens": 0, "read_opens": 0, "write_bytes": 0}
    real_open = builtins.open
    real_path_open = Path.open

    def is_final(file) -> bool:
        try:
            return os.path.basename(os.fspath(file)) == "final"
        except TypeError:
            return False

    def wrap(handle, mode: str):
        writing = "w" in mode or "a" in mode or "x" in mode
        if writing:
            events["write_opens"] += 1
        else:
            events["read_opens"] += 1

        class TrackingHandle:
            def write(self, data):
                written = handle.write(data)
                if writing:
                    events["write_bytes"] += len(data)
                return written

            def __getattr__(self, name):
                return getattr(handle, name)

            def __enter__(self):
                handle.__enter__()
                return self

            def __exit__(self, *exc_info):
                return handle.__exit__(*exc_info)

        return TrackingHandle()

    def patched_open(file, mode="r", *args, **kwargs):
        handle = real_open(file, mode, *args, **kwargs)
        return wrap(handle, mode) if is_final(file) else handle

    def patched_path_open(self, mode="r", *args, **kwargs):
        handle = real_path_open(self, mode, *args, **kwargs)
        return wrap(handle, mode) if is_final(self) else handle

    builtins.open = patched_open
    Path.open = patched_path_open
    try:
        yield events
    finally:
        builtins.open = real_open
        Path.open = real_path_open


@pytest.mark.parametrize("with_expected_hash", [False, True])
def test_chunked_gzip_never_creates_the_concatenated_staging_file(
    tmp_path, monkeypatch, with_expected_hash
):
    """The decompressor reads the staged chunks in order; no ``final`` copy exists."""
    storage = _storage(tmp_path, monkeypatch)
    plain = _fasta(size=256 * 1024)
    packed = gzip.compress(plain, compresslevel=1)
    upload = storage.init_upload("genome.fasta.gz", len(packed), "application/gzip", "fasta")
    storage.write_chunk(upload["upload_id"], 0, packed)

    with _record_final_staging() as staging:
        if with_expected_hash:
            result = storage.complete_upload(
                upload["upload_id"], expected_sha256=hashlib.sha256(packed).hexdigest()
            )
        else:
            result = storage.complete_upload(upload["upload_id"])

    assert staging == {"write_opens": 0, "read_opens": 0, "write_bytes": 0}
    assert result["file_hash"] == hashlib.sha256(plain).hexdigest()
    assert result["compressed"] is True and result["bgzf"] is not True
    assert Path(result["stored_path"]).read_bytes() == plain
    assert list(storage.tmp_dir.rglob("*")) == []


def test_chunked_plain_and_bgzf_still_use_the_staging_copy(tmp_path, monkeypatch):
    """Only the expanded-gzip branch skips staging; plain/BGZF are in-place payloads."""
    from tests.test_p1_bgzf import _bgzf_bytes

    storage = _storage(tmp_path, monkeypatch)
    plain = _fasta(size=16 * 1024)
    plain_upload = storage.init_upload("genome.fasta", len(plain), "text/plain", "fasta")
    storage.write_chunk(plain_upload["upload_id"], 0, plain)
    with _record_final_staging() as staging:
        plain_result = storage.complete_upload(plain_upload["upload_id"])
    assert staging["write_opens"] == 1
    assert staging["write_bytes"] == len(plain)
    assert Path(plain_result["stored_path"]).read_bytes() == plain

    packed = _bgzf_bytes(plain)
    bgzf_upload = storage.init_upload("genome.fa.bgz", len(packed), "application/gzip", "fasta")
    storage.write_chunk(bgzf_upload["upload_id"], 0, packed)
    with _record_final_staging() as staging:
        bgzf_result = storage.complete_upload(bgzf_upload["upload_id"])
    assert staging["write_opens"] == 1
    assert staging["write_bytes"] == len(packed)
    assert bgzf_result["bgzf"] is True
    assert Path(bgzf_result["stored_path"]).read_bytes() == packed


def test_chunked_compressed_hash_mismatch_precedes_decompression_errors(tmp_path, monkeypatch):
    """The client digest is still checked before the stream is expanded."""
    from primer3.web.errors import AppError

    storage = _storage(tmp_path, monkeypatch)
    corrupt = gzip.compress(_fasta(), compresslevel=1)
    corrupt = corrupt[: len(corrupt) // 2]
    upload = storage.init_upload("broken.fasta.gz", len(corrupt), "application/gzip", "fasta")
    storage.write_chunk(upload["upload_id"], 0, corrupt)

    with pytest.raises(AppError) as mismatch:
        storage.complete_upload(upload["upload_id"], expected_sha256="0" * 64)
    assert mismatch.value.error_code == "upload_hash_mismatch"
    _assert_no_residue(storage)


def test_chunked_compressed_hash_accepts_upper_case_digest(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    plain = _fasta(size=128 * 1024)
    packed = gzip.compress(plain, compresslevel=1)
    upload = storage.init_upload("genome.fasta.gz", len(packed), "application/gzip", "fasta")
    storage.write_chunk(upload["upload_id"], 0, packed)

    result = storage.complete_upload(
        upload["upload_id"], expected_sha256=hashlib.sha256(packed).hexdigest().upper()
    )
    assert result["file_hash"] == hashlib.sha256(plain).hexdigest()
    assert Path(result["stored_path"]).read_bytes() == plain


# ---------------------------------------------------------------------------
# 7. mid-stream zlib corruption is a validation error, not a 500
# ---------------------------------------------------------------------------
def _mid_stream_corrupt_gzip(plain: bytes) -> bytes:
    packed = bytearray(gzip.compress(plain, compresslevel=1))
    # Keep the gzip header/footer plausible and corrupt the deflate body, which
    # surfaces as ``zlib.error`` during decompression rather than a header error.
    for offset in (20, 40, 60):
        if offset < len(packed):
            packed[offset] ^= 0xFF
    return bytes(packed)


@pytest.mark.parametrize("via", ["save_stream", "chunked"])
def test_mid_stream_zlib_corruption_is_a_validation_error_and_cleans_up(
    tmp_path, monkeypatch, via
):
    storage = _storage(tmp_path, monkeypatch)
    packed = _mid_stream_corrupt_gzip(_fasta(size=64 * 1024))

    with pytest.raises(
        ValidationError,
        match="Invalid gzip biological upload: the compressed stream is unreadable.",
    ):
        _run_upload(storage, "corrupt-body.fasta.gz", packed, via)

    _assert_no_residue(storage)


def test_validate_stream_mid_stream_corruption_is_a_validation_error(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    packed = _mid_stream_corrupt_gzip(_fasta(size=64 * 1024))

    with pytest.raises(
        ValidationError,
        match="Invalid gzip biological upload: the compressed stream is unreadable.",
    ):
        storage.validate_stream(BytesIO(packed), "corrupt-body.fasta.gz", "application/gzip", "fasta")


# ---------------------------------------------------------------------------
# 8. gzip damage fuzz: every corrupt form is a 4xx validation error, no residue
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("via", ["save_stream", "chunked"])
def test_gzip_crc_corruption_is_a_validation_error_and_cleans_up(tmp_path, monkeypatch, via):
    storage = _storage(tmp_path, monkeypatch)
    packed = bytearray(gzip.compress(_fasta(size=32 * 1024), compresslevel=1))
    # The 8-byte trailer is the CRC32 + ISIZE; flipping it passes deflate but
    # must fail the gzip check, which used to be outside the caught tuple too.
    packed[-8] ^= 0xFF
    with pytest.raises(
        ValidationError,
        match="Invalid gzip biological upload: the compressed stream is unreadable.",
    ):
        _run_upload(storage, "bad-crc.fasta.gz", bytes(packed), via)
    _assert_no_residue(storage)


@pytest.mark.parametrize("via", ["save_stream", "chunked"])
@pytest.mark.parametrize("length", [10, 18, 25, 64, 400])
def test_truncated_gzip_at_many_offsets_is_always_a_validation_error(tmp_path, monkeypatch, via, length):
    storage = _storage(tmp_path, monkeypatch)
    plain = _fasta(size=64 * 1024)
    packed = gzip.compress(plain, compresslevel=1)
    truncated = packed[:length]
    with pytest.raises((ValidationError, FileTooLargeError)):
        _run_upload(storage, "truncated.fasta.gz", truncated, via)
    _assert_no_residue(storage)


@pytest.mark.parametrize("via", ["save_stream", "chunked"])
@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_random_body_bit_flips_never_escape_as_an_uncaught_exception(tmp_path, monkeypatch, via, seed):
    storage = _storage(tmp_path, monkeypatch)
    plain = _fasta(size=128 * 1024)
    packed = bytearray(gzip.compress(plain, compresslevel=1))
    rng = random.Random(seed)
    for _ in range(4):
        packed[rng.randrange(12, len(packed) - 8)] ^= 1 << rng.randrange(8)
    try:
        result = _run_upload(storage, f"fuzz-{seed}.fasta.gz", bytes(packed), via)
    except (ValidationError, FileTooLargeError):
        _assert_no_residue(storage)
    else:
        # A flip that happens to keep a valid member (e.g. in padding) must
        # still store exactly the expanded bytes it hashed.
        assert Path(result["stored_path"]).read_bytes() == gzip.decompress(bytes(packed))


# ---------------------------------------------------------------------------
# 9. multi-member / trailing-data gzip parity between the two staging paths
# ---------------------------------------------------------------------------
def _multi_member_gzip(plain: bytes) -> bytes:
    split = len(plain) // 3
    return (
        gzip.compress(plain[:split], compresslevel=1)
        + gzip.compress(plain[split:2 * split], compresslevel=1)
        + gzip.compress(plain[2 * split:], compresslevel=1)
    )


@pytest.mark.parametrize("via", ["save_stream", "chunked"])
def test_multi_member_gzip_expands_all_members_identically(tmp_path, monkeypatch, via):
    storage = _storage(tmp_path, monkeypatch)
    plain = _fasta(size=96 * 1024)
    packed = _multi_member_gzip(plain)
    result = _run_upload(storage, "multi-member.fasta.gz", packed, via)
    assert result["file_hash"] == hashlib.sha256(plain).hexdigest()
    assert result["file_size"] == len(plain)
    assert Path(result["stored_path"]).read_bytes() == plain


def test_multi_member_gzip_with_compressed_hash_matches_stream_path(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    plain = _fasta(size=64 * 1024)
    packed = _multi_member_gzip(plain)
    stream_result = storage.save_stream("multi.fasta.gz", BytesIO(packed), "application/gzip", "fasta")

    upload = storage.init_upload("multi.fasta.gz", len(packed), "application/gzip", "fasta")
    storage.write_chunk(upload["upload_id"], 0, packed)
    chunked_result = storage.complete_upload(
        upload["upload_id"], expected_sha256=hashlib.sha256(packed).hexdigest()
    )
    assert chunked_result["file_hash"] == stream_result["file_hash"] == hashlib.sha256(plain).hexdigest()
    assert chunked_result["file_size"] == stream_result["file_size"] == len(plain)


@pytest.mark.parametrize("via", ["save_stream", "chunked"])
def test_trailing_garbage_after_a_gzip_member_is_rejected_consistently(tmp_path, monkeypatch, via):
    storage = _storage(tmp_path, monkeypatch)
    packed = gzip.compress(_fasta(size=32 * 1024), compresslevel=1) + b"GARBAGE-NOT-GZIP"
    with pytest.raises(
        ValidationError,
        match="Invalid gzip biological upload: the compressed stream is unreadable.",
    ):
        _run_upload(storage, "trailing-garbage.fasta.gz", packed, via)
    _assert_no_residue(storage)


@pytest.mark.parametrize("via", ["save_stream", "chunked"])
def test_zero_padding_after_a_gzip_member_is_accepted_identically(tmp_path, monkeypatch, via):
    storage = _storage(tmp_path, monkeypatch)
    plain = _fasta(size=32 * 1024)
    packed = gzip.compress(plain, compresslevel=1) + b"\x00" * 64
    result = _run_upload(storage, "zero-padding.fasta.gz", packed, via)
    assert result["file_hash"] == hashlib.sha256(plain).hexdigest()
    assert Path(result["stored_path"]).read_bytes() == plain


# ---------------------------------------------------------------------------
# 10. cross-device atomic replace (custom tmp_dir on another mount)
# ---------------------------------------------------------------------------
def _cross_device_pair(tmp_path) -> tuple[Path, Path, Path] | None:
    shm = Path("/dev/shm")
    if not shm.is_dir() or not os.access(shm, os.W_OK):
        return None
    source_dir = Path(tempfile.mkdtemp(prefix="xdev-src-", dir=shm))
    source = source_dir / "payload.bin"
    source.write_bytes(b"new payload")
    destination_dir = tmp_path / "store"
    destination_dir.mkdir()
    destination = destination_dir / "genome.fasta"
    destination.write_bytes(b"old payload")
    try:
        if source.stat().st_dev == destination_dir.stat().st_dev:
            return None
    except OSError:
        return None
    return source, destination, source_dir


def test_replace_file_atomically_handles_a_cross_device_source(tmp_path):
    pair = _cross_device_pair(tmp_path)
    if pair is None:
        pytest.skip("no writable cross-device mount available")
    source, destination, source_dir = pair
    try:
        uploads._replace_file_atomically(source, destination)
        assert destination.read_bytes() == b"new payload"
        assert not source.exists()
        assert list(destination.parent.glob(".*.tmp")) == []
    finally:
        shutil.rmtree(source_dir, ignore_errors=True)


def test_cross_device_replace_cleans_the_staged_temp_file_on_failure(tmp_path, monkeypatch):
    pair = _cross_device_pair(tmp_path)
    if pair is None:
        pytest.skip("no writable cross-device mount available")
    source, destination, source_dir = pair
    try:
        def failing_copy(*_args, **_kwargs):
            raise OSError("disk full while staging")

        monkeypatch.setattr(uploads.shutil, "copyfileobj", failing_copy)
        with pytest.raises(OSError):
            uploads._replace_file_atomically(source, destination)
        # The live destination never disappears, and no staged temp file leaks.
        assert destination.read_bytes() == b"old payload"
        assert source.exists()
        assert list(destination.parent.glob(".*.tmp")) == []
    finally:
        shutil.rmtree(source_dir, ignore_errors=True)
