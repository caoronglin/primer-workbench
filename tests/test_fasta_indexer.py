import json
import shutil
import threading
from pathlib import Path

import pytest

from primer3.web.errors import ValidationError
from primer3.web.genome import (
    FastaIndex,
    FastaIndexEntry,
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


def test_stream_sequences_bounds_reads_for_unwrapped_sequence(tmp_path, monkeypatch):
    """限制实际读取块，不能只限制 yield 后的块而先读入整条染色体。"""
    from contextlib import contextmanager

    from primer3.web.genome import fasta_stream

    path = tmp_path / "unwrapped.fa"
    sequence = b"ACGT" * 262144
    path.write_bytes(b">first\n" + sequence + b"\n>second description\nTTAA\n")
    original = fasta_stream._open_fasta_binary
    @contextmanager
    def measured(file_path):
        with original(file_path) as (handle, size):
            class Meter:
                def readline(self, limit=-1):
                    line = handle.readline(limit)
                    if not line.startswith(b">"):
                        assert len(line) <= 4096, "sequence line read exceeds the streaming memory budget"
                    return line
            yield Meter(), size
    monkeypatch.setattr(fasta_stream, "_open_fasta_binary", measured)
    records = [(seqid, b"".join(chunks)) for seqid, _, chunks in stream_sequences(path, chunk_size=4096)]
    assert records == [("first", sequence), ("second", b"TTAA")]


@pytest.mark.parametrize("chunk_size", [1, 3, 4, 7, 32])
def test_stream_sequence_read_boundaries_preserve_headers_and_whitespace(tmp_path, chunk_size):
    path = tmp_path / "boundaries.fa"
    path.write_bytes(b">first long description\r\nAC GT\tAC\r\nTG>CA\n>second another description\nTT AA\n")
    records = [(seqid, description, b"".join(chunks)) for seqid, description, chunks in stream_sequences(path, chunk_size=chunk_size)]
    # 此层保留序列字节；非法 DNA 由调用方校验，不能把行中 > 误当成新头部。
    assert records == [("first", "long description", b"ACGTACTG>CA"), ("second", "another description", b"TTAA")]


def test_bounded_sequence_stream_handles_bgzf_and_cross_block_headers(tmp_path):
    import random

    writer_module = pytest.importorskip("Bio.bgzf")
    rng = random.Random(7)
    sequence = bytes(b"ACGT"[value % 4] for value in rng.randbytes(150000))
    path = tmp_path / "records.fa.bgz"
    with writer_module.BgzfWriter(str(path), "wb") as writer:
        writer.write(b">first long description\n" + sequence + b"\n>second second description\nTTAA\n")
    records = [(seqid, description, b"".join(chunks)) for seqid, description, chunks in stream_sequences(path, chunk_size=4093)]
    assert records == [("first", "long description", sequence), ("second", "second description", b"TTAA")]


@pytest.mark.parametrize("indexed", [True, False])
def test_small_region_from_long_line_uses_bounded_reads(tmp_path, monkeypatch, indexed):
    """小片段读取仅保留区间，不把完整长行加载到内存。"""
    from contextlib import contextmanager

    from primer3.web.genome import fasta_stream

    sequence = b"acGT" * 262144
    path = tmp_path / "long-region.fa"
    path.write_bytes(b">long\n" + sequence + b"\n>next\nTTAA\n")
    entry = fasta_stream.FastaIndexEntry(
        "long", "", len(sequence), len(b">long\n"),
        len(sequence) if indexed else 0, len(sequence) + 1 if indexed else 0,
    )
    original = fasta_stream._open_fasta_binary

    @contextmanager
    def measured(file_path):
        with original(file_path) as (handle, size):
            class Meter:
                def seek(self, *args):
                    return handle.seek(*args)

                def read(self, size=-1):
                    data = handle.read(size)
                    assert len(data) <= 65536, "region read loaded an entire long line"
                    return data

                def readline(self, limit=-1):
                    data = handle.readline(limit)
                    assert len(data) <= 65536, "region read loaded an entire long line"
                    return data

            yield Meter(), size

    monkeypatch.setattr(fasta_stream, "_open_fasta_binary", measured)
    for start, end in [(0, 19), (65533, 65542), (len(sequence) - 21, len(sequence))]:
        assert read_sequence(path, entry, start, end, soft_masked=True) == sequence[start:end].decode()
        assert read_sequence(path, entry, start, end) == sequence[start:end].decode().upper()


@pytest.mark.parametrize("indexed", [True, False])
def test_bounded_region_read_preserves_space_tabs_crlf_and_record_boundary(tmp_path, indexed):
    from primer3.web.genome import fasta_stream

    path = tmp_path / "spaced-region.fa"
    path.write_bytes(b">one\r\nac GT\tAC\r\nTG ca\r\n>two\r\nAAAA\r\n")
    entry = fasta_stream.FastaIndexEntry("one", "", 10, 6, 6 if indexed else 0, 10 if indexed else 0)
    sequence = "acGTACTGca"
    for start, end in [(0, 10), (3, 9), (6, 10), (-4, 999)]:
        assert read_sequence(path, entry, start, end, soft_masked=True) == sequence[max(0, start):min(10, end)]


def test_index_reads_unwrapped_sequence_in_bounded_chunks(tmp_path, monkeypatch):
    """索引构建不能整行读入未换行染色体；真实读数不得超过一个块。"""
    from contextlib import contextmanager

    from primer3.web.genome import fasta_stream

    sequence = b"ACGT" * ((1024 * 1024) + 37)
    assert len(sequence) > 4 * 1024 * 1024
    path = tmp_path / "unwrapped.fa"
    path.write_bytes(b">long description\n" + sequence + b"\n>second\n" + b"TTAA" * 5 + b"\n")

    original = fasta_stream._open_fasta_binary
    limit = 4096
    reads: list[int] = []

    @contextmanager
    def metered(file_path):
        with original(file_path) as (handle, size):
            class Meter:
                def read(self, size=-1):
                    assert size is not None and 0 <= size <= limit, (
                        f"index build issued a {size}-byte read (limit {limit})"
                    )
                    reads.append(size)
                    return handle.read(size)

                def readline(self, *args, **kwargs):
                    raise AssertionError("index build must not call readline")

            yield Meter(), size

    with monkeypatch.context() as patch:
        patch.setattr(fasta_stream, "_INDEX_CHUNK", limit)
        patch.setattr(fasta_stream, "_open_fasta_binary", metered)
        index = fasta_stream.index_fasta(path)

    assert reads, "index build performed no bounded reads"
    assert max(reads) <= limit
    entry = index.get_entry("long")
    assert entry.description == "description"
    assert entry.length == len(sequence)
    assert entry.line_width == len(sequence)
    assert entry.line_bytes == len(sequence) + 1
    assert entry.offset == len(b">long description\n")
    second = index.get_entry("second")
    assert second.length == 20
    assert second.line_width == 20
    assert second.line_bytes == 21

    middle = len(sequence) // 2
    assert fasta_stream.read_sequence(path, entry, 0, 20) == sequence[:20].decode()
    assert fasta_stream.read_sequence(path, entry, middle, middle + 20) == sequence[middle:middle + 20].decode()
    assert fasta_stream.read_sequence(path, entry, len(sequence) - 20, len(sequence)) == sequence[-20:].decode()


@pytest.mark.parametrize("chunk", [1, 2, 3, 5, 7, 1 << 20])
def test_index_geometry_parity_for_crlf_whitespace_blank_and_ragged_lines(tmp_path, monkeypatch, chunk):
    """CRLF、空格/tab、空行、无尾换行与描述文本的索引几何必须逐字节保持。"""
    from primer3.web.genome import fasta_stream

    monkeypatch.setattr(fasta_stream, "_INDEX_CHUNK", chunk)
    path = tmp_path / "geometry.fa"
    path.write_bytes(
        b">one description kept\r\n"      # 23 bytes
        b"AC GT\r\n"                     # 7 bytes, 4 bases
        b"AC GT\r\n"                     # 7 bytes, 4 bases
        b"AC\tGT\r\n"                    # 7 bytes, 4 bases
        b"\r\n"                           # blank line: 2 bytes, 0 bases
        b">two\r\n"                      # 6 bytes, offset 52
        b"TTTT\r\n"                      # 6 bytes, 4 bases
        b"TTTT\r\n"                      # 6 bytes, 4 bases
        b"AA\r\n"                        # 4 bytes, 2 bases (ragged)
        b">three\r\n"                    # 8 bytes, offset 76
        b"GGGG"                          # no trailing newline
    )

    index = fasta_stream.index_fasta(path)
    assert index.sequence_count == 3

    one = index.get_entry("one")
    assert (one.description, one.length, one.offset, one.line_width, one.line_bytes) == (
        "description kept", 12, 23, 4, 7,
    )
    two = index.get_entry("two")
    assert (two.description, two.length, two.offset, two.line_width, two.line_bytes) == (
        "", 10, 52, 4, 6,
    )
    three = index.get_entry("three")
    assert (three.description, three.length, three.offset, three.line_width, three.line_bytes) == (
        "", 4, 76, 4, 4,
    )

    assert fasta_stream.read_sequence(path, one, 0, 12) == "ACGTACGTACGT"
    assert fasta_stream.read_sequence(path, one, 3, 9) == "TACGTA"
    assert fasta_stream.read_sequence(path, two, 0, 10) == "TTTTTTTTAA"
    assert fasta_stream.read_sequence(path, two, 2, 8) == "TTTTTT"
    assert fasta_stream.read_sequence(path, three, 0, 4) == "GGGG"
    assert fasta_stream.read_sequence(path, three, 1, 3) == "GG"


def test_index_handles_unwrapped_single_line_bgzf_record(tmp_path):
    """BgzfReader.readline 的 1 MiB 上限不能阻止未换行记录的索引。"""
    from primer3.web.genome import fasta_stream

    writer_module = pytest.importorskip("Bio.bgzf")
    sequence = b"ACGT" * 400_000  # 1.6 MiB, above BgzfReader's 1 MiB line cap
    path = tmp_path / "unwrapped.fa.bgz"
    with writer_module.BgzfWriter(str(path), "wb") as writer:
        writer.write(b">long description\n" + sequence + b"\n>second\nTTAA\n")

    index = fasta_stream.index_fasta(path)
    entry = index.get_entry("long")
    assert entry.description == "description"
    assert entry.length == len(sequence)
    assert entry.line_width == len(sequence)
    assert entry.line_bytes == len(sequence) + 1
    assert index.get_entry("second").length == 4

    middle = len(sequence) // 2
    assert fasta_stream.read_sequence(path, entry, 0, 16) == sequence[:16].decode()
    assert fasta_stream.read_sequence(path, entry, middle, middle + 16) == sequence[middle:middle + 16].decode()
    assert fasta_stream.read_sequence(path, entry, len(sequence) - 16, len(sequence)) == sequence[-16:].decode()


@pytest.mark.parametrize("chunk", [1, 2, 3, 5, 7])
def test_index_counts_interior_cr_as_base_across_chunk_boundaries(tmp_path, monkeypatch, chunk):
    """跨块行尾的 CR 只有在物理行结束时才算行尾；行内 CR 必须计为碱基。"""
    from primer3.web.genome import fasta_stream

    monkeypatch.setattr(fasta_stream, "_INDEX_CHUNK", chunk)
    path = tmp_path / "interior-cr.fa"
    path.write_bytes(b">one\nAC\rGT\r\r\n>two\nTT\rAA")
    index = fasta_stream.index_fasta(path)

    one = index.get_entry("one")
    # "AC\rGT\r\r\n": interior CR counts, the trailing CR CR LF run is stripped.
    assert (one.length, one.offset, one.line_width, one.line_bytes) == (5, 5, 5, 8)
    two = index.get_entry("two")
    assert (two.length, two.offset, two.line_width, two.line_bytes) == (5, 18, 5, 5)


def _sample_index(seqid: str) -> FastaIndex:
    entry = FastaIndexEntry(
        seqid=seqid,
        description=f"{seqid} description",
        length=8,
        offset=6,
        line_width=8,
        line_bytes=9,
    )
    return FastaIndex(
        entries={seqid: entry},
        path=None,
        metadata={"backend": "python", "source": {"size": 14, "mtime_ns": 1}},
    )


def _temp_files(directory: Path, index_path: Path) -> list[Path]:
    return sorted(directory.glob(index_path.name + ".tmp-*"))


def test_failed_save_preserves_previous_index_and_leaves_no_temp_file(tmp_path, monkeypatch):
    """A crash mid-serialization must not truncate the live index."""
    from primer3.web.genome import fasta_stream

    index_path = tmp_path / "fasta_index.json"
    save_index(_sample_index("original"), index_path)
    before = json.loads(index_path.read_text(encoding="utf-8"))

    def partial_dump(data, handle, **kwargs):
        handle.write('{"format_version": 2, "metadata": ')
        handle.flush()
        raise OSError("disk full while writing index")

    monkeypatch.setattr(fasta_stream.json, "dump", partial_dump)
    with pytest.raises(OSError, match="disk full"):
        save_index(_sample_index("replacement"), index_path)

    after = json.loads(index_path.read_text(encoding="utf-8"))
    assert after == before
    assert [entry["seqid"] for entry in after["entries"]] == ["original"]
    assert _temp_files(tmp_path, index_path) == []


def test_successful_save_publishes_complete_temp_file_with_one_replace(tmp_path, monkeypatch):
    """The destination is replaced once, from a same-directory complete temp file."""
    from primer3.web.genome import fasta_stream

    index_path = tmp_path / "fasta_index.json"
    real_replace = fasta_stream.os.replace
    calls = []

    def recording_replace(src, dst, *args, **kwargs):
        src_path, dst_path = Path(src), Path(dst)
        assert src_path.parent == dst_path.parent == tmp_path
        assert src_path.exists()
        # The temp file is a complete JSON document before it becomes visible.
        assert json.loads(src_path.read_text(encoding="utf-8"))["format_version"] == 2
        calls.append((src_path, dst_path))
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(fasta_stream.os, "replace", recording_replace)
    save_index(_sample_index("chr1"), index_path)

    assert len(calls) == 1
    assert calls[0][1] == index_path
    assert _temp_files(tmp_path, index_path) == []
    published = json.loads(index_path.read_text(encoding="utf-8"))
    assert published["entries"][0]["seqid"] == "chr1"


def test_concurrent_saves_leave_one_complete_index(tmp_path):
    """Interleaved saves are last-writer-wins, never a partial JSON document."""
    indexes = [_sample_index(f"chr{n}") for n in range(8)]
    index_path = tmp_path / "fasta_index.json"

    # Serialize each candidate on its own so the comparison below does not rely
    # on save_index's in-memory knowledge of the final file.
    expected_dir = tmp_path / "expected"
    expected_dir.mkdir()
    expected = []
    for position, index in enumerate(indexes):
        expected_path = expected_dir / f"candidate-{position}.json"
        save_index(index, expected_path)
        expected.append(json.loads(expected_path.read_text(encoding="utf-8")))

    barrier = threading.Barrier(len(indexes), timeout=10)
    errors: list[BaseException] = []

    def worker(index):
        try:
            barrier.wait()
            save_index(index, index_path)
        except BaseException as exc:  # noqa: BLE001 - re-raised through the assertion
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(index,)) for index in indexes]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert not any(thread.is_alive() for thread in threads)
    published = json.loads(index_path.read_text(encoding="utf-8"))
    assert set(published) == {"format_version", "metadata", "entries"}
    assert published in expected
    assert _temp_files(tmp_path, index_path) == []


def _meter_direct_reads(monkeypatch):
    """Count bytes read through the fast-path handle (no readline scanning)."""
    from contextlib import contextmanager

    from primer3.web.genome import fasta_stream

    original = fasta_stream._open_fasta_binary
    counter = {"bytes": 0, "reads": 0}

    @contextmanager
    def measured(file_path):
        with original(file_path) as (handle, size):
            class Meter:
                def seek(self, *args):
                    return handle.seek(*args)

                def read(self, size=-1):
                    data = handle.read(size)
                    counter["bytes"] += len(data)
                    counter["reads"] += 1
                    return data

                def readline(self, limit=-1):
                    data = handle.readline(limit)
                    counter["bytes"] += len(data)
                    counter["reads"] += 1
                    return data

            yield Meter(), size

    monkeypatch.setattr(fasta_stream, "_open_fasta_binary", measured)
    return counter


def test_unwrapped_region_reads_are_direct_and_bounded(tmp_path, monkeypatch):
    """未换行记录的中/尾区间读取不得从行首扫到位置处（O(result) 而非 O(position)）。"""
    sequence = (b"ACGT" * (2 * 1024 * 1024))  # 8 MiB on one physical line
    path = tmp_path / "unwrapped-read.fa"
    path.write_bytes(b">long\n" + sequence + b"\n>next\nTTAA\n")
    index, _ = index_fasta_with_backend(path, backend="python")
    entry = index.get_entry("long")
    assert (entry.length, entry.line_width, entry.line_bytes) == (len(sequence), len(sequence), len(sequence) + 1)

    counter = _meter_direct_reads(monkeypatch)
    middle = len(sequence) // 2
    windows = [(0, 19), (middle, middle + 19), (len(sequence) - 19, len(sequence))]
    for start, end in windows:
        before_bytes, before_reads = counter["bytes"], counter["reads"]
        assert read_sequence(path, entry, start, end) == sequence[start:end].decode()
        read_bytes = counter["bytes"] - before_bytes
        # O(result): the 19-byte window plus at most one bounded read chunk.
        assert read_bytes <= (end - start) + 65536, f"window {start}-{end} read {read_bytes} bytes"
        assert counter["reads"] - before_reads <= 2


def test_unwrapped_fast_path_preserves_soft_masking_and_crlf(tmp_path, monkeypatch):
    sequence = b"acGT" * (1024 * 1024)  # 4 MiB, mixed case on one line
    for terminator in (b"\n", b"\r\n", b""):
        path = tmp_path / f"soft-{len(terminator)}.fa"
        payload = b">long\n" + sequence + terminator
        path.write_bytes(payload)
        index, _ = index_fasta_with_backend(path, backend="python")
        entry = index.get_entry("long")
        assert entry.line_bytes - entry.length in {0, 1, 2}
        middle = len(sequence) // 2
        for start, end in [(0, 17), (middle, middle + 17), (len(sequence) - 17, len(sequence))]:
            assert read_sequence(path, entry, start, end, soft_masked=True) == sequence[start:end].decode()
            assert read_sequence(path, entry, start, end) == sequence[start:end].decode().upper()


def test_fast_path_falls_back_when_geometry_cannot_prove_whitespace_free(tmp_path):
    """line_bytes 超出换行符范围时说明行内有空白，必须回退到保守扫描。"""
    from primer3.web.genome import fasta_stream

    path = tmp_path / "spaced-unwrapped.fa"
    path.write_bytes(b">x\nAC GT A\n")
    entry = fasta_stream.FastaIndexEntry("x", "", 6, 3, 6, 9)
    assert read_sequence(path, entry, 2, 6) == "GTA"
    assert read_sequence(path, entry, 0, 6) == "ACGTA"


def test_fast_path_rejects_a_tampered_window_and_falls_back(tmp_path, monkeypatch):
    """索引声称无空白、实际窗口含空白时不能返回原始字节，必须走扫描回退。"""
    from primer3.web.genome import fasta_stream

    path = tmp_path / "tampered.fa"
    # The index claims one whitespace-free 8-base line; this file actually has
    # a space inside the requested window.
    path.write_bytes(b">x\nACGT ACGT\n")
    entry = fasta_stream.FastaIndexEntry("x", "", 8, 3, 8, 9)
    counter = _meter_direct_reads(monkeypatch)
    value = read_sequence(path, entry, 4, 8)
    assert " " not in value and "\t" not in value and "\r" not in value and "\n" not in value
    expected = fasta_stream._read_sequence_wrapped(path, entry, 4, 8)
    assert value == expected
    assert counter["reads"] > 1  # fast attempt read the window, then the scan re-read


def test_unwrapped_fast_path_handles_bgzf(tmp_path):
    pytest.importorskip("Bio.bgzf")
    from Bio import bgzf

    sequence = b"ACGT" * (512 * 1024)  # 2 MiB single-line BGZF record
    path = tmp_path / "unwrapped.bgz"
    with bgzf.BgzfWriter(str(path), "wb") as writer:
        writer.write(b">long\n" + sequence + b"\n>next\nTTAA\n")
    index, _ = index_fasta_with_backend(path, backend="python")
    entry = index.get_entry("long")
    middle = len(sequence) // 2
    assert read_sequence(path, entry, middle, middle + 15) == sequence[middle:middle + 15].decode()
    assert read_sequence(path, entry, len(sequence) - 15, len(sequence)) == sequence[-15:].decode()


def _expected_geometry(payload: bytes):
    """Naive reference geometry for simple FASTA payloads (independent of index_fasta)."""
    records = []
    header = None
    offset = None
    length = 0
    width = 0
    line_bytes = 0
    first = True
    position = 0
    for raw_line in payload.splitlines(keepends=True):
        position += len(raw_line)
        if raw_line.startswith(b">"):
            if header is not None:
                records.append((header, length, offset, width, line_bytes))
            header = raw_line[1:].rstrip(b"\r\n").split(None, 1)[0].decode()
            offset = position
            length = 0
            width = 0
            line_bytes = 0
            first = True
            continue
        content = raw_line.rstrip(b"\r\n").replace(b" ", b"").replace(b"\t", b"")
        if first and content:
            width = len(content)
            line_bytes = len(raw_line)
            first = False
        length += len(content)
    if header is not None:
        records.append((header, length, offset, width, line_bytes))
    return records


@pytest.mark.parametrize("width", [1, 7, 60, 61])
@pytest.mark.parametrize("terminator", [b"\n", b"\r\n"])
@pytest.mark.parametrize("chunk", [1, 3, 7, 4096, 65536, 1024 * 1024])
def test_wrapped_index_geometry_matches_naive_across_chunks(tmp_path, monkeypatch, width, terminator, chunk):
    """块级快路径在各种 chunk/换行/宽度下都必须与朴素几何完全一致。"""
    from primer3.web.genome import fasta_stream

    sequence = (b"ACGT" * 1500)[:5000]
    lines = [sequence[index:index + width] for index in range(0, len(sequence), width)]
    payload = b">one description\n" + b"".join(line + terminator for line in lines)
    payload += b">two second\n" + terminator.join([b"TTTT" * 20, b"GGGG" * 20]) + terminator
    path = tmp_path / f"wrapped-{width}-{terminator!r}-{chunk}.fa"
    path.write_bytes(payload)
    monkeypatch.setattr(fasta_stream, "_INDEX_CHUNK", chunk)
    index = fasta_stream.index_fasta(path)
    expected = _expected_geometry(payload)
    assert list(index.entries) == [item[0] for item in expected]
    for seqid, length, offset, line_width, line_bytes in expected:
        entry = index.get_entry(seqid)
        assert (entry.length, entry.offset, entry.line_width, entry.line_bytes) == (length, offset, line_width, line_bytes)


def test_wrapped_index_handles_spaces_ragged_lines_and_blank_lines(tmp_path, monkeypatch):
    from primer3.web.genome import fasta_stream

    payload = (
        b">one spaced\n"
        b"AC GT\r\n"
        b"ACGTAC\r\n"
        b"\r\n"
        b"TT\tAA\r\n"
        b">two ragged\n"
        b"GGGGGGGG\r\n"
        b"CCCC\r\n"
    )
    path = tmp_path / "spaced-wrapped.fa"
    path.write_bytes(payload)
    expected = _expected_geometry(payload)
    for chunk in (1, 3, 17, 4096):
        monkeypatch.setattr(fasta_stream, "_INDEX_CHUNK", chunk)
        index = fasta_stream.index_fasta(path)
        for seqid, length, offset, line_width, line_bytes in expected:
            entry = index.get_entry(seqid)
            assert (entry.length, entry.offset, entry.line_width, entry.line_bytes) == (length, offset, line_width, line_bytes)
        assert fasta_stream.read_sequence(path, index.get_entry("one"), 0, index.get_entry("one").length) == "ACGTACGTACTTAA"


def test_clean_bulk_block_counter_is_actually_used_for_wrapped_files(tmp_path, monkeypatch):
    """清理且等宽的文件必须走块级计数；否则该“优化”可能静默失效。"""
    from primer3.web.genome import fasta_stream

    sequence = b"ACGT" * 100_000
    payload = b">chr1 wrapped\n" + b"".join(sequence[i:i + 60] + b"\n" for i in range(0, len(sequence), 60))
    path = tmp_path / "bulk-used.fa"
    path.write_bytes(payload)
    calls = {"count": 0, "bases": 0}
    original = fasta_stream._count_clean_sequence_block

    def measured(chunk, start, end, entry):
        result = original(chunk, start, end, entry)
        calls["count"] += 1
        if result is not None:
            calls["bases"] += result
        return result

    monkeypatch.setattr(fasta_stream, "_count_clean_sequence_block", measured)
    index = fasta_stream.index_fasta(path)
    assert calls["count"] > 0
    assert calls["bases"] > 0
    assert index.get_entry("chr1").length == len(sequence)
