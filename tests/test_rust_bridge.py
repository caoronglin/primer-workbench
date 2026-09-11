"""Contract tests for the Rust/Python acceleration bridge.

`primer3/_rust.py` has two implementations of the same functions: the PyO3
extension built from `crates/primer-py`, and the pure-Python fallbacks used when
that extension is not installed. Every CI job in this repository takes the
fallback path, because the native wheel is never built here — so a divergence
between the two is invisible until a user runs the accelerated build.

These tests pin the *contract* (arguments, edge cases, return shape) on
whichever path is active, and cross-check the fallback against a naive
definition of each operation. The matching Rust-side assertions live in
`crates/primer-core/src/*.rs`.
"""
from __future__ import annotations

import pytest

from primer3 import _rust

# IUPAC complement, spelled out here so the test does not depend on the
# implementation under test. `S` (C/G) and `W` (A/T) are self-complementary.
_IUPAC_COMPLEMENT = bytes.maketrans(
    b"ACGTUacgtuRYSWKMBDHVryswkmbdhv",
    b"TGCAAtgcaaYRSWMKVHDByrswmkvhdb",
)



def _complement(b: int) -> int:
    """Complement a single base using the IUPAC table (upper-case output)."""
    upper = bytes([b]).upper()
    mapped = upper.translate(_IUPAC_COMPLEMENT)
    return mapped[0]


def _naive_revcomp(seq: bytes) -> bytes:
    return bytes(_complement(b) for b in reversed(seq.upper()))


def _naive_gc_sliding(seq: bytes, window: int, step: int):
    if window <= 0 or step <= 0 or len(seq) < window:
        return []
    upper = seq.upper()
    out = []
    for start in range(0, len(upper) - window + 1, step):
        win = upper[start:start + window]
        gc = sum(1 for b in win if b in (ord("G"), ord("C")))
        atgc = sum(1 for b in win if b in (ord("A"), ord("T"), ord("G"), ord("C"), ord("U")))
        out.append((start + window // 2, 0.0 if atgc == 0 else gc / atgc))
    return out


def test_bridge_reports_which_path_is_active():
    # Documented, and used by diagnostics only — never for correctness.
    assert isinstance(_rust._HAVE_RUST, bool)


@pytest.mark.parametrize(
    "seq",
    [b"", b"A", b"ACGT", b"ACGTACGTAC", b"acgtACGT", b"NNNN", b"ARBDHVN", b"S", b"W", b"-"],
)
def test_reverse_complement_is_uppercase_and_involutive(seq):
    rc = _rust.reverse_complement(seq)
    assert rc == rc.upper(), "output is normalised to uppercase"
    assert len(rc) == len(seq)
    assert _rust.reverse_complement(rc) == seq.upper()
    assert rc == _naive_revcomp(seq)


@pytest.mark.parametrize("code", [b"S", b"W", b"K", b"M", b"R", b"Y", b"B", b"V", b"D", b"H"])
def test_iupac_ambiguity_codes_complement_correctly(code):
    # `S` (C/G) and `W` (A/T) are self-complementary; swapping them — which the
    # fallback used to do — silently changes the meaning of the sequence.
    expected = {
        b"S": b"S", b"W": b"W", b"K": b"M", b"M": b"K",
        b"R": b"Y", b"Y": b"R", b"B": b"V", b"V": b"B",
        b"D": b"H", b"H": b"D",
    }[code]
    assert _rust.reverse_complement(code) == expected


def test_alignment_gaps_survive_reverse_complement():
    # Soft-mask runs and gap characters must not be rewritten to `N`; that would
    # destroy the masking information the caller passed in.
    assert _rust.reverse_complement(b"ACGT-NN-") == b"-NN-ACGT"


@pytest.mark.parametrize(
    ("seq", "expected"),
    [
        (b"", 0.0),
        (b"ACGT", 0.5),
        (b"GGCC", 1.0),
        (b"AAAA", 0.0),

        (b"NNNN", 0.0),
        (b"GCCTNN", 0.75),
    ],
)
def test_gc_content_excludes_ambiguity_codes(seq, expected):
    assert _rust.gc_content(seq) == pytest.approx(expected)


def test_gc_content_is_case_insensitive():
    assert _rust.gc_content(b"acgtACGT") == _rust.gc_content(b"ACGTACGT")


def test_hamming_basic_and_length_mismatch():
    assert _rust.hamming(b"ACGT", b"ACGT") == 0
    assert _rust.hamming(b"ACGT", b"ACGA") == 1
    assert _rust.hamming(b"acgt", b"ACGT") == 0
    with pytest.raises(ValueError):
        _rust.hamming(b"A", b"AA")


def test_pack_seq_strips_all_whitespace_and_uppercases():
    assert _rust.pack_seq(b"AC GT\nGG\rCC\t\tAA") == b"ACGTGGCCAA"
    assert _rust.pack_seq(b"") == b""


@pytest.mark.parametrize(("seq", "expected"), [(b"ACGT", 12.0), (b"", 0.0), (b"AAAA", 8.0)])
def test_tm_wallace(seq, expected):
    assert _rust.tm_wallace(seq) == pytest.approx(expected)


@pytest.mark.parametrize("window", range(1, 7))
@pytest.mark.parametrize("step", range(1, 5))
def test_gc_sliding_matches_naive_definition(window, step):
    seq = b"ACGTNNGGCCTAAGGCCTTAC"
    assert _rust.gc_sliding(seq, window, step) == _naive_gc_sliding(seq, window, step)


@pytest.mark.parametrize(
    ("window", "step"),
    [(0, 1), (1, 0), (4, 0), (99, 1), (-1, 1), (4, -1)],
)
def test_gc_sliding_degenerate_arguments_return_empty(window, step):
    # Neither implementation may raise here; the Rust side returns an empty
    # vector for all of these.
    assert _rust.gc_sliding(b"ACGTACGT", window, step) == []


def test_gc_sliding_includes_the_final_window():
    # 10 nt, window 4, step 3 -> starts 0, 3, 6. Dropping the last window was a
    # real defect on the Rust side; this pins the shared contract.
    result = _rust.gc_sliding(b"GGCCAAAAAA", 4, 3)
    assert [centre for centre, _ in result] == [2, 5, 8]


@pytest.mark.parametrize(("k", "expected"), [(2, 4), (3, 3), (5, 1), (6, 0), (0, 0), (-1, 0)])
def test_kmer_counts(k, expected):
    counts = _rust.kmer_counts(b"AAAAA", k)
    assert sum(counts.values()) == expected
    assert all(isinstance(mer, bytes) and isinstance(n, int) for mer, n in counts.items())


def test_kmer_counts_is_case_insensitive():
    assert _rust.kmer_counts(b"acgtacgt", 3) == _rust.kmer_counts(b"ACGTACGT", 3)


def test_parse_fasta_shape_is_stable_across_paths():
    data = b">a description\nACGT\nGG\n>b\nTT\n"
    records = _rust.parse_fasta(data)
    assert len(records) == 2
    for rec in records:
        # All three keys must be present on both implementations; the fallback
        # used to omit `seq_offset`.
        assert set(rec) == {"header", "seq", "seq_offset"}
        assert isinstance(rec["header"], str)
        assert isinstance(rec["seq"], bytes)
        assert isinstance(rec["seq_offset"], int)

    assert records[0]["header"] == "a description"
    assert records[0]["seq"] == b"ACGTGG"
    assert records[1]["header"] == "b"
    assert records[1]["seq"] == b"TT"

    # `seq_offset` points at the first sequence byte in the buffer.
    for rec in records:
        assert data[rec["seq_offset"]:rec["seq_offset"] + 1] in (b"A", b"T", b"G", b"C")


def test_parse_fasta_empty_input():
    assert _rust.parse_fasta(b"") == []


def test_public_api_is_exported():
    for name in (
        "reverse_complement",
        "gc_content",
        "hamming",
        "pack_seq",
        "tm_wallace",
        "gc_sliding",
        "kmer_counts",
        "parse_fasta",
    ):
        assert name in _rust.__all__, f"{name} must be part of the bridge API"
        assert callable(getattr(_rust, name))


# ---------------------------------------------------------------------------
# Integration: the bridge must not change observable behaviour at its call sites
# ---------------------------------------------------------------------------


def test_methylation_cpg_scan_matches_the_naive_reference():
    """`methylation_service.predict_cpg_islands` uses the rolling GC scan as a
    pre-filter. It must return exactly what the O(n*window) implementation
    returned, for every window size / shift / threshold combination.
    """
    import random

    from primer3.web.services.methylation_service import _region_stats, predict_cpg_islands

    def reference(sequence, window_size=200, shift=1, min_gc=50.0, min_obs_exp=0.6):
        if len(sequence) < window_size:
            return []
        windows = []
        for start in range(0, len(sequence) - window_size + 1, max(1, shift)):
            stats = _region_stats(sequence, start, start + window_size)
            if stats["gc_percent"] > min_gc and stats["obs_exp"] > min_obs_exp:
                windows.append((start, start + window_size))
        islands = []
        for start, end in windows:
            if islands and start <= islands[-1]["start"] + islands[-1]["length"]:
                merged_start = islands[-1]["start"]
                merged_end = max(merged_start + islands[-1]["length"], end)
                islands[-1] = _region_stats(sequence, merged_start, merged_end)
            else:
                islands.append(_region_stats(sequence, start, end))
        return islands

    rng = random.Random(20260911)
    for _ in range(60):
        sequence = "".join(rng.choice("ACGTN") for _ in range(rng.randint(50, 1200)))
        for window_size in (20, 50, 200):
            for shift in (1, 3, 7):
                for min_gc in (30.0, 50.0, 60.0):
                    assert predict_cpg_islands(
                        sequence, window_size=window_size, shift=shift, min_gc=min_gc
                    ) == reference(
                        sequence, window_size=window_size, shift=shift, min_gc=min_gc
                    ), f"window={window_size} shift={shift} min_gc={min_gc}"


def test_methylation_gc_scan_includes_the_final_window():
    """The rolling scan must not drop the last window when the sequence does not
    end on a multiple of `shift` — the implementation this bridge replaced had
    exactly that defect.
    """
    from primer3.web.services.methylation_service import _sliding_gc_percent

    percents = _sliding_gc_percent("GGCC" + "A" * 10, window_size=4, shift=3)
    # starts 0, 3, 6, 9 -> "GGCC", "CAAA", "AAAA", "AAAA"
    assert len(percents) == 4, percents
    assert percents == [100.0, 25.0, 0.0, 0.0]
