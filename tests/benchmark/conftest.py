from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from primer3.web.genome import index_fasta_with_backend, save_index
from primer3.web.primer3_adapter import get_runner
from primer3.web.services.bowtie_service import BowtieService
from primer3.web.thermo.hybridization import binding_risk, dg_criterion_enabled

ROOT = Path(__file__).parent


def _real_engine_required() -> bool:
    return os.getenv("PRIMER_REQUIRE_B1_ENGINE") == "1" or bool(os.getenv("CI"))


def _unavailable_engine(reason: str, availability: dict) -> dict:
    if _real_engine_required():
        pytest.fail(f"B1 real-engine gate dependency unavailable: {reason}")
    return {
        "available": False,
        "engine": "unavailable",
        "reason": reason,
        "availability": availability,
    }


class _BenchmarkUploads:
    def __init__(self, fasta_path: Path, genome_dir: Path):
        self._fasta_path = fasta_path
        self._genome_dir = genome_dir

    def get_path(self, _genome_id: str) -> Path:
        return self._fasta_path

    def genome_dir(self, _genome_id: str) -> Path:
        """Read-only path accessor required by UploadRepository's split API."""
        return self._genome_dir

    def get_genome_dir(self, _genome_id: str) -> Path:
        return self._genome_dir


def _load_cases() -> list[dict]:
    payload = json.loads((ROOT / "cases.yaml").read_text(encoding="utf-8"))
    cases = payload.get("cases")
    if not isinstance(cases, list) or not cases:
        raise AssertionError("B1 cases.yaml must contain a non-empty cases list")
    return cases


def _pair_from_case(case: dict) -> dict:
    return {
        "pair_id": case["id"],
        "left_sequence": case["left_sequence"],
        "right_sequence": case["right_sequence"],
        "expected_seqid": case.get("expected_seqid"),
        "left_genomic_start": case.get("left_genomic_start"),
        "right_genomic_end": case.get("right_genomic_end"),
        "product_size": case.get("product_size"),
    }


def pytest_configure(config):
    config.addinivalue_line("markers", "benchmark: synthetic B1 benchmark")


@pytest.fixture(scope="session")
def benchmark_cases():
    return _load_cases()


@pytest.fixture(scope="session")
def benchmark_genome():
    path = ROOT / "genomes" / "synthetic_10kb.fa"
    records = path.read_text(encoding="ascii").splitlines()
    sequence = "".join(line.strip() for line in records if not line.startswith(">"))
    return {
        "path": path,
        "sequence": sequence,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


@pytest.fixture(scope="session")
def benchmark_engine(benchmark_genome, tmp_path_factory):
    """Prepare the actual product Bowtie service or report why it is unavailable."""
    availability = BowtieService().availability()
    if not availability.get("available"):
        return _unavailable_engine("Bowtie and bowtie-build are required for B1", availability)
    if not dg_criterion_enabled():
        return _unavailable_engine("PRIMER_DG_CRITERION=0 leaves B1 extension outcomes not_screened", availability)
    try:
        preflight = binding_risk("CTTAA", "CTTAA", runner=get_runner())
    except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
        return _unavailable_engine(f"hybridization runner is unavailable: {exc}", availability)
    if preflight.get("extendable") is None:
        return _unavailable_engine("hybridization runner produced a not_screened outcome", availability)

    genome_dir = tmp_path_factory.mktemp("b1-bowtie") / "genome"
    genome_dir.mkdir()
    index, _metadata = index_fasta_with_backend(benchmark_genome["path"], backend="python")
    save_index(index, genome_dir / "fasta_index.json")
    service = BowtieService(upload_repo=_BenchmarkUploads(benchmark_genome["path"], genome_dir))
    return {
        "available": True,
        "engine": f"bowtie-{availability.get('version', 'unknown')}",
        "service": service,
        "genome_id": "b1-synthetic-reference-v2",
        "availability": availability,
        "fixture_sha256": benchmark_genome["sha256"],
    }


@pytest.fixture(scope="session")
def benchmark_result(benchmark_engine, benchmark_cases):
    if not benchmark_engine["available"]:
        if _real_engine_required():
            pytest.fail(f"B1 real-engine gate dependency unavailable: {benchmark_engine['reason']}")
        pytest.skip(f"engine=unavailable: {benchmark_engine['reason']}")
    result = benchmark_engine["service"].check_genome(
        benchmark_engine["genome_id"],
        [_pair_from_case(case) for case in benchmark_cases],
        params={
            "max_mismatches": 3,
            "site_limit": 8,
            "threads": 1,
            "max_amplicon_length": 2000,
        },
    )
    # Keep individual not_screened reports intact. The benchmark test records
    # them explicitly and never converts them into negative observations.
    return result
