"""P1 regression: intra-line whitespace must not shift or truncate reads.

External ``.fai`` indexes (samtools/seqkit) describe a line by two separate
quantities: bases per line and bytes per line.  A FASTA whose sequence lines
contain embedded spaces or tabs therefore has ``line_bases != line_bytes``,
and every offset computation must use the base count while every ``seek``
must use the byte count.

These tests exercise both the pure-Python indexer and a hand-written pseudo
``.fai`` sidecar so the samtools-produced geometry (line_bases < line_bytes)
is covered without depending on a local samtools install.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from primer3.web.genome.fasta_indexer import _parse_fai
from primer3.web.genome.fasta_stream import index_fasta, read_sequence

SEQID = "chrSpaced"
HEADER = f">{SEQID} synthetic spaced test\n"
WIDTH = 40
INSERT_AT = 5
SEQ = "".join("ACGT"[i % 4] for i in range(160))


def _write_wrapped(path: Path, seq: str, *, sep: str, width: int = WIDTH) -> None:
    """Write a FASTA whose lines embed ``sep`` and whose last line may be short."""
    lines = []
    for i in range(0, len(seq), width):
        chunk = seq[i:i + width]
        pos = min(INSERT_AT, len(chunk))
        lines.append(chunk[:pos] + sep + chunk[pos:] if sep else chunk)
    path.write_bytes((HEADER + "\n".join(lines) + "\n").encode("ascii"))


def _write_fai(path: Path, *, length: int, offset: int, line_bases: int, line_bytes: int) -> None:
    path.write_text(f"{SEQID}\t{length}\t{offset}\t{line_bases}\t{line_bytes}\n", encoding="ascii")


SPACE_LINE_BYTES = WIDTH + len(" ") + len("\n")
TAB_LINE_BYTES = WIDTH + len("\t") + len("\n")


@pytest.mark.parametrize("sep,line_bytes", [(" ", SPACE_LINE_BYTES), ("\t", TAB_LINE_BYTES)])
def test_python_index_reads_whitespace_separated_uniform_lines(tmp_path, sep, line_bytes):
    fasta = tmp_path / "spaced.fa"
    _write_wrapped(fasta, SEQ, sep=sep)
    entry = index_fasta(fasta).get_entry(SEQID)

    # line_width is bases per line, line_bytes is bytes per line: both non-zero.
    assert entry.line_width == WIDTH
    assert entry.line_bytes == line_bytes

    # The exact captain reproduction: the first ten bases must not be shifted.
    assert read_sequence(fasta, entry, 0, 10) == SEQ[0:10]
    # A read crossing three or more line boundaries.
    assert read_sequence(fasta, entry, 10, 130) == SEQ[10:130]
    # Boundaries around the inserted separator.
    assert read_sequence(fasta, entry, INSERT_AT - 2, INSERT_AT + 3) == SEQ[INSERT_AT - 2:INSERT_AT + 3]
    assert read_sequence(fasta, entry, 30, 50) == SEQ[30:50]
    # Tail and empty window.
    assert read_sequence(fasta, entry, 100, len(SEQ) + 50) == SEQ[100:]
    assert read_sequence(fasta, entry, 7, 7) == ""


def test_ragged_last_line_keeps_line_geometry(tmp_path):
    seq = SEQ[:97]  # last wrapped line is short
    fasta = tmp_path / "ragged.fa"
    _write_wrapped(fasta, seq, sep=" ")
    entry = index_fasta(fasta).get_entry(SEQID)

    # A short final line must not permanently zero the geometry.
    assert entry.line_width == WIDTH
    assert entry.line_bytes == SPACE_LINE_BYTES
    assert read_sequence(fasta, entry, 90, len(seq)) == seq[90:]
    assert read_sequence(fasta, entry, 35, 60) == seq[35:60]


def test_uniform_lines_after_short_final_line_stay_shaped(tmp_path):
    # Two records: the short-line record must not poison the next record.
    fasta = tmp_path / "multi.fa"
    body = HEADER + "\n".join(
        SEQ[i:i + WIDTH] for i in range(0, 97, WIDTH)
    ) + "\n>chrTwo\n" + "\n".join(
        SEQ[i:i + WIDTH] for i in range(0, 160, WIDTH)
    ) + "\n"
    fasta.write_bytes(body.encode("ascii"))
    index = index_fasta(fasta)
    assert read_sequence(fasta, index.get_entry("chrTwo"), 0, 10) == SEQ[0:10]
    assert index.get_entry("chrTwo").line_width == WIDTH


def test_pseudo_fai_samtools_geometry_reads_correctly(tmp_path):
    """Hand-written .fai with line_bases < line_bytes mimics samtools output."""
    fasta = tmp_path / "spaced.fa"
    _write_wrapped(fasta, SEQ, sep=" ")
    offset = len(HEADER)
    fai = tmp_path / "spaced.fa.fai"
    _write_fai(fai, length=len(SEQ), offset=offset, line_bases=WIDTH, line_bytes=SPACE_LINE_BYTES)

    index = _parse_fai(fai, fasta)
    entry = index.get_entry(SEQID)
    assert entry.line_width == WIDTH
    assert entry.line_bytes == SPACE_LINE_BYTES

    assert read_sequence(fasta, entry, 0, 10) == SEQ[0:10]
    assert read_sequence(fasta, entry, 10, 130) == SEQ[10:130]
    assert read_sequence(fasta, entry, INSERT_AT - 1, INSERT_AT + 4) == SEQ[INSERT_AT - 1:INSERT_AT + 4]


def test_pseudo_fai_tab_geometry_reads_correctly(tmp_path):
    fasta = tmp_path / "tabbed.fa"
    _write_wrapped(fasta, SEQ, sep="\t")
    offset = len(HEADER)
    fai = tmp_path / "tabbed.fa.fai"
    _write_fai(fai, length=len(SEQ), offset=offset, line_bases=WIDTH, line_bytes=TAB_LINE_BYTES)

    entry = _parse_fai(fai, fasta).get_entry(SEQID)
    assert read_sequence(fasta, entry, 3, 63) == SEQ[3:63]


@pytest.mark.skipif(shutil.which("samtools") is None, reason="samtools is optional")
def test_real_samtools_fai_with_spaces_reads_correctly(tmp_path):
    """End-to-end check against an actual samtools .fai (line_bases < line_bytes)."""
    fasta = tmp_path / "spaced.fa"
    _write_wrapped(fasta, SEQ, sep=" ")
    subprocess.run(["samtools", "faidx", str(fasta)], check=True)

    fai = tmp_path / "spaced.fa.fai"
    fields = fai.read_text(encoding="ascii").split("\t")
    assert int(fields[3]) == WIDTH
    assert int(fields[4]) == SPACE_LINE_BYTES

    entry = _parse_fai(fai, fasta).get_entry(SEQID)
    assert read_sequence(fasta, entry, 0, 10) == SEQ[0:10]
    assert read_sequence(fasta, entry, 10, 130) == SEQ[10:130]


def test_header_with_leading_space_is_parsed(tmp_path):
    """V1-11: '> name' must yield 'name', not a seq_N fallback (dup on 2nd)."""
    fasta = tmp_path / "leadingspace.fa"
    fasta.write_bytes(b"> chrOne leading space\nACGTACGT\n>chrTwo\nTTTTAAAA\n")

    index = index_fasta(fasta)
    assert set(index.seqids()) == {"chrOne", "chrTwo"}
    assert read_sequence(fasta, index.get_entry("chrOne"), 0, 8) == "ACGTACGT"

