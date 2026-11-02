#!/usr/bin/env python
"""A/B equivalence probe: frozen pre-change uploads.py vs the fused module.

For every payload shape the two modules are driven through the *same* public
entry points (``save_stream`` and the chunked ``init_upload``/``write_chunk``/
``complete_upload`` sequence) and every observable is compared:

  * returned result dict (minus ``stored_path``, which embeds the per-run root);
  * the exception type and the exact message a caller would see;
  * the stored payload bytes and the upload directory tree that survives a
    failure (residue);
  * ``detected_format`` / validation-shaped fields.

Run from the repo root:

    .venv/bin/python .tool-tmp/upload-validate-fusion/equivalence_probe.py
"""
from __future__ import annotations

import gzip
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRATCH = HERE / "scratch-equivalence"
ACGT = bytes(b"ACGT"[value & 3] for value in range(256))


def load_module(source: Path, module_name: str):
    import primer3.web.storage  # noqa: F401  # parent package for relative imports

    spec = importlib.util.spec_from_file_location(module_name, source)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def fasta(records: int = 3, per_record_lines: int = 4) -> bytes:
    out = bytearray()
    for record in range(records):
        out += f">chr{record} test record\n".encode()
        for line in range(per_record_lines):
            out += (bytes(ACGT[(record + line + i) % 4] for i in range(60)) + b"\n")
    return bytes(out)


FASTA_LOWER = b">chr1 lower case\n" + b"acgtacgtacgt\n" * 5
FASTA_COMMENT = b";legacy comment\n>chr1 mixed\nACGT\n;another\nACGTACGT\n"
FASTA_EMPTY = b""
FASTA_HEADER_ONLY = b">chr1 only a header\n"
FASTA_NO_SEQ = b">chr1 a\n>chr2 b\nACGT\n"
FASTA_BAD_BASE = b">chr1 a\nACGTX\n"
FASTA_BEFORE_HEADER = b"ACGT\n>chr1 a\nACGT\n"
BED_OK = b"track name=x\nchr1\t0\t100\nchr1\t10\t20\tfeat\t5\t+\n"
BED_BAD = b"chr1\t0\t100\nchr1\tzz\t20\n"
BED_EMPTY = b"\n\n"
GFF3_OK = (
    b"##gff-version 3\n"
    b"chr1\tsrc\tgene\t1\t100\t.\t+\t.\tID=g1;Name=gene 1\n"
)
GFF3_BAD = b"chr1\tsrc\tgene\t1\t100\t.\t+\t.\n"
GFF3_EMBEDDED_FASTA = (
    b"##gff-version 3\n"
    b"chr1\tsrc\tgene\t1\t100\t.\t+\t.\tID=g1\n"
    b"##FASTA\n"
    b">chr1\nACGTACGT\n"
)
GFF3_EMBEDDED_BAD = (
    b"##gff-version 3\n"
    b"chr1\tsrc\tgene\t1\t100\t.\t+\t.\tID=g1\n"
    b"##FASTA\n"
    b">chr1\nACGT?!?\n"
)
GTF_OK = b'chr1\tsrc\texon\t1\t100\t.\t+\t.\tgene_id "g"; transcript_id "t";\n'
GTF_BAD = b"chr1\tsrc\texon\t1\t100\t.\t+\t.\tgene_id g; transcript_id\n"
LONG_LINE = b">chr1 long\n" + b"ACGT" * 300_000 + b"\n"


def gzip_bytes(payload: bytes, level: int = 1) -> bytes:
    return gzip.compress(payload, compresslevel=level)


def multi_member_gzip(payload: bytes) -> bytes:
    """Two concatenated gzip members, both written by :mod:`gzip`."""
    buffer = io.BytesIO()
    for offset in range(0, len(payload), max(1, len(payload) // 2)):
        with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as member:
            member.write(payload[offset:offset + max(1, len(payload) // 2)])
    return buffer.getvalue()


def bgzf_bytes(payload: bytes) -> bytes:
    from tests.test_p1_bgzf import _bgzf_bytes

    return _bgzf_bytes(payload)


CASES: list[dict] = [
    # name, filename, content_type, format_hint, packed bytes, plain bytes
    {"name": "fasta", "filename": "genome.fasta.gz", "ct": "application/gzip",
     "hint": "fasta", "plain": fasta()},
    {"name": "fasta-many-records", "filename": "genome.fa.gz", "ct": "application/gzip",
     "hint": None, "plain": fasta(records=40, per_record_lines=9)},
    {"name": "fasta-lower", "filename": "genome.fna.gz", "ct": None,
     "hint": "fasta", "plain": FASTA_LOWER},
    {"name": "fasta-comments", "filename": "genome.fas.gz", "ct": None,
     "hint": None, "plain": FASTA_COMMENT},
    {"name": "fasta-empty", "filename": "empty.fasta.gz", "ct": "application/gzip",
     "hint": "fasta", "plain": FASTA_EMPTY},
    {"name": "fasta-header-only", "filename": "header.fasta.gz", "ct": "application/gzip",
     "hint": "fasta", "plain": FASTA_HEADER_ONLY},
    {"name": "fasta-no-seq", "filename": "noseq.fasta.gz", "ct": "application/gzip",
     "hint": "fasta", "plain": FASTA_NO_SEQ},
    {"name": "fasta-bad-base", "filename": "badbase.fasta.gz", "ct": "application/gzip",
     "hint": "fasta", "plain": FASTA_BAD_BASE},
    {"name": "fasta-before-header", "filename": "noheader.fasta.gz", "ct": "application/gzip",
     "hint": "fasta", "plain": FASTA_BEFORE_HEADER},
    {"name": "fasta-long-line", "filename": "long.fasta.gz", "ct": "application/gzip",
     "hint": "fasta", "plain": LONG_LINE},
    {"name": "fasta-empty-plain-branch", "filename": "empty.fasta", "ct": "text/plain",
     "hint": "fasta", "plain": FASTA_EMPTY},
    {"name": "fasta-plain-branch", "filename": "genome.fasta", "ct": "text/plain",
     "hint": "fasta", "plain": fasta(records=2)},
    {"name": "bed", "filename": "features.bed.gz", "ct": "application/gzip",
     "hint": "bed", "plain": BED_OK},
    {"name": "bed-bad", "filename": "bad.bed.gz", "ct": "application/gzip",
     "hint": "bed", "plain": BED_BAD},
    {"name": "bed-empty", "filename": "none.bed.gz", "ct": "application/gzip",
     "hint": "bed", "plain": BED_EMPTY},
    {"name": "bed-plain-branch", "filename": "features.bed", "ct": "text/bed",
     "hint": "bed", "plain": BED_OK},
    {"name": "gff3", "filename": "genes.gff3.gz", "ct": "application/gzip",
     "hint": "gff3", "plain": GFF3_OK},
    {"name": "gff3-bad", "filename": "genes.gff3.gz", "ct": "application/gzip",
     "hint": "gff3", "plain": GFF3_BAD},
    {"name": "gff3-embedded-fasta", "filename": "genes.gff3.gz", "ct": "application/gzip",
     "hint": "gff3", "plain": GFF3_EMBEDDED_FASTA},
    {"name": "gff3-embedded-bad-fasta", "filename": "genes.gff3.gz", "ct": "application/gzip",
     "hint": "gff3", "plain": GFF3_EMBEDDED_BAD},
    {"name": "gtf", "filename": "refseq.gtf.gz", "ct": "application/gzip",
     "hint": "gtf", "plain": GTF_OK},
    {"name": "gtf-bad", "filename": "refseq.gtf.gz", "ct": "application/gzip",
     "hint": "gtf", "plain": GTF_BAD},
    {"name": "gzip-no-format-claim", "filename": "blob.gz", "ct": "application/gzip",
     "hint": None, "plain": fasta(records=2)},
    {"name": "gzip-mime-only", "filename": "blob.bin", "ct": "application/gzip",
     "hint": None, "plain": fasta(records=2)},
    {"name": "gzip-suffix-only-no-ct", "filename": "blob.gz", "ct": None,
     "hint": None, "plain": fasta(records=2)},
    {"name": "gzip-no-format-claim-invalid", "filename": "blob.gz", "ct": "application/gzip",
     "hint": None, "plain": FASTA_BAD_BASE},
    {"name": "multi-member-gzip", "filename": "genome.fasta.gz", "ct": "application/gzip",
     "hint": "fasta", "plain": fasta(records=2), "multi_member": True},
    {"name": "corrupt-truncated", "filename": "broken.fasta.gz", "ct": "application/gzip",
     "hint": "fasta", "plain": fasta(), "corrupt": "truncate"},
    {"name": "corrupt-tail", "filename": "broken.fasta.gz", "ct": "application/gzip",
     "hint": "fasta", "plain": fasta(), "corrupt": "flip"},
    {"name": "not-gzip-at-all", "filename": "lying.fasta.gz", "ct": "application/gzip",
     "hint": "fasta", "plain": None, "raw": b"this is definitely not a gzip stream"},
    {"name": "bgzf", "filename": "genome.fa.bgz", "ct": "application/gzip",
     "hint": "fasta", "plain": fasta(records=2), "bgzf": True},
    {"name": "bgzf-bad-content", "filename": "genome.fa.bgz", "ct": "application/gzip",
     "hint": "fasta", "plain": FASTA_BAD_BASE, "bgzf": True},
    {"name": "bgzf-corrupt", "filename": "genome.fa.bgz", "ct": "application/gzip",
     "hint": "fasta", "plain": fasta(records=2), "bgzf": True, "corrupt": "flip"},
]


def packed_for(case: dict) -> bytes:
    if "raw" in case:
        return case["raw"]
    plain = case["plain"]
    if case.get("bgzf"):
        data = bgzf_bytes(plain)
    elif case.get("multi_member"):
        data = multi_member_gzip(plain)
    else:
        data = gzip_bytes(plain)
    if case.get("corrupt") == "truncate":
        return data[: len(data) // 2]
    if case.get("corrupt") == "flip":
        mutable = bytearray(data)
        mutable[len(mutable) // 2] ^= 0xFF
        mutable[len(mutable) // 3] ^= 0x5A
        return bytes(mutable)
    return data


UUID_RE = __import__("re").compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
)


def scrub(value):
    """Replace per-run identifiers (upload ids, upload dirs) with a constant."""
    if isinstance(value, str):
        return UUID_RE.sub("<uuid>", value)
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, dict):
        return {
            key: ("<uuid>" if key == "upload_id" else scrub(item))
            for key, item in value.items()
        }
    return value


def normalise(result: dict | None, root: Path) -> dict:
    if result is None:
        return {}
    copy = dict(result)
    stored = copy.get("stored_path")
    if isinstance(stored, str):
        copy["stored_path"] = str(Path(stored).relative_to(root))
    return copy


def run_case(module, case: dict, via: str, env_overrides: dict) -> dict:
    root = SCRATCH / f"{via}-{case['name']}"
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    previous = {key: os.environ.get(key) for key in env_overrides}
    os.environ.update(env_overrides)
    try:
        os.environ["PRIMER_DATA_DIR"] = str(root / "data")
        storage = module.UploadStorage(root / "uploads")
        packed = packed_for(case)
        outcome: dict
        try:
            if via == "save_stream":
                result = storage.save_stream(
                    case["filename"], io.BytesIO(packed), case["ct"], case["hint"]
                )
            else:
                init = storage.init_upload(
                    case["filename"], len(packed), case["ct"], case["hint"]
                )
                storage.write_chunk(init["upload_id"], 0, packed)
                result = storage.complete_upload(init["upload_id"])
            stored = Path(result["stored_path"])
            outcome = {
                "result": normalise(result, root),
                "stored_sha_prefix": result["file_hash"][:16],
                "stored_bytes_sha": __import__("hashlib").sha256(stored.read_bytes()).hexdigest(),
                "stored_size": stored.stat().st_size,
                "raised": None,
            }
        except BaseException as exc:  # noqa: BLE001 - the exception is the observation
            outcome = {
                "result": None,
                "raised": [type(exc).__name__, str(exc)],
                "status_code": getattr(exc, "status_code", None),
                "error_code": getattr(exc, "error_code", None),
                "details": getattr(exc, "details", None),
            }
        residue = sorted(
            str(path.relative_to(root))
            for path in root.rglob("*")
            if path.is_file()
        )
        outcome["residue"] = residue
        outcome["expanded_left"] = [
            name for name in residue if name.endswith(".decompressed")
        ]
        return outcome
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(root, ignore_errors=True)


ENVIRONMENTS = {
    "default": {},
    "tiny-budget": {
        "PRIMER_MAX_PARSE_SIZE": "1024",
        "PRIMER_MAX_EXPANDED_SIZE": "2048",
        "PRIMER_MAX_COMPRESSION_RATIO": "1000",
    },
    "ratio-budget": {
        "PRIMER_MAX_PARSE_SIZE": str(1024 * 1024),
        "PRIMER_MAX_EXPANDED_SIZE": str(64 * 1024 * 1024),
        "PRIMER_MAX_COMPRESSION_RATIO": "3",
    },
}


def main() -> int:
    sys.path.insert(0, str(Path.cwd()))
    baseline = load_module(HERE / "uploads_baseline.py", "primer3.web.storage.uploads_baseline")
    import primer3.web.storage.uploads as fused

    sys.path.insert(0, str(Path.cwd() / "tests"))
    SCRATCH.mkdir(parents=True, exist_ok=True)
    mismatches: list[dict] = []
    checks = 0
    for environment_name, overrides in ENVIRONMENTS.items():
        for case in CASES:
            for via in ("save_stream", "chunked"):
                before = run_case(baseline, case, f"baseline-{via}", overrides)
                after = run_case(fused, case, f"fused-{via}", overrides)
                checks += 1
                if scrub(before) != scrub(after):
                    mismatches.append({
                        "environment": environment_name,
                        "case": case["name"],
                        "via": via,
                        "before": before,
                        "after": after,
                    })
    payload = {"checks": checks, "mismatches": mismatches}
    print(json.dumps({"checks": checks, "mismatch_count": len(mismatches)}, indent=2))
    for mismatch in mismatches:
        print(json.dumps(mismatch, indent=2))
    output = HERE / "equivalence-results.json"
    output.write_text(json.dumps(payload, indent=2))
    print(f"wrote {output}")
    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
