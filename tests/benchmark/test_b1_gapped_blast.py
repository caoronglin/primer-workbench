"""B1 gapped coverage through the real BLAST+ path.

BLAST+ is optional at runtime (the product falls back to Bowtie, which is
ungapped), so this module skips when ``blastn``/``makeblastdb`` are absent.
Set ``PRIMER_REQUIRE_BLAST_ENGINE=1`` to turn that skip into a failure in an
environment that is expected to provide BLAST+.

The assertion is a *capability* claim: the gapped paralog sites are admitted as
full-length alignments, flagged as gapped, and screened (``will_amplify`` is a
boolean rather than ``not_screened``). The biological expectation for these
constructions is recorded in the Batch D verification record, not asserted here.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from primer3.web.services.blast_service import BlastService
from primer3.web.thermo.hybridization import dg_criterion_enabled

pytestmark = pytest.mark.benchmark

ROOT = Path(__file__).parent
INDEL_IDS = ("indel_paralog_1bp", "indel_paralog_2bp", "indel_paralog_3bp")


class _BenchmarkUploads:
    """Minimal UploadRepository surface used by BlastService."""

    def __init__(self, fasta_path: Path, genome_dir: Path):
        self._fasta_path = fasta_path
        self._genome_dir = genome_dir

    def get_path(self, _genome_id: str) -> Path:
        return self._fasta_path

    def get_genome_dir(self, _genome_id: str) -> Path:
        return self._genome_dir


@pytest.fixture(scope="session")
def blast_engine(tmp_path_factory):
    availability = BlastService().availability()
    if not availability.get("available"):
        reason = availability.get("error", "BLAST+ is unavailable")
        if os.getenv("PRIMER_REQUIRE_BLAST_ENGINE") == "1":
            pytest.fail(f"B1 gapped gate dependency unavailable: {reason}")
        pytest.skip(f"engine=unavailable: {reason}")
    genome_dir = tmp_path_factory.mktemp("b1-blast") / "genome"
    genome_dir.mkdir()
    return {
        "service": BlastService(upload_repo=_BenchmarkUploads(ROOT / "genomes" / "synthetic_10kb.fa", genome_dir)),
        "genome_id": "b1-synthetic-reference-blast",
        "version": availability.get("version"),
        "source": availability.get("source"),
    }


@pytest.mark.skipif(not dg_criterion_enabled(), reason="PRIMER_DG_CRITERION=0 leaves extension not_screened")
def test_b1_gapped_cases_are_screened_by_blast(blast_engine, benchmark_cases):
    cases = {case["id"]: case for case in benchmark_cases}
    pairs = [
        {
            "pair_id": case_id,
            "left_sequence": cases[case_id]["left_sequence"],
            "right_sequence": cases[case_id]["right_sequence"],
            "expected_target": cases[case_id].get("expected_target"),
        }
        for case_id in INDEL_IDS
    ]
    result = blast_engine["service"].check_genome(
        blast_engine["genome_id"],
        pairs,
        params={"max_mismatches": 3, "max_gaps": 1, "site_limit": 8, "threads": 1, "max_amplicon_length": 2000},
    )
    reports = {str(report["pair_id"]): report for report in result["reports"]}
    assert set(reports) == set(INDEL_IDS)
    assert result["criterion"]["max_gap_openings"] == 1
    assert "gap" in result["criterion"]["gapped_sites"]

    baseline = json.loads((ROOT / "baselines.json").read_text(encoding="utf-8"))
    gapped_baseline = baseline["gapped_engine"]
    assert gapped_baseline["name"] == "NCBI BLAST+"
    assert set(gapped_baseline["case_ids"]) == set(INDEL_IDS)
    assert baseline["not_screened_capability"]["authoritative_engine"] == "NCBI BLAST+"

    cases = {case["id"]: case for case in benchmark_cases}
    outcomes = {}
    for case_id in INDEL_IDS:
        report = reports[case_id]
        outcomes[case_id] = report["will_amplify"]
        # Owner decision: BLAST is authoritative, so these paralogs are expected
        # to amplify; the ungapped Bowtie path stays not_screened for them.
        assert cases[case_id]["expected"] == "will_amplify", case_id
        assert report["will_amplify"] is gapped_baseline["expected_outcomes"][case_id], case_id
        assert report["gapped_hit_count"] >= 1, case_id
        assert report["will_amplify"] is not None, f"{case_id} must be screened by the gapped engine"
        left_gapped = [hit for hit in report["left_hits"] if hit.get("gapped")]
        assert left_gapped, case_id
        assert all(hit["gap_openings"] >= 1 for hit in left_gapped), case_id
        assert all(hit["binding_basis"] == "gapped_alignment" for hit in left_gapped), case_id
        assert all(hit["three_prime_seed_mismatches"] == 0 for hit in left_gapped), case_id

    print(
        "B1 gapped BLAST outcomes: "
        + json.dumps(
            {
                "engine": "NCBI BLAST+",
                "blast_version": result.get("blast_version"),
                "source": blast_engine.get("source"),
                "outcomes": outcomes,
                "gapped_hit_pairs": result["summary"]["gapped_hit_pairs"],
            },
            sort_keys=True,
        )
    )
