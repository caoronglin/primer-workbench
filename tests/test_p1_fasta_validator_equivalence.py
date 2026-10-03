"""P1 regression evidence for large FASTA uploads.

Three confirmed defects are covered here:

* **V2-7 (validator throughput).** ``_validate_fasta_stream`` was a per-byte
  Python loop measured at ~9.9 MiB/s, so ``POST /api/v1/uploads/{id}/complete``
  for a 4.09 GiB genome spent ~440 s validating and the UI reported a failed
  upload.  ``legacy_validate_fasta_stream`` below is the pre-fix byte loop kept
  verbatim (``git show HEAD:primer3/web/storage/uploads.py``) as the oracle for
  the differential test: the new implementation must be observationally
  identical (same return value, or the same exception type and message).
* **Chunk-body disconnect.** A client abort mid-chunk raised
  ``starlette.requests.ClientDisconnect`` out of ``upload_chunk`` and became an
  ASGI 500 with an ERROR traceback; the partial ``.chunk-request-*.part`` file
  was left behind.
* **V2-8 (digest case).** The final ``complete_upload`` digest comparison was
  case-sensitive while every chunk-level comparison was not, so an upper-case
  client digest rejected an otherwise valid upload with
  ``upload_hash_mismatch``.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import random
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, BinaryIO

import pytest
from starlette.requests import ClientDisconnect

import primer3.web.storage.uploads as uploads_module
from primer3.web import create_app
from primer3.web.api.v1 import genome as genome_api
from primer3.web.errors import AppError, ValidationError
from primer3.web.repositories.upload_repository import UploadRepository
from primer3.web.storage.uploads import _FASTA_BASES, UploadStorage
from primer3.web.upload_limits import stage_request_limited

# ---------------------------------------------------------------------------
# Pre-fix oracle, copied verbatim from
# ``git show HEAD:primer3/web/storage/uploads.py`` (_validate_fasta_stream).
# ---------------------------------------------------------------------------


def legacy_validate_fasta_stream(stream: BinaryIO) -> dict[str, Any]:
    """Validate FASTA structure in bounded chunks without retaining sequences."""
    header_seen = False
    sequence_seen = False
    current_record_has_sequence = False
    records = 0
    state = "start"
    line_has_content = False
    line_number = 1

    def finish_line() -> None:
        nonlocal state, line_has_content, header_seen, sequence_seen, current_record_has_sequence, records
        if state == "header":
            if not line_has_content:
                raise ValidationError(
                    f"Invalid FASTA upload at line {line_number}: empty header."
                )
            header_seen = True
            current_record_has_sequence = False
            records += 1
        elif state == "sequence" and line_has_content:
            sequence_seen = True
            current_record_has_sequence = True
        state = "start"
        line_has_content = False

    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        if isinstance(chunk, str):
            chunk = chunk.encode("utf-8")
        for value in chunk:
            if state == "start":
                if value == 10:  # LF
                    line_number += 1
                    continue
                if value in (9, 13, 32):  # tolerate blank-line whitespace
                    continue
                if value == 62:  # >
                    if header_seen and not current_record_has_sequence:
                        raise ValidationError(
                            f"Invalid FASTA upload at line {line_number}: "
                            "the preceding record has no sequence data."
                        )
                    state = "header"
                    line_has_content = False
                    continue
                if value == 59:  # legacy FASTA comment
                    state = "comment"
                    continue
                if not header_seen:
                    raise ValidationError(
                        f"Invalid FASTA upload at line {line_number}: "
                        "sequence data appears before the first header."
                    )
                state = "sequence"
                upper = value - 32 if 97 <= value <= 122 else value
                if upper not in _FASTA_BASES:
                    bad = chr(value) if 32 <= value < 127 else f"byte 0x{value:02x}"
                    raise ValidationError(
                        f"Invalid FASTA upload at line {line_number}: "
                        f"invalid nucleotide character {bad!r}."
                    )
                line_has_content = True
            elif state == "comment":
                if value == 10:
                    state = "start"
                    line_number += 1
            elif state == "header":
                if value == 10:
                    finish_line()
                    line_number += 1
                elif value not in (9, 13, 32):
                    line_has_content = True
            else:  # sequence
                if value == 10:
                    finish_line()
                    line_number += 1
                elif value in (9, 13, 32):
                    continue
                else:
                    upper = value - 32 if 97 <= value <= 122 else value
                    if upper not in _FASTA_BASES:
                        bad = chr(value) if 32 <= value < 127 else f"byte 0x{value:02x}"
                        raise ValidationError(
                            f"Invalid FASTA upload at line {line_number}: "
                            f"invalid nucleotide character {bad!r}."
                        )
                    line_has_content = True

    if state in {"header", "sequence"}:
        finish_line()
    if not header_seen:
        raise ValidationError("Invalid FASTA upload: no FASTA header was found.")
    if not sequence_seen:
        raise ValidationError("Invalid FASTA upload: headers contain no sequence data.")
    if not current_record_has_sequence:
        raise ValidationError("Invalid FASTA upload: the final record has no sequence data.")
    return {"format": "fasta", "records": records}


# ---------------------------------------------------------------------------
# Differential harness
# ---------------------------------------------------------------------------


def _observe(validator, data: bytes) -> tuple[Any, ...]:
    """Return the observable outcome of one validator run."""
    try:
        return ("returned", validator(io.BytesIO(data)))
    except Exception as exc:  # noqa: BLE001 - the exception itself is the observation
        return ("raised", type(exc), str(exc))


@contextmanager
def _read_block(size: int):
    """Force the new validator's read block size (the oracle is byte-driven)."""
    original = uploads_module._FASTA_READ_SIZE
    uploads_module._FASTA_READ_SIZE = size
    try:
        yield
    finally:
        uploads_module._FASTA_READ_SIZE = original


def _assert_equivalent(data: bytes, block: int | None = None) -> None:
    if block is None:
        actual = _observe(uploads_module._validate_fasta_stream, data)
    else:
        with _read_block(block):
            actual = _observe(uploads_module._validate_fasta_stream, data)
    expected = _observe(legacy_validate_fasta_stream, data)
    assert actual == expected, (
        f"validator diverged for {data[:120]!r} (len={len(data)}, block={block}): "
        f"legacy={expected!r} new={actual!r}"
    )


# Directed corpus: every state-machine edge called out in the fix contract.
_DIRECTED_CASES: dict[str, bytes] = {
    "empty": b"",
    "single_lf": b"\n",
    "header_only_no_lf": b">",
    "empty_header": b">\n",
    "header_no_newline": b">chr1",
    "header_then_partial_sequence": b">chr1\nA",
    "minimal_valid": b">chr1\nA\n",
    "header_before_sequence": b"ACGT\n",
    "blank_before_header": b"\n>chr1\nA\n",
    "blank_sequence_line": b">chr1\n\nA\n",
    "two_records_second_empty": b">chr1\nA\n>chr2\n",
    "two_records_valid": b">chr1\nA\n>chr2\nC\n",
    "crlf": b">chr1\r\nACGT\r\n",
    "inline_tab_space_cr": b">chr1\nA\tC G\rT\n",
    "comment_only": b";note",
    "comment_only_lf": b";note\n",
    "comment_then_valid": b";note\n>chr1\nA\n",
    "comment_between_records": b">chr1\nA\n;note\n>chr2\nC\n",
    "comment_after_header": b">chr1\nA\n;note\nC\n",
    "semicolon_inside_sequence": b">chr1\nAC;GT\n",
    "nul_before_header": b"\x00\n",
    "nul_in_sequence": b">chr1\nA\x00\n",
    "nul_only": b"\x00",
    "invalid_x": b">chr1\nAX\n",
    "invalid_star": b">chr1\nA*\n",
    "invalid_pipe": b">chr1\nA|\n",
    "invalid_digit": b">chr1\nA1\n",
    "invalid_utf8_multibyte": b">chr1\nA\xe4\xbd\xa0\n",
    "invalid_gt_inside_sequence": b">chr1\nAC>GT\n",
    "mixed_case": b">chr1\nacgtNryswkmbdhv-.\n",
    "whitespace_prefixed_header": b"  >chr1\n  ACGT  \n",
    "blank_whitespace_lines": b"\t\r \n>chr1\nA\n",
    "header_with_inner_gt": b">a>b\nACGT\n",
    "spaces_inside_header": b">a b\tc\r\nACGT\n",
    "spaces_only_header": b">  \n>chr1\nA\n",
    "empty_header_then_valid": b"  >\n>chr1\nA\n",
    "whitespace_sequence_then_next_record": b">chr1\n   \n>chr2\nA\n",
    "unterminated_sequence_record": b">chr1\nACGT",
    "unterminated_second_record": b">chr1\nACGT\n>chr2",
    "second_record_header_only": b">chr1\nACGT\n>chr2\n",
    "unterminated_comment": b">chr1\nA\n;note",
    "crlf_two_records": b">chr1\nA\n>chr2\r\nC\r\n",
    "only_second_record_has_sequence": b">chr1\n>chr2\nC\n",
    "nul_after_header": b">chr1\n\x00\n",
    "comment_then_comment": b";a\n;b\n>chr1\nA\n",
    "sequence_then_comment_then_sequence": b">chr1\nA\n;c\nC\n",
}


@pytest.mark.parametrize("name", sorted(_DIRECTED_CASES))
@pytest.mark.parametrize("block", [1, 2, 3, 5, 7, 13, 64, 1024])
def test_directed_corpus_is_observationally_identical(name: str, block: int):
    _assert_equivalent(_DIRECTED_CASES[name], block)


def test_directed_corpus_with_default_block_size():
    for name, payload in _DIRECTED_CASES.items():
        _assert_equivalent(payload, None)


def test_random_fuzz_is_observationally_identical():
    rng = random.Random(20260926)
    alphabet = b"ACGTNacgtn \t\r>;.-X*|123\x00\xff"
    blocks = (1, 2, 3, 4, 5, 7, 11, 13, 17, 64, 1024)
    for _ in range(1500):
        data = bytes(rng.choice(alphabet) for _ in range(rng.randint(0, 60)))
        _assert_equivalent(data, rng.choice(blocks))


def test_structured_fuzz_is_observationally_identical():
    rng = random.Random(4242)

    def fragment() -> bytes:
        kind = rng.randint(0, 7)
        if kind == 0:
            return b">" + bytes(rng.choice(b"abcXYZ 12") for _ in range(rng.randint(0, 5))) + b"\n"
        if kind == 1:
            return bytes(rng.choice(b"ACGTNacgtn") for _ in range(rng.randint(0, 10))) + b"\n"
        if kind == 2:
            return bytes(rng.choice(b" \t\r") for _ in range(rng.randint(0, 3))) + b"\n"
        if kind == 3:
            return b";" + bytes(rng.choice(b"junkACGT") for _ in range(rng.randint(0, 5))) + b"\n"
        if kind == 4:
            return bytes(rng.choice(b"X*|123\x00\xff") for _ in range(rng.randint(0, 3)))
        if kind == 5:
            return b"\n"
        if kind == 6:
            return b">"
        return bytes(rng.choice(b"ACGTacgt") for _ in range(rng.randint(0, 20)))

    for _ in range(750):
        data = b"".join(fragment() for _ in range(rng.randint(1, 8)))
        _assert_equivalent(data, rng.choice((1, 3, 7, 13, 64)))


# ---------------------------------------------------------------------------
# Cross-block boundaries
# ---------------------------------------------------------------------------

_MIB = 1024 * 1024


def _boundary_layouts(size: int) -> dict[str, bytes]:
    """Place a run of ``size`` bytes so it straddles both block boundaries."""
    filler = b"A" * size
    return {
        "long_line": b">chr1\n" + filler + b"\nACGT\n",
        "header_after_long_line": b">chr1\n" + filler + b">chr2\nACGT\n",
        "comment_after_long_line": b">chr1\n" + filler + b"\n;note\nACGT\n",
        "blank_line_after_long_line": b">chr1\n" + filler + b"\n\t \nACGT\n",
        "unterminated_after_long_line": b">chr1\n" + filler + b"\nACGT",
        "invalid_after_long_line": b">chr1\n" + filler + b"\nX\n",
    }


def test_cross_block_boundaries_around_legacy_read_size():
    # The oracle reads 1 MiB at a time; the new validator must agree whenever a
    # line, record, comment, or error lands on that seam.
    for size in (_MIB - 1, _MIB, _MIB + 1):
        for data in _boundary_layouts(size).values():
            _assert_equivalent(data, None)


def test_cross_block_boundaries_around_default_read_size():
    size = uploads_module._FASTA_READ_SIZE + 3
    for data in _boundary_layouts(size).values():
        _assert_equivalent(data, None)


# ---------------------------------------------------------------------------
# Throughput
# ---------------------------------------------------------------------------


def _genome_like_payload(size: int) -> bytes:
    patterns = [b"ACGTN" * 12, b"acgtnryswkmbdhv-." * 4, b"GATTACA" * 8]
    lines = b"".join(p[:60] + b"\n" for p in patterns)
    header = b">chr1 synthetic genome-like record\n"
    repeats = max(1, size // len(lines))
    return header + lines * repeats


def test_new_validator_is_far_faster_than_legacy():
    """Relative (>=5x) plus absolute (>=150 MiB/s) throughput assertion.

    The absolute floor is the acceptance target for the P1 fix; the relative
    assertion is what keeps the test meaningful if the host changes.
    """
    payload = _genome_like_payload(32 * _MIB)

    start = time.perf_counter()
    legacy_result = legacy_validate_fasta_stream(io.BytesIO(payload))
    legacy_seconds = time.perf_counter() - start

    start = time.perf_counter()
    new_result = uploads_module._validate_fasta_stream(io.BytesIO(payload))
    new_seconds = time.perf_counter() - start

    assert legacy_result == new_result == {"format": "fasta", "records": 1}

    legacy_mib_s = len(payload) / legacy_seconds / _MIB
    new_mib_s = len(payload) / new_seconds / _MIB
    print(
        f"\nFASTA validator: legacy={legacy_mib_s:.1f} MiB/s "
        f"new={new_mib_s:.1f} MiB/s speedup={legacy_seconds / new_seconds:.1f}x"
    )
    assert new_seconds * 5 < legacy_seconds, (legacy_seconds, new_seconds)
    assert new_mib_s >= 150, new_mib_s


_REPO_ROOT = Path(__file__).resolve().parents[1]
_REAL_GENOME = next(
    iter(sorted((_REPO_ROOT / "primer-data").glob("uploads/*/*/Ntabacumvar_NtaSR1v1.0.fa"))),
    None,
)


@pytest.mark.skipif(_REAL_GENOME is None, reason="4.09 GiB tobacco genome is not staged")
def test_real_4gib_genome_validates_at_target_throughput():
    """Opt-in end-to-end timing on the real upload (``PRIMER_REAL_GENOME_TIMING=1``).

    Skipped by default so the gate does not re-read 4 GiB of a directory that is
    owned by the running service; run it explicitly to reproduce the report
    numbers.
    """
    if os.environ.get("PRIMER_REAL_GENOME_TIMING") != "1":
        pytest.skip("set PRIMER_REAL_GENOME_TIMING=1 to time the real 4 GiB genome")
    assert _REAL_GENOME is not None
    size = _REAL_GENOME.stat().st_size
    start = time.perf_counter()
    with _REAL_GENOME.open("rb") as stream:
        result = uploads_module._validate_fasta_stream(stream)
    seconds = time.perf_counter() - start
    mib_s = size / seconds / _MIB
    print(f"\nreal genome: {size / 2**30:.2f} GiB in {seconds:.2f}s = {mib_s:.1f} MiB/s {result}")
    assert result["format"] == "fasta" and result["records"] > 0
    assert mib_s >= 150, mib_s


# ---------------------------------------------------------------------------
# Client disconnect
# ---------------------------------------------------------------------------


class _DisconnectingRequest:
    """Minimal ASGI request whose body stream dies mid-chunk."""

    def __init__(self, chunks: list[bytes], declared: int | None = None, disconnect: bool = True):
        total = sum(len(chunk) for chunk in chunks)
        self.headers = {"content-length": str(total if declared is None else declared)}
        self._chunks = chunks
        self._disconnect = disconnect

    async def stream(self):
        for chunk in self._chunks:
            yield chunk
        if self._disconnect:
            raise ClientDisconnect()


def _storage(tmp_path: Path, monkeypatch) -> UploadStorage:
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    return UploadStorage(tmp_path / "uploads")


def _staged_parts(storage: UploadStorage) -> list[Path]:
    return sorted(storage.tmp_dir.glob(".chunk-request-*.part"))


async def test_stage_request_limited_cleans_up_on_client_disconnect(tmp_path):
    directory = tmp_path / "staging"
    request = _DisconnectingRequest([b">chr1\n", b"ACGT"])

    with pytest.raises(ClientDisconnect):
        await stage_request_limited(request, directory, 4096)

    assert list(directory.glob(".chunk-request-*.part")) == []


async def test_upload_chunk_endpoint_abandons_disconnected_chunk(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    repository = UploadRepository(storage)
    monkeypatch.setattr(genome_api, "get_upload_repository", lambda: repository)
    upload_id = storage.init_upload("reference.fa", 4096, None, "fasta")["upload_id"]
    meta_path = storage.tmp_dir / upload_id / "meta.json"
    before = json.loads(meta_path.read_text(encoding="utf-8"))

    response = await genome_api.upload_chunk(_DisconnectingRequest([b">chr1\n", b"ACGT"]), upload_id, 0, None)

    assert response.status_code == 499
    assert json.loads(meta_path.read_text(encoding="utf-8")) == before
    assert before["chunks"] == [] and before["received_bytes"] == 0
    assert _staged_parts(storage) == []
    assert not (storage.tmp_dir / upload_id / "chunk_000000").exists()

    # The upload must stay retryable: re-sending the same chunk index succeeds.
    class _Service:
        def write_upload_chunk_file(self, uid, index, staged_path, expected):
            return storage.write_chunk_file(uid, index, staged_path, expected)

    monkeypatch.setattr(genome_api, "get_genome_service", lambda: _Service())
    retry = await genome_api.upload_chunk(
        _DisconnectingRequest([b">chr1\n", b"ACGT"], disconnect=False), upload_id, 0, None
    )

    assert retry["chunks"] == [0]
    after = json.loads(meta_path.read_text(encoding="utf-8"))
    assert after["chunks"] == [0]
    assert after["received_bytes"] == len(b">chr1\nACGT")
    assert _staged_parts(storage) == []


async def test_asgi_layer_never_answers_500_on_chunk_disconnect(tmp_path, monkeypatch):
    """The whole Starlette/uvicorn stack must not turn a disconnect into a 500."""
    storage = _storage(tmp_path, monkeypatch)
    repository = UploadRepository(storage)
    monkeypatch.setattr(genome_api, "get_upload_repository", lambda: repository)
    upload_id = storage.init_upload("reference.fa", 4096, None, "fasta")["upload_id"]

    app = create_app()
    path = f"/api/v1/uploads/{upload_id}/chunks"
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"chunk_index=0",
        "root_path": "",
        "headers": [(b"host", b"testserver"), (b"content-length", b"6")],
        "client": ("127.0.0.1", 47000),
        "server": ("testserver", 80),
    }
    pending = [
        {"type": "http.request", "body": b">chr1\n", "more_body": True},
        {"type": "http.disconnect"},
    ]

    async def receive():
        if pending:
            return pending.pop(0)
        return {"type": "http.disconnect"}

    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    # A raised ClientDisconnect would escape here instead of producing messages.
    await asyncio.wait_for(app(scope, receive, send), timeout=30)

    statuses = [message["status"] for message in sent if message["type"] == "http.response.start"]
    assert statuses == [499]
    assert not (storage.tmp_dir / upload_id / "chunk_000000").exists()


# ---------------------------------------------------------------------------
# Final digest comparison
# ---------------------------------------------------------------------------

_PAYLOAD = b">chr1\nACGTACGTACGTACGT\n"


def _completed_upload(storage: UploadStorage, digest: str) -> dict[str, Any]:
    upload_id = storage.init_upload("reference.fa", len(_PAYLOAD), None, "fasta")["upload_id"]
    storage.write_chunk(upload_id, 0, _PAYLOAD)
    return storage.complete_upload(upload_id, expected_sha256=digest)


def test_complete_upload_digest_comparison_is_case_insensitive(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    digest = hashlib.sha256(_PAYLOAD).hexdigest()

    lowercase = _completed_upload(storage, digest)
    uppercase = _completed_upload(storage, digest.upper())

    assert uppercase["file_hash"] == lowercase["file_hash"] == hashlib.sha256(_PAYLOAD).hexdigest()
    assert uppercase["stored_path"] == lowercase["stored_path"]
    assert Path(uppercase["stored_path"]).read_bytes() == _PAYLOAD


def test_complete_upload_still_rejects_a_mismatched_digest(tmp_path, monkeypatch):
    storage = _storage(tmp_path, monkeypatch)
    upload_id = storage.init_upload("reference.fa", len(_PAYLOAD), None, "fasta")["upload_id"]
    storage.write_chunk(upload_id, 0, _PAYLOAD)

    with pytest.raises(AppError) as excinfo:
        storage.complete_upload(upload_id, expected_sha256=hashlib.sha256(b"other").hexdigest().upper())

    assert excinfo.value.error_code == "upload_hash_mismatch"
    assert not (storage.tmp_dir / upload_id).exists()
