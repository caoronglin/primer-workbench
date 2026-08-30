import errno
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from primer3.web.errors import ValidationError
from primer3.web.services import bowtie_service
from primer3.web.services.bowtie_service import (
    _INDEX_BUILD_MARKER,
    BowtieService,
    _cleanup_abandoned_index_builds,
    _index_directory_lock,
    _is_windows_lock_contention,
    _marker_owner_is_running,
    _safe_sequence,
)


def hit(seqid, start, end, strand, mismatches=0):
    return {
        "seqid": seqid,
        "start": start,
        "end": end,
        "strand": strand,
        "mismatches": mismatches,
        "three_prime_mismatch": False,
    }


def test_bowtie_rejects_unsupported_primer_characters():
    with pytest.raises(ValidationError, match="unsupported"):
        _safe_sequence("ACGTACGTX", "left primer")


def test_primer_score_table_and_three_prime_penalty():
    primer = "A" * 20
    assert [
        BowtieService._score_primer(primer, [hit("chr1", i * 30, i * 30 + 20, "+", i)])['score']
        for i in range(4)
    ] == [100.0, 80.0, 55.0, 25.0]

    terminal = hit("chr1", 0, 20, "+", 1)
    terminal["three_prime_mismatch"] = True
    assert BowtieService._score_primer(primer, [terminal])["score"] == 70.0


def test_primer_score_caps_additional_best_stratum_penalty():
    hits = [hit("chr1", index * 30, index * 30 + 20, "+", 0) for index in range(10)]
    scored = BowtieService._score_primer("A" * 20, hits)
    assert scored["best_hit_count"] == 10
    assert scored["multiplicity_penalty"] == 30.0
    assert scored["score"] == 70.0


def test_amplicon_uses_product_span_threshold_inclusive():
    left = [hit("chr1", 0, 20, "+")]
    right_at_threshold = [hit("chr1", 9_980, 10_000, "-")]
    right_over_threshold = [hit("chr1", 10_000, 10_020, "-")]
    at = BowtieService._build_amplicons(left, right_at_threshold, 100, 80, 10)[0]
    over = BowtieService._build_amplicons(left, right_over_threshold, 100, 80, 10)[0]
    assert at["distance"] == 10_000 - 0 + 1
    assert at["divisor"] == 4.0
    assert over["divisor"] == 4.0


def test_amplicon_exact_10000_product_span_uses_divisor_two():
    left = [hit("chr1", 0, 20, "+")]
    right = [hit("chr1", 9_979, 9_999, "-")]
    amplicon = BowtieService._build_amplicons(left, right, 100, 80, 10)[0]
    assert amplicon["distance"] == 10_000
    assert amplicon["divisor"] == 2.0
    assert amplicon["score"] == 90.0


def test_reverse_hit_annotation_compares_in_primer_orientation():
    hit_data = hit("chr1", 10, 14, "-")
    BowtieService._annotate_hit(hit_data, "AAGC", "GCTT")
    assert hit_data["mismatches"] == 0
    assert hit_data["mismatch_positions"] == []
    assert hit_data["three_prime_seed_length"] == 4
    assert hit_data["three_prime_seed_exact"] is True
    assert hit_data["seq"] == "GCTT"


def test_amplicon_reports_on_target_and_off_target_evidence_without_changing_score():
    left = [hit("chr1", 100, 120, "+"), hit("chr1", 500, 520, "+")]
    right = [hit("chr1", 180, 200, "-"), hit("chr1", 580, 600, "-")]
    amplicons = BowtieService._build_amplicons(
        left,
        right,
        100,
        100,
        10,
        expected={"seqid": "chr1", "left_start": 100, "right_end": 200, "size": 101},
    )
    assert amplicons[0]["target_class"] == "on_target"
    assert amplicons[0]["on_target"] is True
    assert amplicons[0]["size_matches_expected"] is True
    assert amplicons[1]["target_class"] == "off_target"
    assert amplicons[1]["on_target"] is False
    assert amplicons[0]["score"] == 100.0


def test_sam_parser_keeps_only_full_length_mapped_reads():
    sam = "\n".join([
        "@HD\tVN:1.0\tSO:unsorted",
        "q1\t0\tchr1\t11\t255\t4M\t*\t0\t0\tAAGC\tIIII\tNM:i:1",
        "q1\t4\t*\t0\t0\t*\t*\t0\t0\t*\t*",
        "q1\t0\tchr1\t20\t255\t3M\t*\t0\t0\tAAGC\tIIII\tNM:i:0",
    ])
    parsed = BowtieService._parse_sam(sam, {"q1": 4}, 100)
    assert len(parsed["q1"]) == 1
    assert parsed["q1"][0]["start"] == 10
    assert parsed["q1"][0]["end"] == 14


def test_sam_parser_and_report_expose_site_limit_truncation():
    sam = "\n".join([
        "pair1_left\t0\tchr1\t11\t255\t4M\t*\t0\t0\tAAGC\tIIII\tNM:i:0",
        "pair1_left\t0\tchr1\t21\t255\t4M\t*\t0\t0\tAAGC\tIIII\tNM:i:0",
        "pair1_right\t16\tchr1\t31\t255\t4M\t*\t0\t0\tGCTA\tIIII\tNM:i:0",
    ])
    parsed = BowtieService._parse_sam(sam, {"pair1_left": 4, "pair1_right": 4}, 1)
    assert len(parsed["pair1_left"]) == 1
    assert parsed["pair1_left"].truncated is True
    assert parsed["pair1_right"].truncated is False
    parsed["pair1_left"].append(hit("chr1", 20, 24, "+"))

    reports = BowtieService()._make_reports(
        [{"pair_id": "candidate-1", "left_seq": "AAGC", "right_seq": "GCTA"}],
        parsed,
        {"pair1_left": "AAGC", "pair1_right": "GCTA"},
        lambda _hit: "AAGC",
        site_limit=1,
    )
    assert reports[0]["left_hits_truncated"] is True
    assert reports[0]["right_hits_truncated"] is False
    assert reports[0]["amplicons_truncated"] is True


def test_index_ready_accepts_large_ebwtl_sidecars(tmp_path):
    prefix = tmp_path / "genome"
    manifest = tmp_path / "manifest.json"
    source = {"size": 12, "mtime_ns": 34}
    manifest.write_text(json.dumps({"source": source}), encoding="utf-8")
    for suffix in ("1", "2", "3", "4", "rev.1", "rev.2"):
        (tmp_path / f"genome.{suffix}.ebwtl").write_bytes(b"index")

    assert BowtieService._index_ready(tmp_path, prefix, manifest, source) is True


def test_bowtie_report_keeps_stable_pair_id():
    service = BowtieService()
    pairs = [{"pair_id": "candidate-9", "left_seq": "AAGC", "right_seq": "GCTA"}]
    hits = {
        "pair1_left": [hit("chr1", 10, 14, "+")],
        "pair1_right": [hit("chr1", 30, 34, "-")],
    }
    reports = service._make_reports(
        pairs,
        hits,
        {"pair1_left": "AAGC", "pair1_right": "GCTA"},
        lambda _hit: "AAGC",
        site_limit=10,
    )
    assert reports[0]["pair_id"] == "candidate-9"
    assert reports[0]["pair_index"] == 0


def test_bowtie_hit_exposes_uncalibrated_binding_risk():
    class Runner:
        def calc_heterodimer(self, _primer, _target):
            return {"dg": -10_000.0}

    annotated = BowtieService._annotate_hit(
        hit("chr1", 10, 20, "+"), "AACCGGTTAA", "AACCGGTTAA", Runner()
    )
    assert annotated["binding_risk"]["extendable"] is True
    assert annotated["binding_risk"]["pentamer_dg_kcal_per_mol"] == -10.0
    assert annotated["binding_risk"]["calibrated"] is False


def test_bowtie_normalizes_p1_defaults_and_bounds():
    service = BowtieService()
    assert service._normalise_params({})["max_mismatches"] == 3
    assert service._normalise_params({"max_mismatches": 1})["max_mismatches"] == 1
    assert service._normalise_params({"max_mismatches": 99})["max_mismatches"] == 3
    assert service._normalise_params({})["max_amplicon_length"] == 2000


def test_bowtie_allows_touching_primer_boundary_and_respects_product_cap():
    left = [hit("chr1", 0, 20, "+")]
    right = [hit("chr1", 20, 1999, "-")]
    assert len(BowtieService._build_amplicons(left, right, 100, 100, 10, max_amplicon_length=2000)) == 1
    over_cap = [hit("chr1", 20, 2000, "-")]
    assert BowtieService._build_amplicons(left, over_cap, 100, 100, 10, max_amplicon_length=2000) == []


def test_bowtie_index_cleanup_removes_only_explicitly_abandoned_builds(tmp_path, monkeypatch):
    stale = tmp_path / "bowtie-index-stale"
    stale.mkdir()
    stale_pid = 987_654
    (stale / _INDEX_BUILD_MARKER).write_text(json.dumps({"pid": stale_pid}), encoding="utf-8")
    monkeypatch.setattr(bowtie_service, "_pid_is_running", lambda pid: pid == os.getpid())

    active = tmp_path / "bowtie-index-active"
    active.mkdir()
    (active / _INDEX_BUILD_MARKER).write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")

    legacy = tmp_path / "bowtie-index-legacy"
    legacy.mkdir()
    malformed = tmp_path / "bowtie-index-malformed"
    malformed.mkdir()
    (malformed / _INDEX_BUILD_MARKER).write_text("not-json", encoding="utf-8")

    _cleanup_abandoned_index_builds(tmp_path)

    assert not stale.exists()
    assert active.is_dir()
    assert legacy.is_dir()
    assert malformed.is_dir()


def test_bowtie_marker_rejects_recycled_pid_identity(monkeypatch):
    monkeypatch.setattr(bowtie_service, "_pid_is_running", lambda _pid: True)
    monkeypatch.setattr(bowtie_service, "_process_start_identity", lambda _pid: "new-start")

    assert not _marker_owner_is_running({"pid": 123, "process_start": "old-start"})


def test_bowtie_pid_check_retains_permission_denied_owner(monkeypatch):
    def deny(_pid, _signal):
        raise PermissionError

    monkeypatch.setattr(bowtie_service.os, "kill", deny)

    assert bowtie_service._pid_is_running(123)


def test_bowtie_windows_lock_retries_only_contention_errors():
    assert _is_windows_lock_contention(OSError(errno.EACCES, "locked"))
    assert _is_windows_lock_contention(OSError(errno.EAGAIN, "try again"))
    assert not _is_windows_lock_contention(OSError(errno.EIO, "I/O failure"))


def test_bowtie_index_build_records_owner_marker_before_launch(tmp_path, monkeypatch):
    fasta = tmp_path / "reference.fa"
    fasta.write_text(">chr1\nACGTACGT\n", encoding="utf-8")
    directory = tmp_path / "bowtie_index"
    observed = {}

    def fake_run(args, **_kwargs):
        temp_prefix = Path(args[-1])
        marker = json.loads((temp_prefix.parent / _INDEX_BUILD_MARKER).read_text(encoding="utf-8"))
        observed["marker"] = marker
        for suffix in ("1", "2", "3", "4", "rev.1", "rev.2"):
            (temp_prefix.parent / f"genome.{suffix}.ebwt").write_bytes(b"index")
        return subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr("primer3.web.services.bowtie_service.subprocess.run", fake_run)

    prefix = BowtieService()._build_index(fasta, directory, Path("bowtie-build"))

    assert observed["marker"]["pid"] == os.getpid()
    assert observed["marker"]["process_start"] == bowtie_service._process_start_identity(os.getpid())
    assert prefix == directory / "genome"
    assert (directory / "manifest.json").is_file()
    assert not list(directory.glob("bowtie-index-*"))


def test_bowtie_index_build_uses_capped_configured_thread_count(tmp_path, monkeypatch):
    fasta = tmp_path / "reference.fa"
    fasta.write_text(">chr1\nACGTACGT\n", encoding="utf-8")
    directory = tmp_path / "bowtie_index"
    monkeypatch.setenv("PRIMER_BOWTIE_BUILD_THREADS", "8")
    monkeypatch.setattr(bowtie_service.os, "cpu_count", lambda: 2)
    observed = {}

    def fake_run(args, **_kwargs):
        observed["args"] = args
        temp_prefix = Path(args[-1])
        for suffix in ("1", "2", "3", "4", "rev.1", "rev.2"):
            (temp_prefix.parent / f"genome.{suffix}.ebwt").write_bytes(b"index")
        return subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(bowtie_service.subprocess, "run", fake_run)

    BowtieService()._build_index(fasta, directory, Path("bowtie-build"))

    assert observed["args"][:5] == ["bowtie-build", "-f", "--threads", "2", str(fasta)]


def test_bowtie_index_marker_write_failure_never_launches_builder(tmp_path, monkeypatch):
    fasta = tmp_path / "reference.fa"
    fasta.write_text(">chr1\nACGTACGT\n", encoding="utf-8")
    directory = tmp_path / "bowtie_index"
    original_write_text = Path.write_text
    launched = False

    def fail_marker_write(path, text, *args, **kwargs):
        if path.name == _INDEX_BUILD_MARKER:
            raise OSError("simulated marker write failure")
        return original_write_text(path, text, *args, **kwargs)

    def fake_run(*_args, **_kwargs):
        nonlocal launched
        launched = True
        raise AssertionError("builder must not run without an owner marker")

    monkeypatch.setattr(Path, "write_text", fail_marker_write)
    monkeypatch.setattr(bowtie_service.subprocess, "run", fake_run)

    with pytest.raises(OSError, match="marker write failure"):
        BowtieService()._build_index(fasta, directory, Path("bowtie-build"))

    assert not launched
    assert not list(directory.glob("bowtie-index-*"))


def test_bowtie_index_directory_lock_serializes_separate_processes(tmp_path):
    source_root = Path(__file__).resolve().parents[1]
    child_script = "\n".join(
        [
            "from pathlib import Path",
            "import sys",
            "from primer3.web.services.bowtie_service import _index_directory_lock",
            "with _index_directory_lock(Path(sys.argv[1])):",
            '    print("locked", flush=True)',
            "    sys.stdin.readline()",
        ]
    )
    child = subprocess.Popen(
        [sys.executable, "-c", child_script, str(tmp_path)],
        cwd=source_root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    acquired = threading.Event()

    def acquire_in_parent():
        with _index_directory_lock(tmp_path):
            acquired.set()

    try:
        assert child.stdout is not None
        assert child.stdout.readline().strip() == "locked"
        waiting = threading.Thread(target=acquire_in_parent)
        waiting.start()
        assert not acquired.wait(0.1)
        assert child.stdin is not None
        child.stdin.write("\n")
        child.stdin.flush()
        assert acquired.wait(5)
        waiting.join(5)
        assert not waiting.is_alive()
        assert child.wait(5) == 0
    finally:
        if child.poll() is None:
            if child.stdin is not None:
                child.stdin.write("\n")
                child.stdin.flush()
            child.terminate()
            child.wait(5)


@pytest.mark.skipif(os.name == "nt", reason="fixture uses a POSIX executable script")
def test_bowtie_build_serializes_concurrent_processes(tmp_path):
    fasta = tmp_path / "reference.fa"
    fasta.write_text(">chr1\nACGTACGT\n", encoding="utf-8")
    directory = tmp_path / "bowtie_index"
    builder = tmp_path / "fake-bowtie-build"
    builder.write_text(
        """#!/usr/bin/env python3
from pathlib import Path
import sys
import time

prefix = Path(sys.argv[-1])
with (prefix.parent.parent / "build-count.txt").open("a", encoding="utf-8") as output:
    output.write("build\\n")
    output.flush()
# Make a second process overlap if it ignores the directory lock.
time.sleep(0.25)
for suffix in ("1", "2", "3", "4", "rev.1", "rev.2"):
    prefix.with_name(f"{prefix.name}.{suffix}.ebwt").write_bytes(b"index")
""",
        encoding="utf-8",
    )
    builder.chmod(0o755)
    source_root = Path(__file__).resolve().parents[1]
    worker = "\n".join(
        [
            "from pathlib import Path",
            "import sys",
            "from primer3.web.services.bowtie_service import BowtieService",
            "BowtieService()._build_index(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))",
        ]
    )
    workers = [
        subprocess.Popen(
            [sys.executable, "-c", worker, str(fasta), str(directory), str(builder)],
            cwd=source_root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(2)
    ]

    for worker_process in workers:
        stdout, stderr = worker_process.communicate(timeout=10)
        assert worker_process.returncode == 0, stdout + stderr

    assert (directory / "build-count.txt").read_text(encoding="utf-8").splitlines() == ["build"]
    assert (directory / "manifest.json").is_file()
    assert (directory / "genome.1.ebwt").is_file()


def test_bowtie_index_timeout_is_actionable_and_leaves_no_partial_index(tmp_path, monkeypatch):
    fasta = tmp_path / "reference.fa"
    fasta.write_text(">chr1\nACGTACGT\n", encoding="utf-8")
    directory = tmp_path / "bowtie_index"
    monkeypatch.setenv("PRIMER_BOWTIE_BUILD_TIMEOUT_SECONDS", "17")
    observed_timeouts = []

    def fake_run(args, **kwargs):
        observed_timeouts.append(kwargs["timeout"])
        temp_prefix = Path(args[-1])
        if len(observed_timeouts) == 1:
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        for suffix in ("1", "2", "3", "4", "rev.1", "rev.2"):
            (temp_prefix.parent / f"genome.{suffix}.ebwt").write_bytes(b"index")
        return subprocess.CompletedProcess(args=args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(bowtie_service.subprocess, "run", fake_run)
    service = BowtieService()

    with pytest.raises(ValidationError, match="timed out after 17 seconds"):
        service._build_index(fasta, directory, Path("bowtie-build"))

    assert not (directory / "manifest.json").exists()
    assert not list(directory.glob("bowtie-index-*"))

    prefix = service._build_index(fasta, directory, Path("bowtie-build"))

    assert observed_timeouts == [17, 17]
    assert prefix == directory / "genome"
    assert (directory / "manifest.json").is_file()
