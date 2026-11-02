"""Differential index-geometry parity: HEAD index_fasta vs the new chunked one.

For every literal and fuzz case the new implementation is run at several
``_INDEX_CHUNK`` sizes (1, 2, 3, 5, 17, 4096 and larger than the file) and its
entries must be byte-for-byte identical to the old implementation's entries.
Exceptions (duplicate identifiers) must match too.
"""
from __future__ import annotations

import random
import shutil
import traceback
from pathlib import Path

from old_impl import load_old_module

from primer3.web.genome import fasta_stream

WORK = Path(__file__).with_name("parity-files")
OLD = load_old_module()
CHUNKS = [1, 2, 3, 5, 17, 4096, 1 << 20]


def entry_dict(index) -> dict[str, tuple]:
    return {
        seqid: (
            entry.seqid,
            entry.description,
            entry.length,
            entry.offset,
            entry.line_width,
            entry.line_bytes,
        )
        for seqid, entry in index.entries.items()
    }


def outcome(fn, path):
    try:
        return ("ok", entry_dict(fn(path)))
    except Exception as exc:  # noqa: BLE001 - parity of the failure matters too
        return ("err", type(exc).__name__, str(exc))


def cases() -> list[tuple[str, bytes]]:
    literal = {
        "simple-lf": b">chr1 description here\nACGTACGT\nACGT\n>chr2\nTTTTAAAA\n",
        "crlf": b">one desc\r\nACGT\r\nACGT\r\n>two\r\nTTTT\r\n",
        "interior-cr": b">one\r\nAC\rGT\r\nACGT\r\r\n",
        "trailing-cr-only-eof": b">one\nACGT\r\r",
        "spaces-tabs": b">one spaced desc\nAC GT\tA\nAC\tGT A\n",
        "blank-lines": b"\n\n>one\n\nACGT\n\n\nACGT\n\n>two\nTTTT\n\n",
        "no-trailing-newline": b">one\nACGT\nACGT",
        "header-eof-no-newline": b">one desc",
        "header-eof-newline-empty": b">one desc\n",
        "header-only-empty": b">one\n>two\nTTTT\n",
        "bare-gt-header": b">\nACGT\n>   \nTTTT\n",
        "pre-header-text": b"junk before header\nACGT\n>one desc\nTTTT\n",
        "interior-gt": b">one\nAC>GT\n",
        "header-double-space": b">one   description with   spaces\nACGT\n",
        "long-line": b">long\n" + b"AC GT" * 3000 + b"\r\n" + b"ACGT" * 257 + b"\n",
        "duplicate": b">one\nACGT\n>one\nTTTT\n",
        "seqid-non-ascii": ">café desc\nACGT\n".encode(),
        "empty": b"",
        "only-newlines": b"\n\r\n\r\r\n",
    }
    result = list(literal.items())
    rng = random.Random(20261017)
    alphabet = b">\r\n \tACGTacgtNXx"
    for number in range(120):
        length = rng.randrange(0, 700)
        result.append((f"fuzz-{number:03d}", bytes(rng.choice(alphabet) for _ in range(length))))
    # A few long random lines crossing many chunk boundaries, with CR/LF tails.
    for number, length in enumerate((5000, 7000)):
        payload = bytes(rng.choice(b"ACGT \t") for _ in range(length))
        tail = rng.choice((b"\n", b"\r\n", b"", b"\r\r\n", b"\r"))
        result.append((f"fuzz-long-{number}", b">long\n" + payload + tail + b">next\nTTAA\n"))
    return result


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    failures: list[str] = []
    checks = 0
    for name, payload in cases():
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
                failures.append(f"{name} chunk={chunk}\n  old={expected}\n  new={actual}")
                if len(failures) > 10:
                    break
        if len(failures) > 10:
            break
    print(f"cases={len(cases())} checks={checks} failures={len(failures)}")
    for failure in failures:
        print(failure)
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException:
        traceback.print_exc()
        raise SystemExit(2)
