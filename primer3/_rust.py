"""
Rust acceleration bridge.

Imports `primer_py` (the PyO3 extension built from `crates/primer-py`) when it
is installed, and otherwise uses the pure-Python implementations below. This
module is the single import location for hot-path sequence primitives, so no
call site needs to know whether the native wheel is present::

    from primer3._rust import reverse_complement, gc_content, ...

Design rules
------------

1. **The pure-Python and Rust paths must agree.** They are two implementations
   of one contract, so anything the Rust side guarantees (argument validation,
   empty-input behaviour, case handling, coordinate conventions) is guaranteed
   here too. `tests/test_rust_bridge.py` cross-checks the fallback against a
   naive definition; `crates/primer-core` carries the matching Rust tests.
2. **The fallback is the documented behaviour, not a degraded mode.** A host
   that never builds the native wheel (every CI job in this repository, and the
   default `pip install -e .`) must still get correct results — only slower.
3. **No silent divergence in error cases.** Inputs that the Rust path rejects
   raise the same exception type here, so callers cannot accidentally depend on
   which implementation is active.

`_HAVE_RUST` reports which path is live and is useful in diagnostics, but no
caller should branch on it for correctness.
"""
from __future__ import annotations

from typing import Any

try:  # pragma: no cover - optional native module
    import primer_py as _rust  # type: ignore
    _HAVE_RUST = True
except Exception:  # pragma: no cover - fallback path
    _rust = None
    _HAVE_RUST = False


# --------------------------------------------------------------------------
# Pure-Python fallbacks (used when the Rust wheel is not installed)
# --------------------------------------------------------------------------

# IUPAC complement table, mirroring `primer_core::seq::build_complement_table`.
#
# Two properties matter and both were previously wrong:
#
#   1. `S` (C/G) and `W` (A/T) are self-complementary palindromes, so they map to
#      themselves. The old table swapped them (`S -> W`, `W -> S`), which is
#      simply incorrect: reverse-complementing a soft-masked or ambiguity-coded
#      sequence silently changed its meaning.
#   2. The output is upper-cased, matching the Rust implementation. The old
#      docstring claimed case was preserved, but the translate table mapped both
#      cases to upper-case, so the claim was false for any non-upper-case input.
#
# `-` and `.` are kept as-is so alignment gap and soft-mask runs survive.
_COMPLEMENT = bytes.maketrans(
    b"ACGTUacgtu" b"RYSWKMBDHVryswkmbdhv" b"nN",
    b"TGCAAtgcaa" b"YRSWMKVHDByrswmkvhdb" b"nN",

)


def _py_reverse_complement(seq: bytes) -> bytes:
    """Reverse complement, upper-cased to match `primer_core::reverse_complement`."""
    return seq.upper().translate(_COMPLEMENT)[::-1]


def _py_gc_content(seq: bytes) -> float:
    """GC fraction over A/C/G/T/U only.

    Ambiguity codes and any other byte fall outside both the numerator and the
    denominator, so `GCCTNN` is `0.5` rather than `3/6`. This matches
    `primer_core::gc_content`.
    """
    gc = 0
    atgc = 0
    for b in seq.upper():
        if b in (ord("G"), ord("C")):
            gc += 1
            atgc += 1
        elif b in (ord("A"), ord("T"), ord("U")):
            atgc += 1
    return 0.0 if atgc == 0 else gc / atgc


def _py_hamming(a: bytes, b: bytes) -> int:
    if len(a) != len(b):
        raise ValueError("hamming: length mismatch")
    return sum(x != y for x, y in zip(a.upper(), b.upper()))


def _py_pack_seq(raw: bytes) -> bytes:
    return bytes(b for b in raw.upper() if b not in b"\n\r \t")


def _py_tm_wallace(seq: bytes) -> float:
    s = seq.upper()
    gc = sum(1 for b in s if b in (ord('G'), ord('C')))
    at = sum(1 for b in s if b in (ord('A'), ord('T'), ord('U')))
    return 4.0 * gc + 2.0 * at


_GC_BYTES = (ord("G"), ord("C"))
_ATGCU_BYTES = (ord("A"), ord("T"), ord("G"), ord("C"), ord("U"))


def _py_gc_sliding(seq: bytes, window: int, step: int) -> list[tuple[int, float]]:
    """Reference implementation of the sliding GC window.

    Contract (mirrored by `primer_core::gc_sliding`):

    * a non-positive `window` or `step`, or a `window` longer than the sequence,
      yields an empty list rather than raising;
    * window starts are `0, step, 2*step, ...` while `start + window <= len`,
      so the final window is *included* whenever it fits;
    * each entry is `(start + window // 2, gc_fraction)`;
    * the fraction counts only A/C/G/T/U, so ambiguity codes are excluded from
      both the numerator and the denominator; an all-ambiguous window is `0.0`.
    """
    if window <= 0 or step <= 0 or len(seq) < window:
        return []
    upper = seq.upper()
    out: list[tuple[int, float]] = []
    for start in range(0, len(upper) - window + 1, step):
        win = upper[start:start + window]
        gc = sum(1 for b in win if b in _GC_BYTES)
        atgc = sum(1 for b in win if b in _ATGCU_BYTES)
        out.append((start + window // 2, 0.0 if atgc == 0 else gc / atgc))
    return out


# --------------------------------------------------------------------------
# Public API: uses Rust when available, else Python fallback
# --------------------------------------------------------------------------

def reverse_complement(seq: bytes) -> bytes:
    if _HAVE_RUST:
        return bytes(_rust.py_reverse_complement(seq))  # type: ignore[union-attr]
    return _py_reverse_complement(seq)


def gc_content(seq: bytes) -> float:
    if _HAVE_RUST:
        return _rust.py_gc_content(seq)  # type: ignore[union-attr]
    return _py_gc_content(seq)


def hamming(a: bytes, b: bytes) -> int:
    if _HAVE_RUST:
        return _rust.py_hamming(a, b)  # type: ignore[union-attr]
    return _py_hamming(a, b)


def pack_seq(raw: bytes) -> bytes:
    if _HAVE_RUST:
        return bytes(_rust.py_pack_seq(raw))  # type: ignore[union-attr]
    return _py_pack_seq(raw)


def tm_wallace(seq: bytes) -> float:
    if _HAVE_RUST:
        return _rust.py_tm_wallace(seq)  # type: ignore[union-attr]
    return _py_tm_wallace(seq)


def gc_sliding(seq: bytes, window: int, step: int) -> list[tuple[int, float]]:
    if _HAVE_RUST:
        return [(int(c), float(g)) for c, g in _rust.py_gc_sliding(seq, window, step)]  # type: ignore[union-attr]
    return _py_gc_sliding(seq, window, step)


def kmer_counts(seq: bytes, k: int) -> dict[bytes, int]:
    """Count every overlapping k-mer.

    `k <= 0` or `k > len(seq)` returns an empty mapping; the reference
    implementation is `primer_core::kmer_counts`.
    """
    if _HAVE_RUST:
        # NOTE: the comprehension shadowed `k` with the k-mer key. It happened to
        # work because `k` was not read afterwards, but it made the function
        # impossible to reason about; use distinct names.
        return {bytes(mer): int(n) for mer, n in _rust.py_kmer_counts(seq, k).items()}  # type: ignore[union-attr]
    counts: dict[bytes, int] = {}
    if k <= 0:
        return counts
    s = seq.upper()
    for i in range(0, len(s) - k + 1):
        mer = s[i:i + k]
        counts[mer] = counts.get(mer, 0) + 1
    return counts


def parse_fasta(data: bytes) -> list[dict[str, Any]]:
    """Parse a FASTA buffer into `[{header, seq, seq_offset}, ...]`.

    Every record carries the same three keys on both paths:

    * `header` — the header line without the leading `>`, whitespace-stripped;
    * `seq` — the sequence, whitespace removed and upper-cased;
    * `seq_offset` — byte offset of the first sequence byte in `data`.

    The previous fallback omitted `seq_offset` entirely, so a caller that read
    the key got a `KeyError` only on hosts without the native wheel.
    """
    if _HAVE_RUST:
        out = []
        for rec in _rust.py_parse_fasta(data):  # type: ignore[union-attr]
            # Rust returns the raw slice, which still contains line breaks.
            out.append({
                "header": rec["header"],
                "seq": pack_seq(rec["seq"]),
                "seq_offset": int(rec["seq_offset"]),
            })
        return out

    records: list[dict[str, Any]] = []
    cur_hdr: str | None = None
    cur_seq: list[bytes] = []
    # `seq_offset` is assigned whenever `cur_hdr` is, i.e. before any record can
    # be emitted; the initialiser makes that provable to a static analyser.
    seq_offset = 0
    offset = 0
    for raw_line in data.splitlines(keepends=True):
        line = raw_line.rstrip(b"\r\n")
        if not line:
            offset += len(raw_line)
            continue
        if line.startswith(b">"):
            if cur_hdr is not None:
                records.append({
                    "header": cur_hdr,
                    "seq": b"".join(cur_seq),
                    "seq_offset": seq_offset,
                })
            cur_hdr = line[1:].decode("utf-8", errors="replace").strip()
            cur_seq = []
            seq_offset = offset + len(raw_line)
        else:
            cur_seq.append(_py_pack_seq(line))
        offset += len(raw_line)
    if cur_hdr is not None:
        records.append({
            "header": cur_hdr,
            "seq": b"".join(cur_seq),
            "seq_offset": seq_offset,
        })
    return records


__all__ = [
    "reverse_complement", "gc_content", "hamming", "pack_seq",
    "tm_wallace", "gc_sliding", "kmer_counts", "parse_fasta",
    "_HAVE_RUST",
]
