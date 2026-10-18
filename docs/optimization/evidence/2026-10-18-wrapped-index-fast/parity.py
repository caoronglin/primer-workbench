"""Differential parity: index geometry before/after the bulk clean-block fast path."""
import random, shutil, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from old_impl import load_old_module
from primer3.web.genome import fasta_stream

WORK = Path(__file__).with_name("parity-files")
OLD = load_old_module()
CHUNKS = [1, 2, 3, 5, 17, 4096, 65536, 1 << 20]

def entries(index):
    return {k: (e.seqid, e.description, e.length, e.offset, e.line_width, e.line_bytes)
            for k, e in index.entries.items()}

def outcome(fn, path):
    try:
        return ("ok", entries(fn(path)))
    except Exception as exc:
        return ("err", type(exc).__name__, str(exc))

def cases():
    out = {}
    header = b">chr1 description here\n"
    def wrapped(seq, width, terminator=b"\n", head=header):
        return head + b"".join(seq[i:i+width] + terminator for i in range(0, len(seq), width))
    rng = random.Random(20261018)
    for width in (1, 2, 7, 60, 61, 80):
        seq = bytes(rng.choice(b"ACGT") for _ in range(5000))
        for term in (b"\n", b"\r\n"):
            out[f"wrapped-{width}-{term!r}"] = wrapped(seq, width, term)
            out[f"wrapped-ragged-{width}-{term!r}"] = header + b"".join(
                seq[i:i+width] + term for i in range(0, 4000, width)) + seq[4000:4300] + term
    # trailing newline variants, multiple records, blank lines, spaces
    out["two-records"] = wrapped(b"ACGT"*300, 60) + b">chr2 second\n" + wrapped(b"TTAA"*200, 50)[len(b">chr1 description here\n"):]
    out["blank-lines"] = b">one\n\n" + wrapped(b"ACGT"*100, 60)[len(b">chr1 description here\n"):] + b"\n\n>two\nTTAA\n"
    out["spaces"] = b">one\nAC GT\tAC\nACGT\n>two\nTT AA\n"
    out["no-final-newline"] = b">one\n" + b"".join(b"ACGT"*15 + b"\n" for _ in range(20)) + b"ACGTACGT"
    out["header-only"] = b">one\n>two\n"
    out["empty"] = b""
    out["pre-header"] = b"junk before\n>one\n" + b"ACGT"*25 + b"\n"
    out["crlf-ragged"] = b">one\r\n" + b"".join(b"ACGT"*15 + b"\r\n" for _ in range(10)) + b"ACGT\r\n"
    out["interior-cr"] = b">one\nAC\rGT\r\r\n>two\nTT\rAA"
    out["long-header"] = b">one " + b"x"*3000 + b"\n" + b"ACGT"*60 + b"\n"
    out["dup"] = b">one\nACGT\n>one\nTTTT\n"
    # long random block with mixed content
    block = bytes(rng.choice(b">ACGT \t\r\n") for _ in range(8000))
    out["random-mixed"] = b">one\n" + block + b">two\nACGT\n"
    return out

def main():
    if WORK.exists(): shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    failures = []
    checks = 0
    for name, payload in cases().items():
        path = WORK / f"{name}.fa"
        path.write_bytes(payload)
        expected = outcome(OLD.index_fasta, path)
        for chunk in CHUNKS:
            original = fasta_stream._INDEX_CHUNK
            fasta_stream._INDEX_CHUNK = chunk
            try:
                actual = outcome(fasta_stream.index_fasta, path)
            finally:
                fasta_stream._INDEX_CHUNK = original
            checks += 1
            if actual != expected:
                failures.append((name, chunk, expected, actual))
    print(f"cases={len(cases())} checks={checks} failures={len(failures)}")
    for f in failures[:5]:
        print(f)
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())
