#!/usr/bin/env python3
"""Exercise a frozen carrier, not source imports, with a fresh data directory.

The harness uses only the Python standard library; the child has no checkout
cwd/PYTHONPATH/venv PATH. --archive additionally tests extraction of the actual
candidate. Report JSON is written even on failure; exit status is authoritative.
"""
from __future__ import annotations

import argparse
import http.cookiejar
import io
import json
import os
import re
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

SEQ = (
    "GGAGCGAGATCCCTCCAAAATCAAGTGGGGCGATGCTGGCGCTGAGTACGTCGTGGAGTCCACTGGCGTCTTC"
    "ACCACCATGGAGAAGGCTGGGGCTCATTTGCAGGGGGGAGCCAAAAGGGTCATCATCTCTGCCCCCTCTGCTGA"
    "TGCCCCCATGTTCCCGTATGACAACGAATTTGGCTACAGCAACAGGGTGGTGGACCTCATGGCCTACATGGCCT"
)


def extract_archive(archive: Path, destination: Path) -> Path:
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as source:
            for entry in source.infolist():
                target = (destination / entry.filename).resolve()
                if not target.is_relative_to(destination.resolve()):
                    raise ValueError("Unsafe ZIP member")
            source.extractall(destination)
    else:
        with tarfile.open(archive) as source:
            source.extractall(destination, filter="data")
    filename = "primer-backend.exe" if os.name == "nt" else "primer-backend"
    matches = [path for path in destination.rglob(filename) if path.is_file()]
    if len(matches) != 1:
        raise RuntimeError(f"Expected one frozen backend, found {len(matches)}")
    return matches[0]


def companion_invocations(internal: Path) -> dict[str, list[str]]:
    """Use valid calls, not C exit(-1) usage statuses (DWORD on Windows)."""
    return {
        "primer3_core": ["--about"],
        "ntdpal": [SEQ[:20], SEQ[:20], "g"],
        "ntthal": ["-path", str(internal / "primer3/src/libprimer3/primer3_config"),
                   "-s1", SEQ[:20], "-s2", SEQ[:20]],
        "oligotm": [SEQ[:20]],
        "amplicon3_core": [SEQ],
        "long_seq_tm_test": [SEQ, "0", "20"],
    }


def run(binary: Path, work: Path, checks: list) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PRIMER_")
           and k not in {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "CONDA_PREFIX", "LD_LIBRARY_PATH"}}
    env["PATH"] = str(Path(env.get("SystemRoot", "C:/Windows")) / "System32") if os.name == "nt" else "/usr/bin:/bin"
    env["PRIMER_DATA_DIR"] = str(work / "data")
    env["PRIMER_OPEN_BROWSER"] = "false"
    help_result = subprocess.run([str(binary), "--help"], cwd=work, env=env, capture_output=True, timeout=30)
    assert help_result.returncode == 0 and b"--port" in help_result.stdout, help_result
    checks.append({"name": "frozen_help", "status": "passed"})
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    base = f"http://127.0.0.1:{port}"

    def request(path, payload=None, content_type="application/json", raw=False):
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(base + path, data=data, headers={"Content-Type": content_type})
        try:
            with opener.open(req, timeout=60) as response:
                body = response.read()
                return body if raw else json.loads(body)
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"{path}: HTTP {error.code}: {error.read().decode(errors='replace')}") from error

    def job_result(job_id):
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            job = request(f"/api/v1/jobs/{job_id}")
            if job["status"] == "completed":
                return job["result"]
            if job["status"] in {"failed", "cancelled"}:
                raise RuntimeError(f"Job {job_id}: {job}")
            time.sleep(.1)
        raise TimeoutError(f"Job {job_id}")

    with (work / "server.log").open("wb") as log:
        process = subprocess.Popen([str(binary), "--host", "127.0.0.1", "--port", str(port), "--no-browser"],
                                   cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 60
            while True:
                if process.poll() is not None:
                    raise RuntimeError(f"Frozen server exited: {process.returncode}")
                try:
                    if request("/api/v1/ready").get("status") == "ready":
                        break
                except (OSError, RuntimeError, ValueError):
                    pass
                if time.monotonic() >= deadline:
                    raise TimeoutError("Frozen readiness")
                time.sleep(.2)
            assert request("/api/v1/health")["status"] == "ok"
            assert request("/api/v1/engine")["bindings_available"] is True
            checks.append({"name": "ready_health_native_bindings", "status": "passed"})
            html = request("/", raw=True).decode()
            assets = re.findall(r'(?:src|href)="([^"]+\.(?:js|css))"', html)
            assert assets, "No bundled frontend JS/CSS"
            for asset in assets:
                assert len(request(asset, raw=True)) > 20
            checks.append({"name": "embedded_web_assets", "status": "passed", "assets": assets})
            design = request("/api/v1/design", {"sequence": SEQ, "preset_id": "qpcr", "num_return": 2,
                                               "product_size_ranges": [[80, 250]]})
            assert design["status"] == "ok" and design["pair_count"] >= 1 and design["pairs"]
            primer = design["pairs"][0]["left_seq"]
            assert request("/api/v1/thermo", {"sequence": primer})["tm"] > 0
            checks.append({"name": "nonempty_design_and_thermo", "status": "passed", "pairs": design["pair_count"]})
            enzymes = request("/api/v1/cloning/enzymes")
            assert enzymes["engine"]["available"] and enzymes["enzymes"]
            digest = request("/api/v1/cloning/digest", {"sequence": "AAAAGAATTCTTTT", "enzymes": ["EcoRI"], "topology": "linear"})
            enzyme = digest["enzymes"][0]
            assert enzyme["name"] == "EcoRI" and enzyme["cut_count"] == 1
            assert enzyme["cuts"][0]["top_strand_cut"] == 5
            assert sum(fragment["length"] for fragment in enzyme["fragments"]) == 14
            checks.append({"name": "biopython_cloning", "status": "passed", "digest": digest})
            job = request("/api/v1/synthesis/optimize", {"input_kind": "protein", "sequence": "MKT", "seed": 7})
            synthesis = job_result(job["job_id"])
            # The public default appends a terminal stop; do not change that
            # scientific contract merely to make the package probe pass.
            assert synthesis["optimized_protein"] == "MKT*" and synthesis["protein_identical"], synthesis
            dna = synthesis["optimized_dna"]
            assert len(dna) == 12 and dna[:3] == "ATG" and dna[3:6] in {"AAA", "AAG"}
            assert dna[6:9] in {"ACT", "ACC", "ACA", "ACG"} and dna[9:] in {"TAA", "TAG", "TGA"}
            table_hash = synthesis["objective"]["codon_table_sha256"]
            assert table_hash == "5086d4fdfd4ec441d9e0ce0cb08e313a8d0396b6c767c6af97ebd62a0f373e86", table_hash
            checks.append({"name": "synthesis_csv_tables_and_translation", "status": "passed", "table_sha256": table_hash})
            workbook = request("/api/v1/analysis/export?format=xlsx", {"result": {"tm": 60, "sequence": primer}}, raw=True)
            with zipfile.ZipFile(io.BytesIO(workbook)) as source:
                assert source.testzip() is None and "xl/workbook.xml" in source.namelist()
                assert any(name.startswith("xl/worksheets/") for name in source.namelist())
            checks.append({"name": "xlsx_export", "status": "passed", "bytes": len(workbook)})
            boundary = "primer-portable-smoke-boundary"
            multipart = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="smoke.fa"\r\n'
                         f'Content-Type: text/plain\r\n\r\n>smoke\n{SEQ}\n\r\n--{boundary}--\r\n').encode()
            uploaded = request("/api/v1/genomes", multipart, f"multipart/form-data; boundary={boundary}")
            job_result(uploaded["index_job"]["job_id"])
            info = request(f'/api/v1/genomes/{uploaded["genome_id"]}')
            assert info["indexed"] is True
            region = request(f'/api/v1/genomes/{uploaded["genome_id"]}/region?seqid=smoke&position=20&upstream=5&downstream=5')
            assert region["sequence"] == SEQ[14:25]
            checks.append({"name": "multipart_upload_index_region", "status": "passed"})
        finally:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)

    internal = binary.parent / "_internal"
    suffix = ".exe" if os.name == "nt" else ""
    for name, arguments in companion_invocations(internal).items():
        companion = internal / "primer3/src/libprimer3" / (name + suffix)
        result = subprocess.run([str(companion), *arguments], input=b"", cwd=work, env=env, capture_output=True, timeout=15)
        assert result.returncode == 0 and result.stdout.strip(), (name, result.returncode, result.stderr.decode(errors="replace"))
        if name == "ntdpal":
            assert b"score=20.00" in result.stdout
        elif name == "oligotm":
            assert float(result.stdout) > 0
    checks.append({"name": "six_native_companions_load", "status": "passed"})
    archives = list((internal / "bin/blast").glob("*.gz"))
    assert len(archives) == 1, f"Expected one host BLAST archive: {archives}"
    blast_root = work / "blast"
    blast_root.mkdir()
    with tarfile.open(archives[0]) as source:
        source.extractall(blast_root, filter="data")
    blastn = next(blast_root.rglob("blastn" + suffix))
    makeblastdb = next(blast_root.rglob("makeblastdb" + suffix))
    reference = work / "reference.fa"
    reference.write_text(">ref\n" + SEQ + "\n")
    database = work / "blast-db"
    # The bundled BLAST must build a database and search it offline. How long
    # that takes depends on the host: a CI container that just unpacked the
    # archive and shares its CPU with another job needed well over 30 s, which
    # failed the check on a machine where the tool was working. The budget is
    # therefore configurable; the check itself is unchanged.
    blast_timeout = _blast_timeout()
    subprocess.run([str(makeblastdb), "-in", str(reference), "-dbtype", "nucl", "-out", str(database)],
                   cwd=work, env=env, check=True, capture_output=True, timeout=blast_timeout)
    hit = subprocess.run([str(blastn), "-query", str(reference), "-db", str(database), "-outfmt", "6",
                          "-task", "blastn-short", "-dust", "no"], cwd=work, env=env,
                         check=True, capture_output=True, timeout=blast_timeout)
    assert b"ref\tref" in hit.stdout, hit.stdout
    checks.append({"name": "bundled_blast_offline_index_and_search", "status": "passed"})


def _blast_timeout() -> int:
    """Wall-clock budget for the bundled BLAST steps of the frozen smoke test."""
    raw = os.environ.get("PRIMER_SMOKE_BLAST_TIMEOUT", "180")
    try:
        value = int(raw)
    except ValueError:
        value = 180
    return value if value > 0 else 180


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--binary", type=Path)
    group.add_argument("--archive", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = {"status": "failed", "platform": sys.platform, "checks": []}
    try:
        with tempfile.TemporaryDirectory(prefix="primer-portable-", dir=args.output.parent) as temp:
            work = Path(temp)
            binary = args.binary.resolve() if args.binary else extract_archive(args.archive.resolve(), work / "carrier")
            report["binary"] = binary.name
            try:
                run(binary, work, report["checks"])
            finally:
                log = work / "server.log"
                if log.exists():
                    args.output.with_suffix(".server.log").write_bytes(log.read_bytes())
        report["status"] = "passed"
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {error}"
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
