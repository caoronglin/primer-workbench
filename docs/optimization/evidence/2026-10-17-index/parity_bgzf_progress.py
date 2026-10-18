"""BGZF parity + progress-callback semantics for the chunked indexer."""
from __future__ import annotations

import shutil
from pathlib import Path

from old_impl import load_old_module

from primer3.web.genome import fasta_stream

WORK = Path(__file__).with_name("parity-bgzf")
OLD = load_old_module()
CHUNKS = [1, 2, 3, 5, 17, 4096]
PAYLOADS = {
    "wrapped": b">one desc\nACGTACGT\nACGT\n>two\nTTTT\n",
    "crlf-spaces": b">one desc\r\nAC GT\r\nAC GT\r\n>two\r\nTT\r\n",
    "blank-and-eof": b">one\n\nACGT\nACGT\n>two\nTTTT",
    "interior-cr": b">one\nAC\rGT\nACGT\n",
}


def entries(index):
    return {k: (e.seqid, e.description, e.length, e.offset, e.line_width, e.line_bytes) for k, e in index.entries.items()}


def main() -> int:
    import Bio.bgzf as bgzf_writer

    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    failures = 0
    checks = 0
    for name, payload in PAYLOADS.items():
        path = WORK / f"{name}.fa.bgz"
        with bgzf_writer.BgzfWriter(str(path), "wb") as writer:
            writer.write(payload)
        expected = entries(OLD.index_fasta(path))
        for chunk in CHUNKS:
            fasta_stream._INDEX_CHUNK = chunk
            try:
                actual = entries(fasta_stream.index_fasta(path))
            finally:
                fasta_stream._INDEX_CHUNK = 1 << 20
            checks += 1
            if actual != expected:
                failures += 1
                print(f"BGZF mismatch {name} chunk={chunk}\n old={expected}\n new={actual}")

    # Progress: 0.0 at start, 100.0 at end, non-decreasing percentages.
    plain = WORK / "progress.fa"
    plain.write_bytes(b">one\n" + b"ACGT" * 100000 + b"\n>two\nTTTT\n")
    for label, fn in (("old", OLD.index_fasta), ("new", fasta_stream.index_fasta)):
        events: list[tuple[float, str]] = []
        index = fn(plain, progress_callback=lambda pct, msg: events.append((pct, msg)))
        percentages = [pct for pct, _ in events]
        assert percentages[0] == 0.0, (label, percentages[:3])
        assert percentages[-1] == 100.0, (label, percentages[-3:])
        assert percentages == sorted(percentages), label
        assert all(0.0 <= pct <= 100.0 for pct in percentages), label
        assert events[-1][1] == "Index complete: 2 sequences, 400,004 bp", (label, events[-1])
        assert index.get_entry("one").length == 400_000, label
        print(f"progress {label}: {len(events)} events, first={events[0]}, last={events[-1]}")

    print(f"bgzf_cases={len(PAYLOADS)} checks={checks} failures={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
