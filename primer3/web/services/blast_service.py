"""Local NCBI BLAST+ integration used by the Primer-BLAST-style checker."""
from __future__ import annotations

import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ..errors import ValidationError
from ..genome.bgzf import plain_fasta_for_tools
from ..primer3_adapter import get_runner
from ..repositories.upload_repository import UploadRepository, get_upload_repository
from ..schemas.specificity import validate_blast_expected_target
from ..settings import get_settings
from ..thermo.hybridization import binding_risk, dg_criterion_enabled
from .sequence_service import clean_sequence

logger = logging.getLogger(__name__)

_BLAST_VERSION = "2.17.0+"
_EXTRACT_LOCK = threading.Lock()
_DATABASE_LOCK = threading.Lock()


class _TruncatableList(list[dict[str, Any]]):
    """List-compatible BLAST result with an explicit overflow signal."""

    def __init__(self):
        super().__init__()
        self.truncated = False


def _database_sidecars(directory: Path) -> set[str]:
    """Return database sidecar names, excluding the manifest."""
    return {path.name for path in directory.glob("genome.*") if path.is_file()}


def _database_format(directory: Path) -> str | None:
    """Identify a complete BLAST nucleotide database by its required sidecars."""
    sidecars = {Path(name).suffix for name in _database_sidecars(directory)}
    if {".ndb", ".not", ".ntf", ".nto"}.issubset(sidecars):
        return "v5"
    if {".nhr", ".nin", ".nsq"}.issubset(sidecars):
        return "legacy"
    return None


_IUPAC_BASES = {
    "A": frozenset("A"),
    "C": frozenset("C"),
    "G": frozenset("G"),
    "T": frozenset("T"),
    "N": frozenset("ACGTN"),
}


def _bases_match(query_base: str, subject_base: str) -> bool:
    """Match BLAST alignment strings without miscalling N as a mismatch."""
    return bool(_IUPAC_BASES.get(query_base, ()) & _IUPAC_BASES.get(subject_base, ()))


def _progress(job, **kwargs):
    if job is not None and hasattr(job, "progress"):
        job.progress.update(**kwargs)
    if job is not None and hasattr(job, "cancellation_token"):
        job.cancellation_token.check()


def _safe_sequence(value: Any, label: str) -> str:
    sequence = clean_sequence(str(value or ""))
    invalid = sorted(set(sequence) - {"A", "C", "G", "T", "N"})
    if invalid:
        raise ValidationError(f"{label} contains unsupported base(s): {', '.join(invalid)}")
    if len(sequence) < 8:
        raise ValidationError(f"{label} must contain at least 8 DNA bases")
    return sequence


def _amplicon_evidence(amplicon: dict[str, Any], expected: dict[str, Any] | None) -> dict[str, Any]:
    """Classify optional expected-target evidence without changing BLAST scores."""
    if not expected:
        return {"target_class": "unclassified", "on_target": None, "size_matches_expected": None}
    expected_seqid = expected.get("seqid") or expected.get("target_seqid")
    expected_left = expected.get("left_start")
    expected_right = expected.get("right_end")
    # Partial targets cannot establish which amplification is intended.
    if not expected_seqid or expected_left is None or expected_right is None:
        return {"target_class": "unclassified", "on_target": None, "size_matches_expected": None}
    expected_size = expected.get("product_size") or expected.get("size")
    tolerance = expected.get("size_tolerance", expected.get("expected_size_tolerance", 0))
    try:
        tolerance = max(0, int(tolerance or 0))
    except (TypeError, ValueError):
        tolerance = 0
    seqid_matches = expected_seqid is None or str(amplicon.get("seqid")) == str(expected_seqid)
    left_matches = expected_left is None or int(amplicon["left_start"]) == int(expected_left)
    right_matches = expected_right is None or int(amplicon["end"]) == int(expected_right)
    size_matches = expected_size is None or abs(int(amplicon["length"]) - int(expected_size)) <= tolerance
    on_target = bool(seqid_matches and left_matches and right_matches and size_matches)
    return {
        "target_class": "on_target" if on_target else "off_target",
        "on_target": on_target,
        "size_matches_expected": size_matches,
        "expected": {
            "seqid": expected_seqid,
            "left_start": expected_left,
            "right_end": expected_right,
            "product_size": expected_size,
            "size_tolerance": tolerance,
        },
    }


def _archive_name_matches(path: Path) -> bool:
    name = path.name.lower()
    if not name.endswith((".gz", ".tgz")):
        return False
    system = platform.system().lower()
    if system == "linux":
        return "linux" in name
    if system == "darwin":
        return "macosx" in name or "darwin" in name
    if system == "windows":
        return "win64" in name or "windows" in name
    return False


class BlastService:
    """Resolve, lazily extract, and run the locally bundled NCBI BLAST+ tools."""

    def __init__(self, upload_repo: UploadRepository | None = None):
        self._uploads = upload_repo or get_upload_repository()

    @staticmethod
    def _source_roots() -> list[Path]:
        roots: list[Path] = []
        for env_name in ("PRIMER_BLAST_HOME", "PRIMER_BLAST_ARCHIVE_DIR"):
            value = os.getenv(env_name)
            if value:
                roots.append(Path(value).expanduser())
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(Path(meipass) / "bin" / "blast")
        source_root = Path(__file__).resolve().parents[3]
        roots.extend([source_root / "bin" / "blast", Path.cwd() / "bin" / "blast"])
        unique: list[Path] = []
        for root in roots:
            root = root.resolve()
            if root not in unique:
                unique.append(root)
        return unique

    @classmethod
    def _bundled_tool_roots(cls) -> Iterator[Path]:
        """Yield direct/staged bin/blast layouts for frozen and source builds."""
        roots = cls._source_roots()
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

    @classmethod
    def _find_archive(cls) -> Path | None:
        explicit = os.getenv("PRIMER_BLAST_ARCHIVE")
        if explicit:
            path = Path(explicit).expanduser()
            if path.is_file():
                return path
        for root in cls._source_roots():
            if not root.is_dir():
                continue
            candidates = sorted(p for p in root.iterdir() if p.is_file() and _archive_name_matches(p))
            if candidates:
                return candidates[0]
        return None

    @staticmethod
    def _version(binary: Path) -> str:
        try:
            completed = subprocess.run(
                [str(binary), "-version"], capture_output=True, text=True, timeout=10, check=False
            )
            text = f"{completed.stdout}\n{completed.stderr}"
            match = re.search(r"(?:blastn|makeblastdb):\s*([0-9][^\s]*)", text, re.IGNORECASE)
            return match.group(1) if match else _BLAST_VERSION
        except (OSError, subprocess.SubprocessError):
            return _BLAST_VERSION

    def availability(self) -> dict[str, Any]:
        """Return availability without unpacking the 280 MB archive."""
        settings = get_settings()
        configured = settings.blastn_bin
        configured_make = settings.makeblastdb_bin
        binary_name = "blastn.exe" if platform.system() == "Windows" else "blastn"
        make_name = "makeblastdb.exe" if platform.system() == "Windows" else "makeblastdb"
        if configured:
            candidate = Path(configured).expanduser()
            if candidate.is_dir():
                candidate = candidate / binary_name
            make_candidate = Path(configured_make).expanduser() if configured_make else candidate.with_name(make_name)
            if make_candidate.is_dir():
                make_candidate = make_candidate / make_name
            if not make_candidate.is_file():
                fallback_make = shutil.which("makeblastdb")
                make_candidate = Path(fallback_make) if fallback_make else make_candidate
            if candidate.is_file() and make_candidate.is_file():
                return {"available": True, "source": "configured", "version": self._version(candidate)}
        for root in self._bundled_tool_roots():
            bundled_binary = root / binary_name
            bundled_make = root / make_name
            if bundled_binary.is_file() and bundled_make.is_file():
                return {"available": True, "source": "bundled", "version": self._version(bundled_binary)}
        system_binary = shutil.which("blastn")
        system_makeblastdb = shutil.which("makeblastdb")
        if system_binary and system_makeblastdb:
            binary = Path(system_binary)
            return {"available": True, "source": "system", "version": self._version(binary)}
        cached_dir = get_settings().data_dir / "tools" / f"ncbi-blast-{_BLAST_VERSION}" / "bin"
        cached = cached_dir / binary_name
        cached_make = cached_dir / make_name
        if cached.is_file() and cached_make.is_file():
            return {"available": True, "source": "cache", "version": self._version(cached)}
        archive = self._find_archive()
        if archive:
            return {"available": True, "source": "bundled_archive", "version": _BLAST_VERSION, "archive": archive.name}
        return {
            "available": False,
            "source": None,
            "version": None,
            "error": "NCBI BLAST+ was not found. Install blastn or provide bin/blast archives.",
        }

    def _resolve_tools(self) -> tuple[Path, Path, str]:
        settings = get_settings()
        configured = settings.blastn_bin
        configured_make = settings.makeblastdb_bin
        if configured:
            binary = Path(configured).expanduser()
            if binary.is_dir():
                binary = binary / ("blastn.exe" if platform.system() == "Windows" else "blastn")
            if binary.is_file():
                makeblastdb = Path(configured_make).expanduser() if configured_make else binary.with_name("makeblastdb" + (".exe" if binary.suffix == ".exe" else ""))
                if makeblastdb.is_dir():
                    makeblastdb = makeblastdb / ("makeblastdb.exe" if platform.system() == "Windows" else "makeblastdb")
                if not makeblastdb.is_file():
                    makeblastdb_path = shutil.which("makeblastdb")
                    makeblastdb = Path(makeblastdb_path) if makeblastdb_path else Path("")
                if makeblastdb.is_file():
                    return binary, makeblastdb, "configured"
        binary_name = "blastn.exe" if platform.system() == "Windows" else "blastn"
        make_name = "makeblastdb.exe" if platform.system() == "Windows" else "makeblastdb"
        for root in self._bundled_tool_roots():
            bundled_binary = root / binary_name
            bundled_make = root / make_name
            if bundled_binary.is_file() and bundled_make.is_file():
                return bundled_binary, bundled_make, "bundled"

        system_binary = shutil.which("blastn")
        system_makeblastdb = shutil.which("makeblastdb")
        if system_binary and system_makeblastdb:
            return Path(system_binary), Path(system_makeblastdb), "system"

        settings = get_settings()
        target = settings.data_dir / "tools" / f"ncbi-blast-{_BLAST_VERSION}"
        binary_name = "blastn.exe" if platform.system() == "Windows" else "blastn"
        make_name = "makeblastdb.exe" if platform.system() == "Windows" else "makeblastdb"
        cached_binary = target / "bin" / binary_name
        cached_make = target / "bin" / make_name
        if cached_binary.is_file() and cached_make.is_file():
            return cached_binary, cached_make, "cache"

        archive = self._find_archive()
        if archive is None:
            raise ValidationError(
                "NCBI BLAST+ is unavailable. Install blastn/makeblastdb or place a platform archive in bin/blast."
            )
        with _EXTRACT_LOCK:
            if cached_binary.is_file() and cached_make.is_file():
                return cached_binary, cached_make, "cache"
            target.parent.mkdir(parents=True, exist_ok=True)
            temp_root = Path(tempfile.mkdtemp(prefix="blast-extract-", dir=str(target.parent)))
            try:
                with tarfile.open(archive, mode="r:gz") as bundle:
                    members = bundle.getmembers()
                    for member in members:
                        destination = (temp_root / member.name).resolve()
                        if not str(destination).startswith(str(temp_root.resolve()) + os.sep):
                            raise ValidationError("Unsafe path in BLAST archive")
                    bundle.extractall(temp_root)
                extracted_root = next((p for p in temp_root.iterdir() if p.is_dir()), None)
                if extracted_root is None or not (extracted_root / "bin" / binary_name).is_file():
                    raise ValidationError("BLAST archive does not contain a usable blastn binary")
                if target.exists():
                    shutil.rmtree(target)
                os.replace(extracted_root, target)
            finally:
                shutil.rmtree(temp_root, ignore_errors=True)
        if not cached_binary.is_file() or not cached_make.is_file():
            raise ValidationError("BLAST archive is missing blastn or makeblastdb")
        for binary in (cached_binary, cached_make):
            try:
                binary.chmod(binary.stat().st_mode | 0o111)
            except OSError:
                pass
        return cached_binary, cached_make, "cache"

    def _database(self, fasta_path: Path, genome_dir: Path, makeblastdb: Path, job=None) -> Path:
        database_dir = genome_dir / "blastdb"
        prefix = database_dir / "genome"
        manifest_path = database_dir / "manifest.json"
        source_state = {"size": fasta_path.stat().st_size, "mtime_ns": fasta_path.stat().st_mtime_ns}
        makeblastdb_version = self._version(makeblastdb)

        def is_ready() -> bool:
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return False
            database_format = _database_format(database_dir)
            manifest_format = manifest.get("format") or database_format
            manifest_sidecars = set(manifest.get("sidecars") or [])
            current_sidecars = _database_sidecars(database_dir)
            sidecars_match = not manifest_sidecars or current_sidecars == manifest_sidecars
            return bool(
                database_format
                and database_format == manifest_format
                and sidecars_match
                and manifest.get("source") == source_state
                and manifest.get("makeblastdb_version") == makeblastdb_version
            )

        if is_ready():
            return prefix
        with _DATABASE_LOCK:
            if is_ready():
                return prefix
            _progress(job, stage="blast_database", message="Building BLAST nucleotide database", percent=20)
            # Build a complete database beside the live directory. BLAST v5
            # sidecars may carry basename metadata, so install the directory as
            # one atomic unit instead of moving individual files.
            database_dir.parent.mkdir(parents=True, exist_ok=True)
            staging_dir = database_dir.parent / f".{database_dir.name}.build"
            if staging_dir.exists():
                shutil.rmtree(staging_dir)
            staging_dir.mkdir(parents=True, exist_ok=True)
            temp_prefix = staging_dir / "genome"
            try:
                # makeblastdb reads FASTA as text, so a BGZF genome is streamed
                # to a temporary plain FASTA for the duration of the build only.
                # Non-BGZF genomes are passed through unchanged.
                with plain_fasta_for_tools(fasta_path) as tool_fasta:
                    command = [str(makeblastdb), "-in", str(tool_fasta), "-dbtype", "nucl", "-parse_seqids", "-out", str(temp_prefix)]
                    completed = subprocess.run(command, capture_output=True, text=True, timeout=3600, check=False)
                if completed.returncode != 0:
                    raise ValidationError(f"makeblastdb failed: {(completed.stderr or completed.stdout).strip()[-800:]}")
                database_format = _database_format(staging_dir)
                if database_format is None:
                    raise ValidationError("makeblastdb did not produce a usable nucleotide database")
                manifest = {
                    "source": source_state,
                    "makeblastdb_version": makeblastdb_version,
                    "database_type": "nucl",
                    "parse_seqids": True,
                    "format": database_format,
                    "sidecars": sorted(_database_sidecars(staging_dir)),
                }
                (staging_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

                backup_dir = None
                old_database_moved = False
                try:
                    if database_dir.exists():
                        backup_dir = Path(tempfile.mkdtemp(prefix=".blastdb-old-", dir=str(database_dir.parent)))
                        backup_dir.rmdir()
                        os.replace(database_dir, backup_dir)
                        old_database_moved = True
                    os.replace(staging_dir, database_dir)
                except Exception:
                    if old_database_moved and backup_dir is not None and not database_dir.exists():
                        os.replace(backup_dir, database_dir)
                    raise
                finally:
                    if backup_dir is not None and backup_dir.exists():
                        shutil.rmtree(backup_dir, ignore_errors=True)
            finally:
                if staging_dir.exists():
                    shutil.rmtree(staging_dir, ignore_errors=True)
        return prefix

    def index_status(self, genome_id: str) -> dict[str, Any]:
        """Return whether the reusable BLAST database matches its FASTA."""
        fasta_path = self._uploads.get_path(genome_id)
        if fasta_path is None:
            raise ValidationError(f"Genome file not found: {genome_id}")
        genome_dir = self._uploads.genome_dir(genome_id)
        if not (genome_dir / "fasta_index.json").exists():
            return {"status": "missing", "scope": "whole_genome", "error": "FASTA index is not ready."}
        directory = genome_dir / "blastdb"
        manifest_path = directory / "manifest.json"
        source_state = {"size": fasta_path.stat().st_size, "mtime_ns": fasta_path.stat().st_mtime_ns}
        if not manifest_path.exists():
            return {"status": "missing", "scope": "whole_genome", "source": source_state}
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"status": "error", "scope": "whole_genome", "error": "BLAST index manifest is unreadable."}
        if manifest.get("source") != source_state:
            return {"status": "stale", "scope": "whole_genome", "source": source_state}
        database_format = _database_format(directory)
        manifest_format = manifest.get("format") or database_format
        manifest_sidecars = set(manifest.get("sidecars") or [])
        current_sidecars = _database_sidecars(directory)
        if database_format is None or database_format != manifest_format or (manifest_sidecars and current_sidecars != manifest_sidecars):
            return {"status": "missing", "scope": "whole_genome", "source": source_state}
        return {
            "status": "ready",
            "scope": "whole_genome",
            "source": source_state,
            "format": database_format,
            "database_type": manifest.get("database_type", "nucl"),
        }

    def prepare_genome_database(self, genome_id: str, job=None) -> dict[str, Any]:
        """Build or validate the reusable whole-genome BLAST database."""
        fasta_path = self._uploads.get_path(genome_id)
        if fasta_path is None:
            raise ValidationError(f"Genome file not found: {genome_id}")
        genome_dir = self._uploads.get_genome_dir(genome_id)
        fasta_index_path = genome_dir / "fasta_index.json"
        if not fasta_index_path.exists():
            raise ValidationError(f"Genome {genome_id} is not indexed. Index it first.")
        blastn, makeblastdb, source = self._resolve_tools()
        prefix = self._database(fasta_path, genome_dir, makeblastdb, job=job)
        return {
            "status": "ready",
            "engine": "NCBI BLAST+",
            "scope": "whole_genome",
            "source": source,
            "version": self._version(blastn),
            "prefix": prefix.name,
            "format": _database_format(genome_dir / "blastdb") or "unknown",
        }

    @staticmethod
    def _parse_hits(
        output: str,
        query_lengths: dict[str, int],
        site_limit: int,
        max_mismatches: int,
        min_query_coverage: float = 100.0,
        max_gaps: int = 1,
        hybridization_runner=None,
    ) -> dict[str, list[dict[str, Any]]]:
        """Parse full-length blastn-short hits and retain audit evidence."""
        hits: dict[str, _TruncatableList] = {key: _TruncatableList() for key in query_lengths}
        for line in output.splitlines():
            columns = line.split("\t")
            if len(columns) < 13 or columns[0] not in query_lengths:
                continue
            try:
                qid, seqid = columns[0], columns[1]
                sstart, send = int(columns[2]), int(columns[3])
                length, mismatches, gaps = int(columns[4]), int(columns[5]), int(columns[6])
                qstart, qend = int(columns[7]), int(columns[8])
                bitscore = float(columns[9])
                evalue = float(columns[10])
                strand = columns[11].lower() if len(columns) > 11 else ""
                query_coverage = float(columns[12]) if len(columns) > 12 else 0.0
                qlen = query_lengths[qid]
            except (TypeError, ValueError, IndexError):
                continue
            if (
                qstart != 1
                or qend != qlen
                or mismatches > max_mismatches
                or gaps > max_gaps
                or query_coverage < min_query_coverage
            ):
                continue

            qseq = columns[13].upper() if len(columns) > 13 else ""
            sseq = columns[14].upper() if len(columns) > 14 else ""
            mismatch_positions: list[int] = []
            gap_positions: list[int] = []
            query_position = qstart - 1
            if qseq and sseq and len(qseq) == len(sseq):
                for qbase, sbase in zip(qseq, sseq):
                    if qbase == "-":
                        gap_positions.append(min(query_position, qlen - 1))
                    elif sbase == "-" or not _bases_match(qbase, sbase):
                        mismatch_positions.append(min(query_position, qlen - 1))
                    if qbase != "-":
                        query_position += 1
            else:
                # Old/fake BLAST output has no aligned strings. Keep the
                # alignment-level count but do not invent mismatch positions.
                mismatch_positions = []

            seed_length = min(5, qlen)
            seed_mismatches = [position for position in mismatch_positions if position >= qlen - seed_length]
            seed_gaps = [position for position in gap_positions if position >= qlen - seed_length]
            # Gapped evidence is explicit: the alignment passed the full-length
            # and max-gap admission above, and the 3' extension call still comes
            # from the shared pentamer Delta-G rule (binding_risk). A gap only
            # vetoes extension when it lands in the 3' seed or terminal base.
            gapped = bool(gaps)
            hit = {
                "seqid": seqid,
                "start": min(sstart, send),
                "end": max(sstart, send),
                "strand": "+" if strand in {"plus", "+"} or (not strand and send >= sstart) else "-",
                "length": length,
                "query_coverage": query_coverage,
                "mismatches": mismatches,
                "gaps": gaps,
                "gapped": gapped,
                "gap_openings": gaps,
                "binding_basis": "gapped_alignment" if gapped else "ungapped_alignment",
                "bitscore": bitscore,
                "evalue": evalue,
                "identity": round(100 * (length - mismatches - gaps) / max(1, length), 2),
                "mismatch_positions": mismatch_positions,
                "gap_positions": gap_positions,
                "three_prime_seed_length": seed_length,
                "three_prime_seed_mismatches": len(seed_mismatches) + len(seed_gaps),
                "three_prime_terminal_mismatch": (qlen - 1 in mismatch_positions or qlen - 1 in gap_positions),
                "three_prime_seed_exact": not seed_mismatches and not seed_gaps if qseq and sseq else None,
                "qseq": qseq or None,
                "sseq": sseq or None,
            }
            if hybridization_runner is not None and qseq and sseq:
                try:
                    hit["binding_risk"] = binding_risk(
                        qseq.replace("-", ""), sseq.replace("-", ""), runner=hybridization_runner
                    )
                except (TypeError, ValueError, AttributeError, RuntimeError):
                    hit["binding_risk"] = {"extendable": None, "reason": "dg_unavailable", "calibrated": False}
            if len(hits[qid]) < site_limit:
                hits[qid].append(hit)
            else:
                hits[qid].truncated = True
        return hits

    @staticmethod
    def _build_amplicons(
        left_hits: list[dict[str, Any]],
        right_hits: list[dict[str, Any]],
        max_amplicon: int,
        site_limit: int,
        min_amplicon: int = 1,
        expected: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Pair forward-plus and reverse-minus hits into in-order amplicons.

        A valid PCR product requires the forward primer to bind the plus strand
        and the reverse primer to bind the minus strand of the same sequence,
        with the reverse primer's 3' end strictly downstream of the forward
        primer's 3' end (the two primers must not overlap).  The amplicon spans
        the two primer 5' ends, matching Primer3's product-size convention.

        Hits are grouped by sequence and scanned with a moving pointer so the
        common case is linear in the number of binding sites rather than O(n^2).
        """
        left_plus = [h for h in left_hits if h.get("strand") == "+"]
        right_minus = [h for h in right_hits if h.get("strand") == "-"]
        if not left_plus or not right_minus:
            return []

        left_by_seqid: dict[str, list[dict[str, Any]]] = {}
        for hit in left_plus:
            left_by_seqid.setdefault(hit["seqid"], []).append(hit)
        right_by_seqid: dict[str, list[dict[str, Any]]] = {}
        for hit in right_minus:
            right_by_seqid.setdefault(hit["seqid"], []).append(hit)

        amplicons = _TruncatableList()
        for seqid, lefts in left_by_seqid.items():
            rights = right_by_seqid.get(seqid)
            if not rights:
                continue
            # Sort so the "first valid right hit" pointer only moves forward:
            # forward primer 3' end (left.end) is non-decreasing.
            lefts.sort(key=lambda h: h["end"])
            rights.sort(key=lambda h: h["start"])
            ri = 0
            for left in lefts:
                # Advance past reverse hits whose 3' end is at or before the
                # forward primer 3' end (those would overlap or be inverted).
                while ri < len(rights) and rights[ri]["start"] < left["end"]:
                    ri += 1
                for j in range(ri, len(rights)):
                    right = rights[j]
                    product_length = right["end"] - left["start"] + 1
                    if min_amplicon <= product_length <= max_amplicon:
                        amplicon = {
                            "seqid": seqid,
                            "start": left["start"],
                            "end": right["end"],
                            "left_start": left["start"],
                            "right_start": right["start"],
                            "length": product_length,
                            "left_mismatches": left.get("mismatches"),
                            "right_mismatches": right.get("mismatches"),
                            "left_three_prime_seed_mismatches": left.get("three_prime_seed_mismatches"),
                            "right_three_prime_seed_mismatches": right.get("three_prime_seed_mismatches"),
                            "left_gapped": bool(left.get("gapped")),
                            "right_gapped": bool(right.get("gapped")),
                            "gapped": bool(left.get("gapped") or right.get("gapped")),
                            "three_prime_terminal_mismatch": bool(
                                left.get("three_prime_terminal_mismatch") or right.get("three_prime_terminal_mismatch")
                            ),
                        }
                        amplicon.update(_amplicon_evidence(amplicon, expected))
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
                    elif product_length > max_amplicon:
                        # right.start is sorted ascending, so every later hit
                        # produces an even longer product.
                        break
        return amplicons

    def check_genome(self, genome_id: str, pairs: list[dict[str, Any]], params: dict[str, Any] | None = None, job=None) -> dict[str, Any]:
        params = params or {}
        max_mismatches = max(0, min(5, int(params.get("max_mismatches", 2))))
        max_gaps = max(0, min(1, int(params.get("max_gaps", 1))))
        site_limit = max(1, min(1000, int(params.get("site_limit", 100))))
        word_size = max(4, min(20, int(params.get("word_size", 7))))
        evalue = max(0.000001, min(1_000_000.0, float(params.get("evalue", 1000))))
        max_amplicon = max(1, min(100000, int(params.get("max_amplicon_length", 2000))))
        min_amplicon = max(1, min(100000, int(params.get("min_amplicon_length", 1))))
        if min_amplicon > max_amplicon:
            raise ValidationError("min_amplicon_length must not exceed max_amplicon_length")
        threads = max(1, min(16, int(params.get("threads", 1))))
        max_hsps = max(1, min(10, int(params.get("max_hsps", 3))))
        query_coverage = max(90.0, min(100.0, float(params.get("query_coverage", 100.0))))
        dust = str(params.get("dust", "no")).lower()
        if dust not in {"no", "yes"}:
            raise ValidationError("dust must be no or yes")
        strand = str(params.get("strand", "both")).lower()
        if strand not in {"both", "plus", "minus"}:
            raise ValidationError("strand must be both, plus, or minus")
        warnings: list[str] = []
        if strand != "both":
            # A PCR product needs a forward-plus and a reverse-minus binding
            # site, so a single-strand search can never assemble one. Say so
            # explicitly instead of returning empty evidence with no reason.
            warnings.append(
                f"strand='{strand}' restricts blastn to a single strand, so no complete "
                "forward-plus/reverse-minus product can be assembled: amplicons stays empty "
                "and the pair is reported incomplete_pair. Use strand='both' for "
                "primer-pair specificity."
            )
        if not pairs:
            raise ValidationError("At least one primer pair is required")
        if len(pairs) > 200:
            raise ValidationError("At most 200 primer pairs can be checked in one BLAST job")
        fasta_path = self._uploads.get_path(genome_id)
        if fasta_path is None:
            raise ValidationError(f"Genome file not found: {genome_id}")
        genome_dir = self._uploads.get_genome_dir(genome_id)

        query_lengths: dict[str, int] = {}
        query_lines: list[str] = []
        normalized_pairs: list[dict[str, Any]] = []
        for index, pair in enumerate(pairs):
            left = _safe_sequence(pair.get("left_sequence") or pair.get("left_seq"), f"Pair {index + 1} left primer")
            right = _safe_sequence(pair.get("right_sequence") or pair.get("right_seq"), f"Pair {index + 1} right primer")
            left_id, right_id = f"pair{index + 1}_left", f"pair{index + 1}_right"
            query_lengths[left_id], query_lengths[right_id] = len(left), len(right)
            query_lines.extend([f">{left_id}", left, f">{right_id}", right])
            expected = pair.get("expected_target")
            if expected is not None:
                try:
                    validate_blast_expected_target(expected, pair_index=index)
                except ValueError as exc:
                    raise ValidationError(str(exc)) from exc
            normalized_pairs.append({
                "left": left_id,
                "right": right_id,
                "expected": expected,
                "pair_id": pair.get("pair_id", pair.get("pair_index", index)),
            })
        shortest_query = min(query_lengths.values())
        if word_size > shortest_query:
            raise ValidationError(f"word_size ({word_size}) cannot exceed the shortest primer length ({shortest_query})")
        blastn, makeblastdb, source = self._resolve_tools()
        _progress(job, stage="blast_prepare", message="Preparing NCBI BLAST+", percent=5)
        database = self._database(fasta_path, genome_dir, makeblastdb, job)
        with tempfile.TemporaryDirectory(prefix="primer-blast-", dir=str(get_settings().tmp_dir)) as temp_dir:
            query_path = Path(temp_dir) / "primers.fasta"
            output_path = Path(temp_dir) / "hits.tsv"
            query_path.write_text("\n".join(query_lines) + "\n", encoding="ascii")
            command = [
                str(blastn), "-task", "blastn-short", "-query", str(query_path), "-db", str(database),
                "-out", str(output_path), "-outfmt",
                "6 qseqid sseqid sstart send length mismatch gapopen qstart qend bitscore evalue sstrand qcovs qseq sseq",
                "-word_size", str(word_size), "-evalue", str(evalue),
                "-dust", dust, "-strand", strand,
                "-max_target_seqs", str(site_limit),
                "-max_hsps", str(max_hsps), "-qcov_hsp_perc", str(query_coverage),
                "-num_threads", str(threads),
            ]
            _progress(job, stage="blast_search", message="Scanning reference with blastn-short", percent=45)
            completed = subprocess.run(command, capture_output=True, text=True, timeout=3600, check=False)
            if completed.returncode != 0:
                raise ValidationError(f"blastn failed: {(completed.stderr or completed.stdout).strip()[-800:]}")
            output = output_path.read_text(encoding="utf-8") if output_path.exists() else ""
        try:
            hybridization_runner = get_runner() if dg_criterion_enabled() else None
        except (RuntimeError, ImportError):
            hybridization_runner = None
        hits = self._parse_hits(
            output, query_lengths, site_limit, max_mismatches, query_coverage, max_gaps, hybridization_runner
        )
        reports: list[dict[str, Any]] = []
        for index, pair_ids in enumerate(normalized_pairs):
            left_hits = hits[pair_ids["left"]]
            right_hits = hits[pair_ids["right"]]
            amplicons = self._build_amplicons(
                left_hits, right_hits, max_amplicon, site_limit,
                min_amplicon=min_amplicon, expected=pair_ids.get("expected"),
            )
            left_exact_hits = sum(1 for hit in left_hits if not hit.get("mismatches") and not hit.get("gaps"))
            right_exact_hits = sum(1 for hit in right_hits if not hit.get("mismatches") and not hit.get("gaps"))
            left_off_target_hits = sum(1 for hit in left_hits if hit.get("mismatches") or hit.get("gaps"))
            right_off_target_hits = sum(1 for hit in right_hits if hit.get("mismatches") or hit.get("gaps"))
            left_gapped_hits = sum(1 for hit in left_hits if hit.get("gapped"))
            right_gapped_hits = sum(1 for hit in right_hits if hit.get("gapped"))
            multiple_binding_sites = len(left_hits) > 1 or len(right_hits) > 1
            expected_target = pair_ids.get("expected")
            on_target_amplicons = sum(1 for amp in amplicons if amp.get("target_class") == "on_target")
            off_target_amplicons = sum(1 for amp in amplicons if amp.get("target_class") == "off_target")
            will_amplify = any(amplicon.get("will_amplify") is True for amplicon in amplicons) if any(
                amplicon.get("will_amplify") is not None for amplicon in amplicons
            ) else None
            risk_score = None if will_amplify is None else (0.0 if will_amplify else 100.0)
            if expected_target:
                specific = bool(amplicons) and on_target_amplicons == 1 and off_target_amplicons == 0 and not multiple_binding_sites
            else:
                specific = bool(amplicons) and len(amplicons) == 1 and not multiple_binding_sites
            if len(amplicons) > 1:
                status = "multiple_amplicons"
            elif not left_hits or not right_hits:
                status = "incomplete_pair"
            elif multiple_binding_sites:
                status = "multiple_binding_sites"
            elif amplicons:
                status = "single_amplicon"
            else:
                status = "no_oriented_amplicon"
            reports.append({
                # pair_id is the stable candidate identity; retain pair_index for
                # older API consumers until the next major version.
                "pair_id": pair_ids["pair_id"],
                "pair_index": index,
                "left_hits": left_hits,
                "right_hits": right_hits,
                "left_hit_count": len(left_hits),
                "right_hit_count": len(right_hits),
                "left_exact_hit_count": left_exact_hits,
                "right_exact_hit_count": right_exact_hits,
                "left_gapped_hit_count": left_gapped_hits,
                "right_gapped_hit_count": right_gapped_hits,
                "gapped_hit_count": left_gapped_hits + right_gapped_hits,
                "left_off_target_hit_count": left_off_target_hits,
                "right_off_target_hit_count": right_off_target_hits,
                "left_hits_truncated": bool(getattr(left_hits, "truncated", False)),
                "right_hits_truncated": bool(getattr(right_hits, "truncated", False)),
                "left_hits_may_be_truncated": bool(getattr(left_hits, "truncated", False)),
                "right_hits_may_be_truncated": bool(getattr(right_hits, "truncated", False)),
                "amplicons_truncated": bool(getattr(amplicons, "truncated", False)),
                "amplicons_may_be_truncated": bool(getattr(amplicons, "truncated", False)),
                "dg_criterion_enabled": dg_criterion_enabled(),
                "will_amplify": will_amplify,
                "risk_score": risk_score,
                "expected_target": expected_target,
                "on_target_amplicon_count": on_target_amplicons,
                "off_target_amplicon_count": off_target_amplicons,
                "amplicons": amplicons,
                "three_prime_seed_mismatch_evidence": {
                    "left_hits_with_seed_mismatch": sum(1 for hit in left_hits if hit.get("three_prime_seed_mismatches", 0)),
                    "right_hits_with_seed_mismatch": sum(1 for hit in right_hits if hit.get("three_prime_seed_mismatches", 0)),
                },
                "specific": specific,
                "status": status,
            })
        _progress(job, stage="blast_complete", message="BLAST specificity check complete", percent=100)
        return {
            "engine": "NCBI BLAST+",
            "blast_version": self._version(blastn),
            "source": source,
            "genome_id": genome_id,
            "warnings": warnings,
            "criterion": {
                # Documented gapped criterion (plan.md 2026-09-16 Batch D). The
                # rule itself is unchanged; this block makes it explicit for
                # consumers instead of leaving them to infer it from flags.
                "alignment": "full-length blastn-short hit (qstart=1, qend=query length, qcov >= query_coverage)",
                "max_gap_openings": max_gaps,
                "gapped_sites": "retained and flagged with gapped/gap_openings; a gap does not by itself veto extension",
                "extension_rule": "shared three-prime pentamer Delta-G criterion (thermo.hybridization.binding_risk)",
                "gap_veto": "only a gap in the 3-prime seed or terminal base blocks extension",
            },
            "parameters": {
                "task": "blastn-short", "word_size": word_size, "evalue": evalue,
                "max_mismatches": max_mismatches, "max_gaps": max_gaps, "site_limit": site_limit,
                "max_amplicon_length": max_amplicon,
                "min_amplicon_length": min_amplicon,
                "threads": threads,
                "max_hsps": max_hsps,
                "query_coverage": query_coverage,
                "dust": dust,
                "strand": strand,
            },
            "summary": {
                "pair_count": len(reports),
                "specific_pairs": sum(1 for report in reports if report["specific"]),
                "off_target_pairs": sum(1 for report in reports if len(report["amplicons"]) > 1 or report["off_target_amplicon_count"] > 0),
                "on_target_pairs": sum(1 for report in reports if report["on_target_amplicon_count"] > 0),
                "incomplete_pairs": sum(1 for report in reports if report["status"] == "incomplete_pair"),
                "multiple_binding_site_pairs": sum(1 for report in reports if report["status"] == "multiple_binding_sites"),
                "off_target_hit_pairs": sum(1 for report in reports if report["left_off_target_hit_count"] or report["right_off_target_hit_count"]),
                "gapped_hit_pairs": sum(1 for report in reports if report["gapped_hit_count"]),
                "truncated_hit_pairs": sum(
                    1 for report in reports
                    if report["left_hits_truncated"] or report["right_hits_truncated"] or report["amplicons_truncated"]
                ),
                "scope": "whole-genome BLAST+; complete forward-plus/reverse-minus products only",
            },
            "reports": reports,
        }


_service: BlastService | None = None


def get_blast_service() -> BlastService:
    global _service
    if _service is None:
        _service = BlastService()
    return _service
