"""Bowtie 1 primer mismatch scoring and amplicon validation."""
from __future__ import annotations

import errno
import hashlib
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ..errors import ValidationError
from ..genome import index_source_matches, load_index, read_sequence
from ..genome.bgzf import plain_fasta_for_tools
from ..maintenance import WINDOW_CACHE_DIRNAME, prune_directory_cache
from ..primer3_adapter import get_runner
from ..repositories.upload_repository import UploadRepository, get_upload_repository
from ..settings import get_settings
from ..thermo.hybridization import binding_risk, dg_criterion_enabled
from .sequence_service import clean_sequence, reverse_complement

logger = logging.getLogger(__name__)

BOWTIE_VERSION = "1.3.1"
WINDOW_SIZE = 10_000
MAX_MISMATCHES = 3
MAX_PAIRS = 200
MAX_SYNC_PAIRS = 2_000
MAX_SITE_LIMIT = 100
REFERENCE_CACHE_LIMIT = 8_192
_SCORE_BY_MISMATCHES = {0: 100.0, 1: 80.0, 2: 55.0, 3: 25.0}
_INDEX_LOCK = threading.Lock()
_INDEX_BUILD_MARKER = ".primer3-index-build.json"
_INDEX_DIRECTORY_LOCK = ".primer3-index.lock"


def _pid_is_running(pid: int) -> bool:
    """Return whether a PID responds; permission denial is conservatively live.

    Callers that have a recorded Linux process-start identity must also verify
    it, because a PID alone can be recycled after the original builder exits.
    """
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _process_start_identity(pid: int) -> str | None:
    """Return a stable Linux process-start tick value when available."""
    try:
        _name, rest = Path(f"/proc/{pid}/stat").read_text(encoding="ascii").rsplit(")", 1)
        fields = rest.split()
        # /proc/<pid>/stat field 22 is starttime; fields starts at field 3.
        return fields[19] if len(fields) > 19 else None
    except (OSError, ValueError):
        return None


def _marker_owner_is_running(metadata: dict[str, Any]) -> bool:
    """Check marker ownership without trusting a recycled PID on Linux."""
    try:
        pid = int(metadata.get("pid", 0))
    except (TypeError, ValueError):
        return False
    if not _pid_is_running(pid):
        return False
    recorded_start = metadata.get("process_start")
    if recorded_start is None:
        # Markers written before this check stay conservative.
        return True
    current_start = _process_start_identity(pid)
    return current_start is None or current_start == str(recorded_start)


def _is_windows_lock_contention(exc: OSError) -> bool:
    """Limit Windows retrying to the lock/share violations from msvcrt."""
    winerror = getattr(exc, "winerror", None)
    if winerror is not None:
        return winerror in {32, 33}  # ERROR_SHARING_VIOLATION / ERROR_LOCK_VIOLATION
    return exc.errno in {errno.EACCES, errno.EAGAIN}


@contextmanager
def _index_directory_lock(directory: Path) -> Iterator[None]:
    """Serialize index construction across application processes."""
    lock_path = directory / _INDEX_DIRECTORY_LOCK
    with lock_path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            if not handle.read(1):
                handle.write(b"\0")
                handle.flush()
            while True:
                try:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if not _is_windows_lock_contention(exc):
                        raise
                    time.sleep(0.05)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _cleanup_abandoned_index_builds(directory: Path) -> None:
    """Remove only marked dirs whose recorded owner is no longer live.

    Callers hold `_index_directory_lock` before cleanup, so participating
    processes cannot race cleanup, construction, or publication. Legacy
    unmarked directories stay untouched for manual operator review.
    """
    for build_dir in directory.glob("bowtie-index-*"):
        marker = build_dir / _INDEX_BUILD_MARKER
        try:
            metadata = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, TypeError, ValueError):
            continue
        if not isinstance(metadata, dict) or _marker_owner_is_running(metadata):
            continue
        try:
            shutil.rmtree(build_dir)
        except OSError as exc:
            logger.warning(
                "Could not remove abandoned Bowtie index build directory %s: %s",
                build_dir,
                exc,
            )


class _TruncatableList(list[dict[str, Any]]):
    """List-compatible result that records whether a configured cap was hit."""

    def __init__(self):
        super().__init__()
        self.truncated = False


def _progress(job, **kwargs):
    if job is not None and hasattr(job, "progress"):
        job.progress.update(**kwargs)
    if job is not None and hasattr(job, "cancellation_token"):
        job.cancellation_token.check()


def _safe_sequence(value: Any, label: str) -> str:
    sequence = clean_sequence(str(value or ""))
    invalid = sorted(set(sequence) - {"A", "C", "G", "T", "N"})
    if invalid:
        invalid_text = ", ".join(invalid)
        raise ValidationError(f"{label} contains unsupported DNA character(s): {invalid_text}")
    if len(sequence) < 8:
        raise ValidationError(f"{label} must contain at least 8 DNA bases")
    return sequence


def _source_state(path: Path) -> dict[str, int]:
    stat = path.stat()
    return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


def _summarise_reports(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarise score results and keep target evidence separate from score."""
    return {
        "pair_count": len(reports),
        "scored_pairs": sum(1 for report in reports if report["pair_score"] > 0),
        "warning_pairs": sum(1 for report in reports if report["pair_score"] <= 0),
        "on_target_amplicons": sum(int(report.get("on_target_amplicon_count", 0)) for report in reports),
        "off_target_amplicons": sum(int(report.get("off_target_amplicon_count", 0)) for report in reports),
        "size_match_amplicons": sum(int(report.get("size_match_amplicon_count", 0)) for report in reports),
        "pairs_with_off_targets": sum(1 for report in reports if report.get("off_target_amplicon_count", 0) > 0),
        "pairs_with_on_target": sum(1 for report in reports if report.get("on_target_amplicon_count", 0) > 0),
        "truncated_hit_pairs": sum(
            1 for report in reports
            if report.get("left_hits_truncated")
            or report.get("right_hits_truncated")
            or report.get("amplicons_truncated")
        ),
    }


class BowtieService:
    """Resolve Bowtie 1 and score primer pairs against indexed references."""

    def __init__(self, upload_repo: UploadRepository | None = None):
        self._uploads = upload_repo or get_upload_repository()

    @staticmethod
    def _version(binary: Path) -> str:
        for args in (("--version",), ("-version",)):
            try:
                completed = subprocess.run(
                    [str(binary), *args], capture_output=True, text=True, timeout=10, check=False
                )
                text = f"{completed.stdout}\n{completed.stderr}"
                match = re.search(r"(?:bowtie(?:-build)?|version)\s*(?:version)?\s*([0-9]+\.[0-9]+(?:\.[0-9]+)?)", text, re.I)
                if match:
                    return match.group(1)
            except (OSError, subprocess.SubprocessError):
                continue
        return BOWTIE_VERSION

    @staticmethod
    def _binary_name() -> str:
        return "bowtie.exe" if platform.system() == "Windows" else "bowtie"

    @staticmethod
    def _build_name() -> str:
        return "bowtie-build.exe" if platform.system() == "Windows" else "bowtie-build"

    @staticmethod
    def _bundled_tool_roots() -> Iterator[Path]:
        """Yield the supported bin/ layouts for frozen and source builds."""
        roots: list[Path] = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(Path(meipass) / "bin" / "bowtie")
        source_root = Path(__file__).resolve().parents[3]
        roots.extend([source_root / "bin" / "bowtie", Path.cwd() / "bin" / "bowtie"])
        seen: set[Path] = set()
        for root in roots:
            for candidate in (root, root / "bin"):
                if candidate not in seen:
                    seen.add(candidate)
                    yield candidate
            if not root.is_dir():
                continue
            try:
                children = sorted(root.iterdir())
            except OSError:
                continue
            for child in children:
                if not child.is_dir():
                    continue
                for candidate in (child, child / "bin"):
                    if candidate not in seen:
                        seen.add(candidate)
                        yield candidate

    def _resolve_tools(self) -> tuple[Path, Path, str]:
        binary_name = self._binary_name()
        build_name = self._build_name()
        settings = get_settings()
        configured = os.getenv("PRIMER_BOWTIE_BIN") or settings.bowtie_bin
        configured_build = os.getenv("PRIMER_BOWTIE_BUILD") or settings.bowtie_build
        if configured:
            binary = Path(configured).expanduser()
            if binary.is_dir():
                binary = binary / binary_name
            builder = Path(configured_build).expanduser() if configured_build else binary.with_name(build_name)
            if builder.is_dir():
                builder = builder / build_name
            if binary.is_file() and builder.is_file():
                return binary, builder, "configured"

        for root in self._bundled_tool_roots():
            bundled_binary = root / binary_name
            bundled_builder = root / build_name
            if bundled_binary.is_file() and bundled_builder.is_file():
                return bundled_binary, bundled_builder, "bundled"

        system_binary = shutil.which("bowtie") or shutil.which(binary_name)
        system_builder = shutil.which("bowtie-build") or shutil.which(build_name)
        if system_binary and system_builder:
            return Path(system_binary), Path(system_builder), "system"

        # Development installs created by the documented Mamba command live in
        # the ignored project-local env/ prefix. Discover them automatically so
        # the backend can be started without manually exporting two variables.
        project_prefix = Path(__file__).resolve().parents[3] / "env" / "bowtie" / "bin"
        local_binary = project_prefix / binary_name
        local_builder = project_prefix / build_name
        if local_binary.is_file() and local_builder.is_file():
            return local_binary, local_builder, "project_mamba"
        raise ValidationError(
            "Bowtie 1 is unavailable. Install bowtie/bowtie-build, stage them under bin/bowtie, or set PRIMER_BOWTIE_BIN and PRIMER_BOWTIE_BUILD."
        )

    def availability(self) -> dict[str, Any]:
        """Return availability without building an index."""
        try:
            binary, builder, source = self._resolve_tools()
            return {
                "available": True,
                "source": source,
                "version": self._version(binary),
                "binary": str(binary),
                "builder": str(builder),
                "max_mismatches": MAX_MISMATCHES,
                "window_size": WINDOW_SIZE,
            }
        except ValidationError as exc:
            return {
                "available": False,
                "source": None,
                "version": None,
                "max_mismatches": MAX_MISMATCHES,
                "window_size": WINDOW_SIZE,
                "error": str(exc),
            }

    def index_status(self, genome_id: str) -> dict[str, Any]:
        """Return whether the reusable whole-genome index matches its FASTA."""
        fasta_path, genome_dir, _index = self._load_genome(genome_id)
        directory = genome_dir / "bowtie_index"
        manifest = directory / "manifest.json"
        source = _source_state(fasta_path)
        if not manifest.exists():
            return {"status": "missing", "scope": "whole_genome", "source": source}
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"status": "error", "scope": "whole_genome", "error": "Bowtie index manifest is unreadable."}
        if data.get("source") != source:
            return {"status": "stale", "scope": "whole_genome", "source": source}
        if not self._index_ready(directory, directory / "genome", manifest, source):
            return {"status": "missing", "scope": "whole_genome", "source": source}
        suffixes = ("1", "2", "3", "4", "rev.1", "rev.2")
        detected_format = next(
            (extension.lstrip(".") for extension in (".ebwt", ".ebwtl")
             if all((directory / f"genome.{suffix}{extension}").is_file() for suffix in suffixes)),
            "ebwt",
        )
        return {
            "status": "ready",
            "scope": "whole_genome",
            "source": source,
            "format": data.get("format") or detected_format,
        }

    def prepare_genome_index(self, genome_id: str, job=None) -> dict[str, Any]:
        """Build or validate the reusable whole-genome Bowtie index."""
        fasta_path, genome_dir, _index = self._load_genome(genome_id)
        bowtie, builder, source = self._resolve_tools()
        prefix = self._build_index(
            fasta_path,
            genome_dir / "bowtie_index",
            builder,
            job=job,
            label="whole-genome Bowtie index",
        )
        index_state = self.index_status(genome_id)
        return {
            "status": "ready",
            "engine": "Bowtie 1",
            "scope": "whole_genome",
            "source": source,
            "version": self._version(bowtie),
            "prefix": prefix.name,
            "format": index_state.get("format", "ebwt"),
        }

    @staticmethod
    def _index_ready(directory: Path, prefix: Path, manifest: Path, source: dict[str, int]) -> bool:
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if data.get("source") != source:
            return False
        suffixes = ("1", "2", "3", "4", "rev.1", "rev.2")
        # Bowtie 1 emits .ebwtl sidecars for large references and .ebwt for
        # smaller references. The basename remains the same for bowtie.
        return any(
            all((directory / f"{prefix.name}.{suffix}{extension}").is_file() for suffix in suffixes)
            for extension in (".ebwt", ".ebwtl")
        )

    def _build_index(self, fasta_path: Path, directory: Path, builder: Path, *, job=None, label="Bowtie index") -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        prefix = directory / "genome"
        manifest = directory / "manifest.json"
        source = _source_state(fasta_path)
        if self._index_ready(directory, prefix, manifest, source):
            return prefix

        with _INDEX_LOCK, _index_directory_lock(directory):
            if self._index_ready(directory, prefix, manifest, source):
                return prefix
            _cleanup_abandoned_index_builds(directory)
            settings = get_settings()
            build_threads = min(settings.bowtie_build_threads, max(1, os.cpu_count() or 1))
            _progress(
                job,
                stage="bowtie_index",
                message=f"Building {label} with {build_threads} Bowtie build threads",
                percent=15,
            )
            build_dir = Path(tempfile.mkdtemp(prefix="bowtie-index-", dir=str(directory)))
            try:
                (build_dir / _INDEX_BUILD_MARKER).write_text(
                    json.dumps({"pid": os.getpid(), "process_start": _process_start_identity(os.getpid())}),
                    encoding="utf-8",
                )
                temp_prefix = build_dir / "genome"
                timeout = settings.bowtie_build_timeout_seconds
                try:
                    # bowtie-build reads FASTA as text, so a BGZF genome is
                    # streamed to a temporary plain FASTA for the build only.
                    # Non-BGZF genomes (including synthetic window FASTAs) are
                    # passed through unchanged with no extra work.
                    with plain_fasta_for_tools(fasta_path) as tool_fasta:
                        completed = subprocess.run(
                            [str(builder), "-f", "--threads", str(build_threads), str(tool_fasta), str(temp_prefix)],
                            capture_output=True,
                            text=True,
                            timeout=timeout,
                            check=False,
                        )
                except subprocess.TimeoutExpired as exc:
                    raise ValidationError(
                        f"bowtie-build timed out after {timeout} seconds; "
                        "increase PRIMER_BOWTIE_BUILD_TIMEOUT_SECONDS for expected large references"
                    ) from exc
                if completed.returncode != 0:
                    detail = (completed.stderr or completed.stdout).strip()[-800:]
                    raise ValidationError(f"bowtie-build failed: {detail}")
                sidecars = list(build_dir.glob("genome.*.ebwt*"))
                suffixes = ("1", "2", "3", "4", "rev.1", "rev.2")
                variants = {
                    extension: {f"genome.{suffix}{extension}" for suffix in suffixes}
                    for extension in (".ebwt", ".ebwtl")
                }
                sidecar_names = {sidecar.name for sidecar in sidecars}
                variant = next((extension for extension, required in variants.items() if required.issubset(sidecar_names)), None)
                if variant is None:
                    raise ValidationError("bowtie-build did not produce a usable forward/reverse .ebwt/.ebwtl index")
                for old in directory.glob("genome.*.ebwt*"):
                    old.unlink(missing_ok=True)
                for sidecar in sidecars:
                    sidecar.replace(directory / sidecar.name)
                manifest.write_text(json.dumps({"source": source, "format": variant.lstrip(".")}, indent=2), encoding="utf-8")
            finally:
                shutil.rmtree(build_dir, ignore_errors=True)
        return prefix

    @staticmethod
    def _query_fasta(pairs: list[dict[str, Any]]) -> tuple[str, dict[str, str], dict[str, int]]:
        lines: list[str] = []
        sequences: dict[str, str] = {}
        lengths: dict[str, int] = {}
        for index, pair in enumerate(pairs):
            left = _safe_sequence(pair.get("left_sequence") or pair.get("left_seq"), f"Pair {index + 1} left primer")
            right = _safe_sequence(pair.get("right_sequence") or pair.get("right_seq"), f"Pair {index + 1} right primer")
            left_id, right_id = f"pair{index + 1}_left", f"pair{index + 1}_right"
            for query_id, sequence in ((left_id, left), (right_id, right)):
                sequences[query_id] = sequence
                lengths[query_id] = len(sequence)
                lines.extend([f">{query_id}", sequence])
        return "\n".join(lines) + "\n", sequences, lengths

    @staticmethod
    def _parse_sam(output: str, query_lengths: dict[str, int], site_limit: int) -> dict[str, list[dict[str, Any]]]:
        hits = {query_id: _TruncatableList() for query_id in query_lengths}
        for line in output.splitlines():
            if not line or line.startswith("@"):
                continue
            columns = line.split("\t")
            if len(columns) < 11:
                continue
            query_id = columns[0]
            if query_id not in query_lengths:
                continue
            try:
                flag = int(columns[1])
                position = int(columns[3])
                mapq = int(columns[4])
            except (TypeError, ValueError):
                continue
            if flag & 4 or position <= 0:
                continue
            query_length = query_lengths[query_id]
            cigar = columns[5]
            if cigar == "*" or not re.fullmatch(r"(?:\d+M)+", cigar):
                continue
            consumed = sum(int(count) for count in re.findall(r"(\d+)M", cigar))
            if consumed != query_length:
                continue
            nm = None
            for tag in columns[11:]:
                if tag.startswith("NM:i:"):
                    try:
                        nm = int(tag[5:])
                    except ValueError:
                        pass
            start = position - 1
            hit = {
                "seqid": columns[2],
                "start": start,
                "end": start + query_length,
                "strand": "-" if flag & 16 else "+",
                "mismatches": nm if nm is not None else 0,
                "bowtie_mismatches": nm,
                "mapq": mapq,
                "cigar": cigar,
            }
            if len(hits[query_id]) < site_limit:
                hits[query_id].append(hit)
            else:
                hits[query_id].truncated = True
        return hits

    @staticmethod
    def _annotate_hit(hit: dict[str, Any], primer: str, reference: str, runner=None) -> dict[str, Any]:
        # reference_reader returns exactly the hit-sized reference slice;
        # coordinates live on the hit only for reporting and do not need to
        # slice the already extracted sequence a second time.
        ref = str(reference or "").upper()
        oriented = reverse_complement(ref) if hit.get("strand") == "-" else ref
        mismatch_positions = [
            index for index, (base, target) in enumerate(zip(primer.upper(), oriented))
            if base != "N" and target != "N" and base != target
        ]
        if len(oriented) != len(primer):
            mismatch_positions.extend(range(min(len(oriented), len(primer)), max(len(oriented), len(primer))))
        hit["mismatches"] = len(mismatch_positions)
        hit["mismatch_positions"] = mismatch_positions
        hit["three_prime_mismatch"] = any(position >= len(primer) - 3 for position in mismatch_positions)
        seed_length = min(5, len(primer))
        seed_start = len(primer) - seed_length
        seed_mismatches = [position for position in mismatch_positions if position >= seed_start]
        seed_query = primer[-seed_length:]
        seed_target = oriented[-seed_length:]
        hit["three_prime_seed_length"] = seed_length
        hit["three_prime_seed_mismatches"] = len(seed_mismatches)
        hit["three_prime_seed_exact"] = "N" not in seed_query + seed_target and not seed_mismatches
        hit["seq"] = ref
        if runner is not None and len(oriented) == len(primer):
            try:
                hit["binding_risk"] = binding_risk(primer, oriented, runner=runner)
            except (TypeError, ValueError, AttributeError, RuntimeError):
                hit["binding_risk"] = {"extendable": None, "reason": "dg_unavailable", "calibrated": False}
        return hit

    @staticmethod
    def _score_primer(primer: str, hits: list[dict[str, Any]]) -> dict[str, Any]:
        primer = primer.upper()
        if not hits:
            return {
                "score": 0.0,
                "mismatch_rate": 1.0,
                "best_mismatches": None,
                "hit_count": 0,
                "hit_count_by_mismatch": {},
                "best_hit_count": 0,
                "three_prime_penalty": 0.0,
                "multiplicity_penalty": 0.0,
                "status": "no_hit_or_high_mismatch",
            }
        best_mismatches = min(int(hit.get("mismatches", 0) or 0) for hit in hits)
        best_hits = [hit for hit in hits if int(hit.get("mismatches", 0) or 0) == best_mismatches]
        best_hit = min(best_hits, key=lambda hit: (bool(hit.get("three_prime_mismatch")), hit.get("start", 0)))
        base_score = _SCORE_BY_MISMATCHES.get(best_mismatches, 0.0)
        terminal_penalty = 10.0 if best_hit.get("three_prime_mismatch") else 0.0
        multiplicity_penalty = min(max(0, len(best_hits) - 1), 6) * 5.0
        score = _clamp(base_score - terminal_penalty - multiplicity_penalty)
        hit_count_by_mismatch = {}
        for hit in hits:
            mismatches = int(hit.get("mismatches", 0) or 0)
            hit_count_by_mismatch[str(mismatches)] = hit_count_by_mismatch.get(str(mismatches), 0) + 1
        return {
            "score": round(score, 2),
            "mismatch_rate": round(best_mismatches / max(1, len(primer)), 6),
            "best_mismatches": best_mismatches,
            "hit_count": len(hits),
            "hit_count_by_mismatch": hit_count_by_mismatch,
            "best_hit_count": len(best_hits),
            "three_prime_penalty": terminal_penalty,
            "multiplicity_penalty": multiplicity_penalty,
            "status": "pass" if score >= 80 else "warning" if score > 0 else "high_mismatch",
            "best_hit": best_hit,
        }

    @staticmethod
    def _expected_amplicon(
        pair: dict[str, Any], display_seqid: str | None, coordinate_offset: int
    ) -> dict[str, Any]:
        """Extract optional on-target coordinates without changing the score."""
        expected_seqid = pair.get("expected_seqid") or pair.get("genome_seqid") or display_seqid
        expected_left_start = None
        expected_right_end = None
        try:
            if pair.get("left_genomic_start") is not None and pair.get("right_genomic_end") is not None:
                expected_left_start = int(pair["left_genomic_start"]) - 1
                # The exported right end is 1-based closed and equals the
                # half-open end used by Bowtie hits.
                expected_right_end = int(pair["right_genomic_end"])
            elif pair.get("left_start") is not None and pair.get("right_start") is not None and expected_seqid:
                expected_left_start = int(pair["left_start"]) + int(coordinate_offset or 0)
                expected_right_end = int(pair["right_start"]) + 1 + int(coordinate_offset or 0)
        except (TypeError, ValueError):
            expected_left_start = expected_right_end = None

        expected_size = None
        try:
            if pair.get("product_size") is not None and float(pair["product_size"]) > 0:
                expected_size = int(round(float(pair["product_size"])))
        except (TypeError, ValueError):
            pass
        return {
            "seqid": str(expected_seqid) if expected_seqid else None,
            "left_start": expected_left_start,
            "right_end": expected_right_end,
            "size": expected_size,
        }

    @staticmethod
    def _amplicon_evidence(
        amplicon: dict[str, Any], expected: dict[str, Any]
    ) -> dict[str, Any]:
        expected_seqid = expected.get("seqid")
        expected_left_start = expected.get("left_start")
        expected_right_end = expected.get("right_end")
        expected_size = expected.get("size")
        size_delta = None if expected_size is None else int(amplicon["length"]) - int(expected_size)
        size_match = size_delta == 0 if size_delta is not None else None
        coordinates_known = expected_seqid is not None and expected_left_start is not None and expected_right_end is not None
        if coordinates_known:
            on_target = (
                str(amplicon["seqid"]) == str(expected_seqid)
                and int(amplicon["left_start"]) == int(expected_left_start)
                and int(amplicon["end"]) == int(expected_right_end)
            )
            target_class = "on_target" if on_target else "off_target"
        elif size_match:
            on_target = None
            target_class = "size_match"
        else:
            on_target = None
            target_class = "unclassified"
        return {
            "target_class": target_class,
            "on_target": on_target,
            "size_delta": size_delta,
            "size_matches_expected": size_match,
        }

    @staticmethod
    def _build_amplicons(
        left_hits: list[dict[str, Any]],
        right_hits: list[dict[str, Any]],
        left_score: float,
        right_score: float,
        site_limit: int,
        expected: dict[str, Any] | None = None,
        max_amplicon_length: int | None = None,
    ) -> list[dict[str, Any]]:
        expected = expected or {}
        left_plus = [hit for hit in left_hits if hit.get("strand") == "+"]
        right_minus = [hit for hit in right_hits if hit.get("strand") == "-"]
        grouped_left: dict[str, list[dict[str, Any]]] = {}
        grouped_right: dict[str, list[dict[str, Any]]] = {}
        for hit in left_plus:
            grouped_left.setdefault(str(hit.get("seqid")), []).append(hit)
        for hit in right_minus:
            grouped_right.setdefault(str(hit.get("seqid")), []).append(hit)

        amplicons = _TruncatableList()
        for seqid, left_group in grouped_left.items():
            right_group = grouped_right.get(seqid, [])
            for left in sorted(left_group, key=lambda item: (item["start"], item["end"])):
                for right in sorted(right_group, key=lambda item: (item["start"], item["end"])):
                    if right["start"] < left["end"]:
                        continue
                    distance = int(right["end"]) - int(left["start"]) + 1
                    if max_amplicon_length is not None and distance > max_amplicon_length:
                        continue
                    divisor = 2.0 if distance <= WINDOW_SIZE else 4.0
                    amplicon = {
                        "seqid": seqid,
                        "start": left["start"],
                        "end": right["end"],
                        "length": distance,
                        "distance": distance,
                        "divisor": divisor,
                        "score": round((float(left_score) + float(right_score)) / divisor, 2),
                        "left_start": left["start"],
                        "right_start": right["start"],
                    }
                    amplicon.update(BowtieService._amplicon_evidence(amplicon, expected))
                    extension_states = [
                        (left.get("binding_risk") or {}).get("extendable"),
                        (right.get("binding_risk") or {}).get("extendable"),
                    ]
                    amplicon["will_amplify"] = all(extension_states) if all(
                        state is not None for state in extension_states
                    ) else None
                    if len(amplicons) >= site_limit:
                        amplicons.truncated = True
                        return amplicons
                    amplicons.append(amplicon)
        return amplicons

    def _run_alignments(
        self,
        bowtie: Path,
        index_prefix: Path,
        pairs: list[dict[str, Any]],
        *,
        site_limit: int,
        max_mismatches: int,
        threads: int = 1,
        job=None,
    ) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
        query_text, sequences, lengths = self._query_fasta(pairs)
        with tempfile.TemporaryDirectory(prefix="primer-bowtie-", dir=str(get_settings().tmp_dir)) as temp_dir:
            query_path = Path(temp_dir) / "primers.fasta"
            query_path.write_text(query_text, encoding="ascii")
            command = [
                str(bowtie), "-f", "-a", "--best", "-v", str(max_mismatches),
                "-p", str(threads), "-S", str(index_prefix), str(query_path),
            ]
            _progress(job, stage="bowtie_search", message="Matching primers with Bowtie", percent=45, items_total=len(pairs))
            try:
                completed = subprocess.run(command, capture_output=True, text=True, timeout=3600, check=False)
            except subprocess.TimeoutExpired as exc:
                raise ValidationError("Bowtie search timed out") from exc
            if completed.returncode != 0:
                detail = (completed.stderr or completed.stdout).strip()[-800:]
                raise ValidationError(f"bowtie failed: {detail}")
        return self._parse_sam(completed.stdout, lengths, site_limit), sequences

    def _load_genome(self, genome_id: str):
        fasta_path = self._uploads.get_path(genome_id)
        if fasta_path is None:
            raise ValidationError(f"Genome file not found: {genome_id}")
        genome_dir = self._uploads.genome_dir(genome_id)
        fasta_index_path = genome_dir / "fasta_index.json"
        if not fasta_index_path.exists():
            raise ValidationError(f"Genome {genome_id} is not indexed. Index it first.")
        index = load_index(fasta_index_path, fasta_path)
        if not index_source_matches(index, fasta_path):
            raise ValidationError(
                f"Genome {genome_id} FASTA changed after indexing. Re-index before Bowtie scanning."
            )
        return fasta_path, genome_dir, index

    def _normalise_params(self, params: dict[str, Any] | None) -> dict[str, int]:
        params = params or {}
        max_mismatches = max(0, min(MAX_MISMATCHES, int(params.get("max_mismatches", 3))))
        site_limit = max(1, min(MAX_SITE_LIMIT, int(params.get("site_limit", 100))))
        default_threads = min(4, max(1, os.cpu_count() or 1))
        threads = max(1, min(16, int(params.get("threads", default_threads))))
        max_amplicon_length = max(1, min(100000, int(params.get("max_amplicon_length", 2000))))
        return {"max_mismatches": max_mismatches, "site_limit": site_limit, "threads": threads, "max_amplicon_length": max_amplicon_length}

    def _make_reports(
        self,
        pairs: list[dict[str, Any]],
        hits: dict[str, list[dict[str, Any]]],
        sequences: dict[str, str],
        reference_reader: Callable[[dict[str, Any]], str],
        *,
        site_limit: int,
        display_seqid: str | None = None,
        coordinate_offset: int = 0,
        max_amplicon_length: int = 2000,
        hybridization_runner=None,
    ) -> list[dict[str, Any]]:
        reports: list[dict[str, Any]] = []
        for index, pair in enumerate(pairs):
            left_id, right_id = f"pair{index + 1}_left", f"pair{index + 1}_right"
            left_hits = hits.get(left_id, [])
            right_hits = hits.get(right_id, [])
            if display_seqid is not None:
                for hit in [*left_hits, *right_hits]:
                    hit["seqid"] = display_seqid
                    hit["start"] += coordinate_offset
                    hit["end"] += coordinate_offset
            # Annotate each collection with its own primer sequence so the
            # mismatch positions remain in primer 5′→3′ orientation.
            for hit in left_hits:
                self._annotate_hit(hit, sequences[left_id], reference_reader(hit), hybridization_runner)
            for hit in right_hits:
                self._annotate_hit(hit, sequences[right_id], reference_reader(hit), hybridization_runner)
            left_scored = BowtieService._score_primer(sequences[left_id], left_hits)
            right_scored = BowtieService._score_primer(sequences[right_id], right_hits)
            expected = self._expected_amplicon(pair, display_seqid, coordinate_offset)
            amplicons = self._build_amplicons(
                left_hits, right_hits, left_scored["score"], right_scored["score"], site_limit, expected=expected,
                max_amplicon_length=max_amplicon_length,
            )
            pair_score = max((float(item["score"]) for item in amplicons), default=0.0)
            left_binding_risk = (left_scored.get("best_hit") or {}).get("binding_risk")
            right_binding_risk = (right_scored.get("best_hit") or {}).get("binding_risk")
            extensions = [
                risk.get("extendable") if isinstance(risk, dict) else None
                for risk in (left_binding_risk, right_binding_risk)
            ]
            will_amplify = any(amplicon.get("will_amplify") is True for amplicon in amplicons) if any(
                amplicon.get("will_amplify") is not None for amplicon in amplicons
            ) else (bool(amplicons) and all(extensions) if all(value is not None for value in extensions) else None)
            risk_score = None if will_amplify is None else (0.0 if will_amplify else 100.0)
            left_hits_truncated = bool(getattr(left_hits, "truncated", False))
            right_hits_truncated = bool(getattr(right_hits, "truncated", False))
            amplicons_truncated = bool(getattr(amplicons, "truncated", False))
            target_counts = {
                target_class: sum(1 for amplicon in amplicons if amplicon.get("target_class") == target_class)
                for target_class in ("on_target", "off_target", "size_match", "unclassified")
            }
            coordinates_known = all(expected.get(key) is not None for key in ("seqid", "left_start", "right_end"))
            if coordinates_known:
                if target_counts["on_target"] and target_counts["off_target"]:
                    target_status = "on_target_with_off_targets"
                elif target_counts["on_target"]:
                    target_status = "on_target"
                elif target_counts["off_target"]:
                    target_status = "off_target_only"
                else:
                    target_status = "no_expected_amplicon"
            elif expected.get("size") is not None:
                target_status = "expected_size_match" if target_counts["size_match"] else "expected_size_not_found"
            else:
                target_status = "unclassified"
            raw_pair_id = pair.get("pair_id", pair.get("pair_index", index))
            try:
                pair_index = int(raw_pair_id)
            except (TypeError, ValueError):
                pair_index = index
            reports.append({
                # pair_id is stable across candidate reordering; pair_index is
                # retained as a deprecated compatibility field.
                "pair_id": raw_pair_id,
                "pair_index": pair_index,
                "left_sequence": sequences[left_id],
                "right_sequence": sequences[right_id],
                "left_score": left_scored["score"],
                "right_score": right_scored["score"],
                "pair_score": round(pair_score, 2),
                "dg_criterion_enabled": dg_criterion_enabled(),
                "will_amplify": will_amplify,
                "risk_score": risk_score,
                "left_mismatch_rate": left_scored["mismatch_rate"],
                "right_mismatch_rate": right_scored["mismatch_rate"],
                "left": left_scored,
                "right": right_scored,
                "left_hits": left_hits[:site_limit],
                "right_hits": right_hits[:site_limit],
                "amplicons": amplicons[:site_limit],
                "amplicon_count": len(amplicons),
                "on_target_amplicon_count": target_counts["on_target"],
                "off_target_amplicon_count": target_counts["off_target"],
                "size_match_amplicon_count": target_counts["size_match"],
                "unclassified_amplicon_count": target_counts["unclassified"],
                "target_status": target_status,
                "expected_target": expected,
                "status": (
                    "warning"
                    if (left_hits_truncated or right_hits_truncated or amplicons_truncated)
                    else ("pass" if pair_score > 0 and amplicons else "warning")
                ),
                "left_hits_truncated": left_hits_truncated,
                "right_hits_truncated": right_hits_truncated,
                "amplicons_truncated": amplicons_truncated,
                "left_hits_may_be_truncated": left_hits_truncated,
                "right_hits_may_be_truncated": right_hits_truncated,
                "amplicons_may_be_truncated": amplicons_truncated,
            })
        return reports

    def score_window(
        self,
        genome_id: str,
        seqid: str,
        start: int,
        end: int,
        pairs: list[dict[str, Any]],
        params: dict[str, Any] | None = None,
        job=None,
    ) -> dict[str, Any]:
        """Score pairs against a bounded 10 KB reference window."""
        if not pairs:
            raise ValidationError("At least one primer pair is required")
        if len(pairs) > MAX_SYNC_PAIRS:
            raise ValidationError(f"At most {MAX_SYNC_PAIRS} pairs can be scored synchronously")
        fasta_path, genome_dir, index = self._load_genome(genome_id)
        entry = index.get_entry(seqid)
        if entry is None:
            raise ValidationError(f"Sequence '{seqid}' not found in genome index")
        start = int(start)
        end = int(end)
        if start < 0 or end > entry.length:
            raise ValidationError(f"Bowtie scoring window must be within 0..{entry.length} for {seqid}")
        if end <= start or end - start > WINDOW_SIZE:
            raise ValidationError("Bowtie scoring window must be 1..10,000 bp")
        options = self._normalise_params(params)
        bowtie, builder, source = self._resolve_tools()
        window_sequence = read_sequence(fasta_path, entry, start=start, end=end)
        cache_key = hashlib.sha256(f"{genome_id}:{seqid}:{start}:{end}:{_source_state(fasta_path)}".encode()).hexdigest()[:24]
        window_dir = genome_dir / "bowtie_windows" / cache_key
        window_fasta = window_dir / "reference.fasta"
        window_dir.mkdir(parents=True, exist_ok=True)
        # Keep the per-genome window cache bounded between retention sweeps.
        prune_directory_cache(genome_dir / WINDOW_CACHE_DIRNAME, get_settings().bowtie_window_cache_limit)
        if not window_fasta.exists() or window_fasta.read_text(encoding="ascii") != f">window\n{window_sequence}\n":
            window_fasta.write_text(f">window\n{window_sequence}\n", encoding="ascii")
            for sidecar in window_dir.glob("genome.*.ebwt"):
                sidecar.unlink(missing_ok=True)
            (window_dir / "manifest.json").unlink(missing_ok=True)
        index_prefix = self._build_index(window_fasta, window_dir, builder, job=job, label="10 KB Bowtie window")
        hits, sequences = self._run_alignments(bowtie, index_prefix, pairs, site_limit=options["site_limit"], max_mismatches=options["max_mismatches"], threads=options["threads"], job=job)

        def reader(hit: dict[str, Any]) -> str:
            local_start = int(hit["start"]) - start
            local_end = int(hit["end"]) - start
            return window_sequence[local_start:local_end]

        # Hits are initially relative to the synthetic window sequence.
        try:
            hybridization_runner = get_runner() if dg_criterion_enabled() else None
        except (RuntimeError, ImportError):
            hybridization_runner = None
        reports = self._make_reports(
            pairs, hits, sequences, reader, site_limit=options["site_limit"], display_seqid=seqid,
            coordinate_offset=start, max_amplicon_length=options["max_amplicon_length"],
            hybridization_runner=hybridization_runner,
        )
        for report in reports:
            for hit in [*report["left_hits"], *report["right_hits"]]:
                hit["window_start"] = start
                hit["window_end"] = end
        _progress(job, stage="bowtie_complete", message="Bowtie 10 KB mismatch scoring complete", percent=100, items_processed=len(pairs), items_total=len(pairs))
        return {
            "engine": "Bowtie 1",
            "bowtie_version": self._version(bowtie),
            "source": source,
            "genome_id": genome_id,
            "scope": "10kb_window",
            "seqid": seqid,
            "window_start": start,
            "window_end": end,
            "window_size": end - start,
            "parameters": {**options, "threshold_bp": WINDOW_SIZE},
            "summary": _summarise_reports(reports),
            "reports": reports,
        }

    def check_genome(
        self,
        genome_id: str,
        pairs: list[dict[str, Any]],
        params: dict[str, Any] | None = None,
        job=None,
    ) -> dict[str, Any]:
        """Run Bowtie against the whole genome or a requested 10 KB window."""
        if not pairs:
            raise ValidationError("At least one primer pair is required")
        if len(pairs) > MAX_PAIRS:
            raise ValidationError(f"At most {MAX_PAIRS} primer pairs can be checked in one Bowtie job")
        params = params or {}
        if params.get("seqid") and params.get("position") is not None:
            position = int(params["position"])
            window_size = min(WINDOW_SIZE, max(1, int(params.get("window_size", WINDOW_SIZE))))
            half_left = (window_size - 1) // 2
            half_right = window_size - half_left - 1
            fasta_path, _genome_dir, index = self._load_genome(genome_id)
            entry = index.get_entry(str(params["seqid"]))
            if entry is None:
                raise ValidationError(f"Sequence '{params['seqid']}' not found in genome index")
            if position < 1 or position > entry.length:
                raise ValidationError(f"Position must be between 1 and {entry.length:,}")
            start = max(0, position - 1 - half_left)
            end = min(entry.length, position + half_right)
            return self.score_window(genome_id, str(params["seqid"]), start, end, pairs, params, job=job)

        options = self._normalise_params(params)
        fasta_path, genome_dir, index = self._load_genome(genome_id)
        bowtie, builder, source = self._resolve_tools()
        index_prefix = self._build_index(fasta_path, genome_dir / "bowtie_index", builder, job=job, label="whole-genome Bowtie index")
        hits, sequences = self._run_alignments(bowtie, index_prefix, pairs, site_limit=options["site_limit"], max_mismatches=options["max_mismatches"], threads=options["threads"], job=job)

        # Many primer pairs share the same candidate locus. Cache bounded
        # hit-sized slices so report annotation does not reopen the FASTA file
        # for every repeated hit, while keeping whole-genome memory bounded.
        reference_cache: dict[tuple[str, int, int], str] = {}

        def reader(hit: dict[str, Any]) -> str:
            seqid = str(hit["seqid"])
            start = int(hit["start"])
            end = int(hit["end"])
            cache_key = (seqid, start, end)
            if cache_key in reference_cache:
                return reference_cache[cache_key]
            entry = index.get_entry(seqid)
            if entry is None:
                return ""
            reference = read_sequence(fasta_path, entry, start=start, end=end)
            if len(reference_cache) < REFERENCE_CACHE_LIMIT:
                reference_cache[cache_key] = reference
            return reference

        try:
            hybridization_runner = get_runner() if dg_criterion_enabled() else None
        except (RuntimeError, ImportError):
            hybridization_runner = None
        reports = self._make_reports(
            pairs, hits, sequences, reader, site_limit=options["site_limit"],
            max_amplicon_length=options["max_amplicon_length"],
            hybridization_runner=hybridization_runner,
        )
        _progress(job, stage="bowtie_complete", message="Bowtie whole-genome mismatch scoring complete", percent=100, items_processed=len(pairs), items_total=len(pairs))
        return {
            "engine": "Bowtie 1",
            "bowtie_version": self._version(bowtie),
            "source": source,
            "genome_id": genome_id,
            "scope": "whole_genome",
            "parameters": {**options, "threshold_bp": WINDOW_SIZE},
            "summary": _summarise_reports(reports),
            "reports": reports,
        }


_service: BowtieService | None = None


def get_bowtie_service() -> BowtieService:
    global _service
    if _service is None:
        _service = BowtieService()
    return _service
