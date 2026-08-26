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
from pathlib import Path
from typing import Any

from ..errors import ValidationError
from ..repositories.upload_repository import UploadRepository, get_upload_repository
from ..settings import get_settings
from .sequence_service import clean_sequence

logger = logging.getLogger(__name__)

_BLAST_VERSION = "2.17.0+"
_EXTRACT_LOCK = threading.Lock()


def _progress(job, **kwargs):
    if job is not None and hasattr(job, "progress"):
        job.progress.update(**kwargs)
    if job is not None and hasattr(job, "cancellation_token"):
        job.cancellation_token.check()


def _safe_sequence(value: Any, label: str) -> str:
    sequence = clean_sequence(str(value or ""))
    sequence = "".join(base for base in sequence if base in {"A", "C", "G", "T", "N"})
    if len(sequence) < 8:
        raise ValidationError(f"{label} must contain at least 8 DNA bases")
    return sequence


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
            match = re.search(r"blastn:\s*([0-9][^\s]*)", text, re.IGNORECASE)
            return match.group(1) if match else _BLAST_VERSION
        except (OSError, subprocess.SubprocessError):
            return _BLAST_VERSION

    def availability(self) -> dict[str, Any]:
        """Return availability without unpacking the 280 MB archive."""
        configured = os.getenv("PRIMER_BLAST_BIN")
        binary_name = "blastn.exe" if platform.system() == "Windows" else "blastn"
        make_name = "makeblastdb.exe" if platform.system() == "Windows" else "makeblastdb"
        if configured:
            candidate = Path(configured).expanduser()
            if candidate.is_dir():
                candidate = candidate / binary_name
            make_candidate = candidate.with_name(make_name)
            if not make_candidate.is_file():
                fallback_make = shutil.which("makeblastdb")
                make_candidate = Path(fallback_make) if fallback_make else make_candidate
            if candidate.is_file() and make_candidate.is_file():
                return {"available": True, "source": "configured", "version": self._version(candidate)}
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
        configured = os.getenv("PRIMER_BLAST_BIN")
        if configured:
            binary = Path(configured).expanduser()
            if binary.is_dir():
                binary = binary / ("blastn.exe" if platform.system() == "Windows" else "blastn")
            if binary.is_file():
                makeblastdb = binary.with_name("makeblastdb" + (".exe" if binary.suffix == ".exe" else ""))
                if not makeblastdb.is_file():
                    makeblastdb_path = shutil.which("makeblastdb")
                    makeblastdb = Path(makeblastdb_path) if makeblastdb_path else Path("")
                if makeblastdb.is_file():
                    return binary, makeblastdb, "configured"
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
        database_dir.mkdir(parents=True, exist_ok=True)
        prefix = database_dir / "genome"
        manifest_path = database_dir / "manifest.json"
        source_state = {"size": fasta_path.stat().st_size, "mtime_ns": fasta_path.stat().st_mtime_ns}
        ready = False
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            ready = manifest.get("source") == source_state and any(database_dir.glob("genome.*"))
        except (OSError, ValueError):
            pass
        if ready:
            return prefix
        _progress(job, stage="blast_database", message="Building BLAST nucleotide database", percent=20)
        # BLAST stores the database basename inside index metadata. Building
        # under a temporary directory and renaming individual sidecars changes
        # that basename and produces a database that blastn cannot open.
        temp_database_dir = database_dir / ".build"
        if temp_database_dir.exists():
            shutil.rmtree(temp_database_dir)
        temp_database_dir.mkdir(parents=True, exist_ok=True)
        temp_prefix = temp_database_dir / "genome"
        command = [str(makeblastdb), "-in", str(fasta_path), "-dbtype", "nucl", "-parse_seqids", "-out", str(temp_prefix)]
        completed = subprocess.run(command, capture_output=True, text=True, timeout=3600, check=False)
        if completed.returncode != 0:
            shutil.rmtree(temp_database_dir, ignore_errors=True)
            raise ValidationError(f"makeblastdb failed: {(completed.stderr or completed.stdout).strip()[-800:]}")
        for sidecar in temp_database_dir.glob("genome.*"):
            sidecar.replace(database_dir / sidecar.name)
        shutil.rmtree(temp_database_dir, ignore_errors=True)
        manifest_path.write_text(json.dumps({"source": source_state}, indent=2), encoding="utf-8")
        return prefix

    @staticmethod
    def _parse_hits(output: str, query_lengths: dict[str, int], site_limit: int, max_mismatches: int) -> dict[str, list[dict[str, Any]]]:
        hits: dict[str, list[dict[str, Any]]] = {key: [] for key in query_lengths}
        for line in output.splitlines():
            columns = line.split("\t")
            if len(columns) < 13 or columns[0] not in query_lengths:
                continue
            qid, seqid = columns[0], columns[1]
            sstart, send = int(columns[2]), int(columns[3])
            length, mismatches, gaps = int(columns[4]), int(columns[5]), int(columns[6])
            qstart, qend = int(columns[7]), int(columns[8])
            if qstart != 1 or qend != query_lengths[qid] or mismatches + gaps > max_mismatches:
                continue
            hit = {
                "seqid": seqid,
                "start": min(sstart, send),
                "end": max(sstart, send),
                "strand": "+" if send >= sstart else "-",
                "length": length,
                "mismatches": mismatches,
                "gaps": gaps,
                "bitscore": float(columns[9]),
                "evalue": float(columns[10]),
                "identity": round(100 * (length - mismatches - gaps) / max(1, length), 2),
            }
            if len(hits[qid]) < site_limit:
                hits[qid].append(hit)
        return hits

    @staticmethod
    def _build_amplicons(
        left_hits: list[dict[str, Any]],
        right_hits: list[dict[str, Any]],
        max_amplicon: int,
        site_limit: int,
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

        amplicons: list[dict[str, Any]] = []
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
                while ri < len(rights) and rights[ri]["start"] <= left["end"]:
                    ri += 1
                for j in range(ri, len(rights)):
                    right = rights[j]
                    product_length = right["end"] - left["start"] + 1
                    if product_length <= max_amplicon:
                        amplicons.append({
                            "seqid": seqid,
                            "start": left["start"],
                            "end": right["end"],
                            "length": product_length,
                        })
                        if len(amplicons) >= site_limit:
                            return amplicons
                    elif right["start"] - left["start"] + 1 > max_amplicon:
                        # right.start is sorted ascending, so every later hit
                        # produces an even longer product.
                        break
        return amplicons

    def check_genome(self, genome_id: str, pairs: list[dict[str, Any]], params: dict[str, Any] | None = None, job=None) -> dict[str, Any]:
        params = params or {}
        max_mismatches = max(0, min(5, int(params.get("max_mismatches", 0))))
        site_limit = max(1, min(1000, int(params.get("site_limit", 100))))
        word_size = max(4, min(20, int(params.get("word_size", 7))))
        evalue = max(0.000001, float(params.get("evalue", 1000)))
        max_amplicon = max(1, min(100000, int(params.get("max_amplicon_length", 5000))))
        if not pairs:
            raise ValidationError("At least one primer pair is required")
        if len(pairs) > 200:
            raise ValidationError("At most 200 primer pairs can be checked in one BLAST job")
        fasta_path = self._uploads.get_path(genome_id)
        if fasta_path is None:
            raise ValidationError(f"Genome file not found: {genome_id}")
        genome_dir = self._uploads.get_genome_dir(genome_id)
        blastn, makeblastdb, source = self._resolve_tools()
        _progress(job, stage="blast_prepare", message="Preparing NCBI BLAST+", percent=5)
        database = self._database(fasta_path, genome_dir, makeblastdb, job)

        query_lengths: dict[str, int] = {}
        query_lines: list[str] = []
        normalized_pairs: list[dict[str, str]] = []
        for index, pair in enumerate(pairs):
            left = _safe_sequence(pair.get("left_sequence") or pair.get("left_seq"), f"Pair {index + 1} left primer")
            right = _safe_sequence(pair.get("right_sequence") or pair.get("right_seq"), f"Pair {index + 1} right primer")
            left_id, right_id = f"pair{index + 1}_left", f"pair{index + 1}_right"
            query_lengths[left_id], query_lengths[right_id] = len(left), len(right)
            query_lines.extend([f">{left_id}", left, f">{right_id}", right])
            normalized_pairs.append({"left": left_id, "right": right_id})
        with tempfile.TemporaryDirectory(prefix="primer-blast-", dir=str(get_settings().tmp_dir)) as temp_dir:
            query_path = Path(temp_dir) / "primers.fasta"
            output_path = Path(temp_dir) / "hits.tsv"
            query_path.write_text("\n".join(query_lines) + "\n", encoding="ascii")
            command = [
                str(blastn), "-task", "blastn-short", "-query", str(query_path), "-db", str(database),
                "-out", str(output_path), "-outfmt",
                "6 qseqid sseqid sstart send length mismatch gapopen qstart qend bitscore evalue sstrand qcovs",
                "-word_size", str(word_size), "-evalue", str(evalue), "-dust", "no", "-strand", "both",
                "-max_target_seqs", str(site_limit),
            ]
            _progress(job, stage="blast_search", message="Scanning reference with blastn-short", percent=45)
            completed = subprocess.run(command, capture_output=True, text=True, timeout=3600, check=False)
            if completed.returncode != 0:
                raise ValidationError(f"blastn failed: {(completed.stderr or completed.stdout).strip()[-800:]}")
            output = output_path.read_text(encoding="utf-8") if output_path.exists() else ""
        hits = self._parse_hits(output, query_lengths, site_limit, max_mismatches)
        reports: list[dict[str, Any]] = []
        for index, pair_ids in enumerate(normalized_pairs):
            left_hits = hits[pair_ids["left"]]
            right_hits = hits[pair_ids["right"]]
            amplicons = self._build_amplicons(left_hits, right_hits, max_amplicon, site_limit)
            reports.append({
                "pair_index": index,
                "left_hits": left_hits,
                "right_hits": right_hits,
                "amplicons": amplicons,
                "specific": len(amplicons) <= 1 and bool(left_hits) and bool(right_hits),
            })
        _progress(job, stage="blast_complete", message="BLAST specificity check complete", percent=100)
        return {
            "engine": "NCBI BLAST+",
            "blast_version": self._version(blastn),
            "source": source,
            "genome_id": genome_id,
            "parameters": {
                "task": "blastn-short", "word_size": word_size, "evalue": evalue,
                "max_mismatches": max_mismatches, "site_limit": site_limit,
                "max_amplicon_length": max_amplicon,
            },
            "summary": {
                "pair_count": len(reports),
                "specific_pairs": sum(1 for report in reports if report["specific"]),
                "off_target_pairs": sum(1 for report in reports if len(report["amplicons"]) > 1),
            },
            "reports": reports,
        }


_service: BlastService | None = None


def get_blast_service() -> BlastService:
    global _service
    if _service is None:
        _service = BlastService()
    return _service
