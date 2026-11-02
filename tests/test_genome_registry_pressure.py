"""High-contention regression checks for the process-local genome registry."""

import pytest

from scripts.benchmark_genome_registry import run_sample


@pytest.mark.parametrize("seed", [7, 19, 41])
def test_reader_delete_stress_preserves_exclusion_and_cleanup(seed):
    result = run_sample(seed=seed, workers=8, iterations=250, genomes=4)
    assert result["read"] + result["delete"] + result["blocked_read"] + result["blocked_delete"] == 2000
    assert result["blocked_read"] + result["blocked_delete"] > 0
