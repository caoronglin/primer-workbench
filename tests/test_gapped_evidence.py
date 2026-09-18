"""Gapped-alignment criterion evidence (Batch D, plan.md 2026-09-16).

The B1 benchmark's three ``indel_paralog_*`` cases are ungapped-engine
capability coverage: the checked-in ``baselines.json`` records them as
``not_screened`` with the note "Indel cases are explicit unsupported-capability
coverage, not negative observations", and their ``expected`` field
(``will_not_amplify``) describes what an ungapped Hamming search can conclude,
not wet-lab behaviour.

This module exercises the product's gapped-capable BLAST path at the parser
level so the rule is pinned in every environment, including ones without
blastn:

* admission: full-length alignment (qstart=1, qend=query length, qcov=100)
  with at most ``max_gaps`` gap openings;
* evidence: gapped sites are flagged (``gapped``, ``gap_openings``,
  ``binding_basis``) instead of being silently folded into mismatches;
* extension: the shared three-prime pentamer Delta-G criterion decides
  ``will_amplify``; a gap only vetoes it when it lands in the 3' seed or the
  terminal base.

The parser input is derived from the checked-in fixture and ``cases.yaml`` so
it cannot drift from the benchmark construction. A real-blastn run lives in
``tests/benchmark/test_b1_gapped_blast.py`` and is skipped when BLAST+ is not
installed.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from primer3.web.services.blast_service import BlastService
from primer3.web.thermo.hybridization import dg_criterion_enabled

ROOT = Path(__file__).resolve().parent / "benchmark"
FIXTURE = ROOT / "genomes" / "synthetic_10kb.fa"
CASES = ROOT / "cases.yaml"
INDEL_IDS = ("indel_paralog_1bp", "indel_paralog_2bp", "indel_paralog_3bp")


def _records() -> dict[str, str]:
    records: dict[str, list[str]] = {}
    name: str | None = None
    for line in FIXTURE.read_text(encoding="ascii").splitlines():
        if line.startswith(">"):
            name = line[1:].split()[0]
            records[name] = []
        elif name:
            records[name].append(line.strip())
    return {key: "".join(value) for key, value in records.items()}


def _cases() -> dict[str, dict]:
    return {case["id"]: case for case in json.loads(CASES.read_text(encoding="utf-8"))["cases"]}


def _gapped_alignment_row(case: dict, records: dict[str, str]) -> str:
    """Build the blastn-short TSV row a gapped hit on the paralog would produce.

    The construction inserts 1-3 bases after primer position 11, so the query
    aligns with a single gap opening and the 3' end stays contiguous.
    """
    primer = case["left_sequence"]
    start = case["engine_input"]["left_start"]
    inserted = int(case["engine_input"]["construction"].rsplit("_", 1)[-1])
    subject = records[case["chromosome"]][start:start + len(primer) + inserted]
    assert subject[:11] == primer[:11]
    assert subject[11 + inserted:] == primer[11:]
    assert len(subject) == len(primer) + inserted

    query_aligned = primer[:11] + "-" * inserted + primer[11:]
    columns = [
        "pair1_left", case["chromosome"], str(start + 1), str(start + len(subject)),
        str(len(subject)), "0", "1", "1", str(len(primer)),
        "40.0", "1e-10", "plus", "100.0", query_aligned, subject,
    ]
    return "\t".join(columns)


@pytest.fixture(scope="module")
def indel_cases():
    cases = _cases()
    return [(case_id, cases[case_id]) for case_id in INDEL_IDS]


@pytest.mark.skipif(not dg_criterion_enabled(), reason="PRIMER_DG_CRITERION=0 leaves extension not_screened")
def test_gapped_hits_are_admitted_and_flagged(indel_cases):
    records = _records()
    from primer3.web.primer3_adapter import get_runner

    runner = get_runner()
    for case_id, case in indel_cases:
        row = _gapped_alignment_row(case, records)
        hits = BlastService._parse_hits(
            row, {"pair1_left": len(case["left_sequence"])},
            site_limit=8, max_mismatches=3, min_query_coverage=100.0, max_gaps=1,
            hybridization_runner=runner,
        )
        assert len(hits["pair1_left"]) == 1, case_id
        hit = hits["pair1_left"][0]
        assert hit["gapped"] is True, case_id
        assert hit["gap_openings"] == 1, case_id
        assert hit["binding_basis"] == "gapped_alignment", case_id
        assert hit["length"] == len(case["left_sequence"]) + 1, case_id
        # The insertion sits 11 bases from the 3' end: outside the pentamer seed.
        assert hit["three_prime_seed_mismatches"] == 0, case_id
        assert hit["three_prime_terminal_mismatch"] is False, case_id
        assert hit["gap_positions"] == [11], case_id


def test_gaps_beyond_the_admission_limit_are_rejected():
    records = _records()
    case = _cases()["indel_paralog_3bp"]
    row = _gapped_alignment_row(case, records)
    hits = BlastService._parse_hits(
        row, {"pair1_left": len(case["left_sequence"])},
        site_limit=8, max_mismatches=3, min_query_coverage=100.0, max_gaps=0,
        hybridization_runner=None,
    )
    assert hits["pair1_left"] == []


@pytest.mark.skipif(not dg_criterion_enabled(), reason="PRIMER_DG_CRITERION=0 leaves extension not_screened")
def test_gapped_site_is_screened_by_the_shared_three_prime_rule(indel_cases):
    """Freeze the current rule: the 3' end is intact, so the site is extendable.

    This is the documented conflict with the B1 ``expected`` field for these
    cases (see the module docstring and the Batch D verification record).
    Changing this outcome requires an intentional, reviewed criterion change.
    """
    records = _records()
    from primer3.web.primer3_adapter import get_runner

    runner = get_runner()
    case_id, case = indel_cases[0]
    row = _gapped_alignment_row(case, records)
    lengths = {"pair1_left": len(case["left_sequence"])}
    hits = BlastService._parse_hits(
        row, lengths, site_limit=8, max_mismatches=3, min_query_coverage=100.0, max_gaps=1,
        hybridization_runner=runner,
    )
    left_hit = hits["pair1_left"][0]
    risk = left_hit["binding_risk"]
    assert risk["extendable"] is True, case_id
    # 11 contiguous 3' bases match, then the inserted base itself matches the
    # primer's next base; the 12th comparison is the first mismatch. The
    # pentamer Delta-G seed (last 5 bases) is exact, so the site is extendable.
    assert risk["three_prime_match_len"] == 12, case_id
    assert left_hit["three_prime_seed_mismatches"] == 0, case_id
