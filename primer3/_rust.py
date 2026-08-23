"""
Rust acceleration bridge.

Imports `primer_py` (the PyO3 extension built from crates/primer-py) when
available; otherwise falls back to pure-Python implementations. This module
provides a single import location for hot-path functions regardless of whether
the Rust wheel is installed::

    from primer3._rust import reverse_complement, gc_content, ...
"""
from __future__ import annotations

from typing import List, Tuple, Dict, Any

try:  # pragma: no cover - optional native module
    import primer_py as _rust  # type: ignore
    _HAVE_RUST = True
except Exception:  # pragma: no cover - fallback path
    _rust = None
    _HAVE_RUST = False


# --------------------------------------------------------------------------
# Pure-Python fallbacks (used when the Rust wheel is not installed)
# --------------------------------------------------------------------------

_COMPLEMENT = bytes.maketrans(b"ACGTURYSWKMBDHVNacgturyswkmbdhvn",
                              b"TGCAAYRWSMKVHDBNtgcaayrwsmkvhdbn")


def _py_reverse_complement(seq: bytes) -> bytes:
    return seq.translate(_COMPLEMENT)[::-1]


def _py_gc_content(seq: bytes) -> float:
    gc = 0
    atgc = 0
    for b in seq.upper():
        if b in (ord('G'), ord('C')):
            gc += 1; atgc += 1
        elif b in (ord('A'), ord('T'), ord('U')):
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


def gc_sliding(seq: bytes, window: int, step: int) -> List[Tuple[int, float]]:
    if _HAVE_RUST:
        return [(int(c), float(g)) for c, g in _rust.py_gc_sliding(seq, window, step)]  # type: ignore[union-attr]
    # Python fallback (simple O(n·w) — fine for modest sizes)
    out = []
    seq_u = seq.upper()
    for i in range(0, len(seq_u) - window + 1, step):
        win = seq_u[i:i+window]
        gc = sum(1 for b in win if b in (ord('G'), ord('C')))
        atgc = sum(1 for b in win if b in (ord('A'), ord('T'), ord('G'), ord('C'), ord('U')))
        out.append((i + window // 2, 0.0 if atgc == 0 else gc / atgc))
    return out


def kmer_counts(seq: bytes, k: int) -> Dict[bytes, int]:
    if _HAVE_RUST:
        return {bytes(k): int(v) for k, v in _rust.py_kmer_counts(seq, k).items()}  # type: ignore[union-attr]
    counts: Dict[bytes, int] = {}
    s = seq.upper()
    for i in range(0, len(s) - k + 1):
        km = s[i:i+k]
        counts[km] = counts.get(km, 0) + 1
    return counts


def parse_fasta(data: bytes) -> List[Dict[str, Any]]:
    """Yield FASTA records from a bytes buffer as [{header, seq (packed)}, …]."""
    if _HAVE_RUST:
        out = []
        for rec in _rust.py_parse_fasta(data):  # type: ignore[union-attr]
            # Rust returns raw bytes with embedded newlines; pack them
            out.append({
                "header": rec["header"],
                "seq": pack_seq(rec["seq"]),
                "seq_offset": int(rec["seq_offset"]),
            })
        return out
    # Pure-Python fallback
    records: List[Dict[str, Any]] = []
    cur_hdr = None
    cur_seq: list[bytes] = []
    for line in data.splitlines():
        if not line:
            continue
        if line.startswith(b">"):
            if cur_hdr is not None:
                records.append({"header": cur_hdr, "seq": b"".join(cur_seq)})
            cur_hdr = line[1:].decode("utf-8", errors="replace").strip()
            cur_seq = []
        else:
            cur_seq.append(_py_pack_seq(line))
    if cur_hdr is not None:
        records.append({"header": cur_hdr, "seq": b"".join(cur_seq)})
    return records


__all__ = [
    "reverse_complement", "gc_content", "hamming", "pack_seq",
    "tm_wallace", "gc_sliding", "kmer_counts", "parse_fasta",
    "_HAVE_RUST",
]
