"""Regression tests for the automatic BLAST route (R1-2) and BLAST env names (R1-5).

R1-2 -- ``queue_automatic_blast`` used to forward only ``pair_id`` /
``left_sequence`` / ``right_sequence``, so ``_expected_target_for_blast`` was
never called and every product came back ``unclassified`` with
``summary.on_target_pairs == 0`` on the factory-default path
(``bowtie_enabled=False``).

R1-5 -- ``PRIMER_BLAST_BIN`` was a shadow ``os.getenv`` read that outranked the
Settings-derived ``PRIMER_BLASTN_BIN`` and could never see ``.env``.

The end-to-end contrast runs the real vendored NCBI BLAST+ 2.17.0+ binaries.
"""
from __future__ import annotations

import random
from pathlib import Path
from types import SimpleNamespace

import pytest

from primer3.web.services import design_specificity_workflow as workflow
from primer3.web.services.blast_service import BlastService

ROOT = Path(__file__).resolve().parents[1]
BLAST_BIN = ROOT / "primer-data" / "tools" / "ncbi-blast-2.17.0+" / "bin"

_HAVE_REAL_BLAST = (BLAST_BIN / "blastn").is_file() and (BLAST_BIN / "makeblastdb").is_file()
_real_blast = pytest.mark.skipif(
    not _HAVE_REAL_BLAST, reason="vendored NCBI BLAST+ 2.17.0+ binaries are not available"
)


def _synthetic_genome(length: int = 3000, seed: int = 424242) -> str:
    rng = random.Random(seed)
    return "".join(rng.choice("ACGT") for _ in range(length))


def _revcomp(sequence: str) -> str:
    return sequence.translate(str.maketrans("ACGT", "TGCA"))[::-1]


def _design_like_pair(genome: str) -> dict:
    """A pair shaped like a real design candidate: 1-based inclusive coordinates."""
    return {
        "pair_id": "e2e-candidate",
        "left_seq": genome[1000:1020],
        "right_seq": _revcomp(genome[1200:1220]),
        "genome_seqid": "chr1",
        "left_genomic_start": 1001,
        "right_genomic_end": 1220,
        "product_size": 220,
    }


class _FakeBlast:
    def availability(self):
        return {"available": True, "version": "test"}

    def index_status(self, genome_id):
        return {"status": "ready"}


class _CapturingExecutor:
    def __init__(self):
        self.calls = []

    def submit(self, job_type, func, **kwargs):
        self.calls.append((job_type, func, kwargs))
        return SimpleNamespace(job_id="blast-job-1", status="queued")


class _Repo:
    def __init__(self, fasta: Path, genome_dir: Path):
        self._fasta = fasta
        self._genome_dir = genome_dir

    def get_path(self, genome_id):
        return self._fasta

    def genome_dir(self, genome_id):
        return self._genome_dir

    def get_genome_dir(self, genome_id):
        return self._genome_dir


def test_queue_automatic_blast_forwards_expected_target(monkeypatch):
    """The default (bowtie_enabled=False) route must keep the genomic coordinates."""
    monkeypatch.setattr(workflow, "get_blast_service", lambda: _FakeBlast())
    executor = _CapturingExecutor()
    pair = {
        "pair_id": 7,
        "left_seq": "ACGTACGT",
        "right_seq": "TGCATGCA",
        "genome_seqid": "chr1",
        "left_genomic_start": 101,
        "right_genomic_end": 220,
        "product_size": 120,
    }

    workflow.queue_automatic_blast(
        executor=executor, design_job_id="design-1", genome_id="g", pairs=[pair],
    )

    forwarded = executor.calls[0][2]["pairs"][0]
    assert forwarded["expected_target"] == {
        "seqid": "chr1", "left_start": 101, "right_end": 220, "product_size": 120,
    }
    for key in ("genome_seqid", "left_genomic_start", "right_genomic_end", "product_size"):
        assert forwarded[key] == pair[key]


@_real_blast
def test_default_blast_route_produces_on_target_with_real_blast(tmp_path, monkeypatch):
    """R1-2 end to end: the forwarded pair classifies ``on_target``, not ``unclassified``."""
    genome = _synthetic_genome()
    fasta = tmp_path / "ref.fa"
    fasta.write_text(">chr1\n" + genome + "\n", encoding="ascii")

    monkeypatch.delenv("PRIMER_BLAST_BIN", raising=False)
    monkeypatch.setenv("PRIMER_BLASTN_BIN", str(BLAST_BIN / "blastn"))
    monkeypatch.setenv("PRIMER_MAKEBLASTDB_BIN", str(BLAST_BIN / "makeblastdb"))

    pair = _design_like_pair(genome)
    # Independent coordinate check (1-based inclusive), never read back from code.
    assert genome.find(pair["left_seq"]) + 1 == pair["left_genomic_start"]
    assert genome.find(_revcomp(pair["right_seq"])) + len(pair["right_seq"]) == pair["right_genomic_end"]

    service = BlastService(upload_repo=_Repo(fasta, tmp_path))
    monkeypatch.setattr(workflow, "get_blast_service", lambda: service)

    executor = _CapturingExecutor()
    workflow.queue_automatic_blast(
        executor=executor, design_job_id="design-1", genome_id="g", pairs=[pair],
    )
    submitted = executor.calls[0][2]
    forwarded = submitted["pairs"][0]
    assert "expected_target" in forwarded

    result = service.check_genome("g", submitted["pairs"], submitted["params"])
    report = result["reports"][0]
    assert report["expected_target"] == forwarded["expected_target"]
    assert [amplicon["target_class"] for amplicon in report["amplicons"]] == ["on_target"]
    assert report["on_target_amplicon_count"] == 1
    assert result["summary"]["on_target_pairs"] >= 1
    assert result["summary"]["off_target_pairs"] == 0
    assert report["status"] == "single_amplicon"
    # Protective guard: the verdict rule itself is untouched -- a clean product
    # stays ``specific=True`` both with and without the expected target.
    assert report["specific"] is True

    # Contrast: the same pair without the expected target is unclassified/0 ...
    legacy_pair = {key: value for key, value in forwarded.items() if key != "expected_target"}
    legacy = service.check_genome("g", [legacy_pair], submitted["params"])["reports"][0]
    assert [amplicon["target_class"] for amplicon in legacy["amplicons"]] == ["unclassified"]
    assert legacy["on_target_amplicon_count"] == 0
    # ... and the fallback verdict is still True, so the fix restores
    # classification/counting and does not depend on flipping the judgement.
    assert legacy["specific"] is True

    # R1-4: a single-strand scope can never assemble a product; say so instead
    # of silently returning empty evidence.
    single_strand = service.check_genome(
        "g", submitted["pairs"], {**submitted["params"], "strand": "plus"},
    )
    single_report = single_strand["reports"][0]
    assert single_report["amplicons"] == []
    assert single_report["status"] == "incomplete_pair"
    assert single_strand.get("warnings"), "single-strand scope must carry an explicit warning"


def _touch_executables(directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    blastn = directory / "blastn"
    makeblastdb = directory / "makeblastdb"
    for path in (blastn, makeblastdb):
        path.write_text("#!/bin/sh\nexit 0\n", encoding="ascii")
        path.chmod(0o755)
    return blastn, makeblastdb


def _force_env_only_settings(monkeypatch):
    import primer3.web.services.blast_service as blast_service
    from primer3.web.settings import Settings

    monkeypatch.setattr(blast_service, "get_settings", lambda: Settings(_env_file=None))


def test_canonical_blastn_env_reaches_settings_and_resolver(tmp_path, monkeypatch):
    """R1-5: the documented PRIMER_BLASTN_BIN must reach Settings and _resolve_tools."""
    from primer3.web.settings import Settings

    blastn, makeblastdb = _touch_executables(tmp_path / "canonical")
    monkeypatch.delenv("PRIMER_BLAST_BIN", raising=False)
    monkeypatch.setenv("PRIMER_BLASTN_BIN", str(blastn))
    monkeypatch.setenv("PRIMER_MAKEBLASTDB_BIN", str(makeblastdb))

    assert Settings(_env_file=None).blastn_bin == str(blastn)
    _force_env_only_settings(monkeypatch)
    resolved_binary, resolved_make, source = BlastService(upload_repo=object())._resolve_tools()
    assert resolved_binary == blastn
    assert resolved_make == makeblastdb
    assert source == "configured"


def test_legacy_blast_bin_alias_resolves_through_settings(tmp_path, monkeypatch):
    """The historical name is a documented Settings alias, not an os.getenv shadow read."""
    from primer3.web.settings import Settings

    blastn, makeblastdb = _touch_executables(tmp_path / "legacy")
    monkeypatch.delenv("PRIMER_BLASTN_BIN", raising=False)
    monkeypatch.setenv("PRIMER_BLAST_BIN", str(blastn))
    monkeypatch.setenv("PRIMER_MAKEBLASTDB_BIN", str(makeblastdb))

    assert Settings(_env_file=None).blastn_bin == str(blastn)
    _force_env_only_settings(monkeypatch)
    resolved_binary, _resolved_make, source = BlastService(upload_repo=object())._resolve_tools()
    assert resolved_binary == blastn
    assert source == "configured"


def test_canonical_blastn_name_wins_over_legacy_alias(tmp_path, monkeypatch):
    """The legacy name must not outrank the canonical Settings-derived name."""
    from primer3.web.settings import Settings

    legacy_blastn, _legacy_make = _touch_executables(tmp_path / "legacy")
    canonical_blastn, canonical_make = _touch_executables(tmp_path / "canonical")
    monkeypatch.setenv("PRIMER_BLAST_BIN", str(legacy_blastn))
    monkeypatch.setenv("PRIMER_BLASTN_BIN", str(canonical_blastn))
    monkeypatch.setenv("PRIMER_MAKEBLASTDB_BIN", str(canonical_make))

    assert Settings(_env_file=None).blastn_bin == str(canonical_blastn)
    # A surviving ``os.getenv("PRIMER_BLAST_BIN")`` shadow read would return the
    # legacy path here, so this assertion fails on the pre-fix code.
    _force_env_only_settings(monkeypatch)
    resolved_binary, _resolved_make, source = BlastService(upload_repo=object())._resolve_tools()
    assert resolved_binary == canonical_blastn
    assert source == "configured"
