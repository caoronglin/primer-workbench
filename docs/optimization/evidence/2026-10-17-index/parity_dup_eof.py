from pathlib import Path
from old_impl import load_old_module
from primer3.web.genome import fasta_stream

OLD = load_old_module()
path = Path(__file__).with_name("dup-eof.fa")
path.write_bytes(b">one\nACGT\n>two\nTTTT\n>one\nAAAA\n")
def outcome(fn):
    try:
        fn(path)
        return "no error"
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
expected = outcome(OLD.index_fasta)
failures = 0
for chunk in (1, 2, 3, 5, 16):
    fasta_stream._INDEX_CHUNK = chunk
    actual = outcome(fasta_stream.index_fasta)
    if actual != expected:
        failures += 1
        print("MISMATCH", chunk, expected, actual)
fasta_stream._INDEX_CHUNK = 1 << 20
print("expected:", expected)
print("dup_eof_failures", failures)
raise SystemExit(1 if failures else 0)
