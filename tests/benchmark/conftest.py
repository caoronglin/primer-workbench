from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parent


def _load_cases() -> list[dict]:
    payload = json.loads((ROOT / "cases.yaml").read_text(encoding="utf-8"))
    cases = payload.get("cases")
    if not isinstance(cases, list) or not cases:
        raise AssertionError("B1 cases.yaml must contain a non-empty cases list")
    return cases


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
    return {"path": path, "sequence": sequence}


@pytest.fixture(scope="session")
def benchmark_engine():
    # This is deliberately pure Python: Bowtie/BLAST remain optional runtime tools.
    return "python-fake-bowtie"
