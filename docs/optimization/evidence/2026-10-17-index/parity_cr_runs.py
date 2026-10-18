from pathlib import Path

from old_impl import load_old_module

from primer3.web.genome import fasta_stream

OLD = load_old_module()
work = Path(__file__).with_name("parity-cr")
work.mkdir(exist_ok=True)
cases = {
    "long-cr-run-interior": b">one\nACGT" + b"\r" * 37 + b"X\n>two\nTTAA\n",
    "long-crlf-run-interior": b">one\nACGT" + b"\r\n" * 11 + b"ACGT\n",
    "long-trailing-cr-run-eof": b">one\nACGT" + b"\r" * 41,
    "long-trailing-crlf-run": b">one\nACGT" + b"\r" * 9 + b"\n>two\nTT\n",
    "crlf-spans-boundary": b">one\r\nAC GT\r\nAC\tGT\r\n>two\r\nTT\r\n",
}
failures = 0
for name, payload in cases.items():
    path = work / f"{name}.fa"
    path.write_bytes(payload)
    expected = {k: (e.length, e.offset, e.line_width, e.line_bytes) for k, e in OLD.index_fasta(path).entries.items()}
    for chunk in (1, 2, 3, 4, 5, 7, 8, 11, 16, 64):
        fasta_stream._INDEX_CHUNK = chunk
        try:
            actual = {k: (e.length, e.offset, e.line_width, e.line_bytes) for k, e in fasta_stream.index_fasta(path).entries.items()}
        finally:
            fasta_stream._INDEX_CHUNK = 1 << 20
        if actual != expected:
            failures += 1
            print("MISMATCH", name, chunk, expected, actual)
print("cr_run_checks", len(cases) * 10, "failures", failures)
raise SystemExit(1 if failures else 0)
