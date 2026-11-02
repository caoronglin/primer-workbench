"""Regression tests for task T1.2b backend fixes (whole-tree review 2026-09-26).

Each test pins one fix the main agent applied and, where useful, an adjacent
control so the test fails if the guard silently regresses again:

(a) _rank_pairs must order pair_penalty == 0.0 before 0.05. The old
    float(pair.get("pair_penalty", inf) or inf) turned the best possible
    penalty into inf and pushed it to the end.
(b) A single-primer design (primer_type="left") returns one Primer3 candidate
    per PRIMER_LEFT_* entry; _apply_pair_score used to run once after the loop
    so only the last candidate received quality_score.
(c) A truncated whole-genome specificity scan must not be reported as pass.
(d) An over-long batch sequence must be rejected by the length guard. Entry
    choice: BatchService.process_batch is the actual worker invoked by the
    async POST /api/v1/batch/design route; it catches ValidationError per row
    and records status == "error" rather than propagating, so the rejection
    contract asserted here is the row-level one (the route itself only
    returns a job id).
(e) Truncated Bowtie 1 hit evidence must not be reported as pass.
"""
from __future__ import annotations

import pandas as pd
import pytest

from primer3.web.genome import index_fasta, save_index


def _write_indexed_genome(directory, sequence: str):
    """Create a one-contig FASTA plus its index inside the directory."""
    fasta = directory / "reference.fa"
    fasta.write_text(f">chr1\n{sequence}\n", encoding="ascii")
    save_index(index_fasta(fasta), directory / "fasta_index.json")
    return fasta


class _FastaRepo:
    """Minimal UploadRepository surface used by genome_check."""

    def __init__(self, fasta, directory):
        self._fasta = fasta
        self._dir = directory

    def get_path(self, genome_id):
        return self._fasta

    def genome_dir(self, genome_id):
        return self._dir

    def get_genome_dir(self, genome_id):
        return self._dir


def test_rank_pairs_orders_zero_penalty_before_positive(monkeypatch):
    """(a) pair_penalty 0.0 is the best candidate, not an infinite penalty."""
    from primer3.web.services import design_service

    # Isolate the tie-break key: all earlier sort keys are equal.
    monkeypatch.setattr(
        design_service, "_multi_factor_validation",
        lambda pair, _constraints=None: pair,
    )
    pairs = [
        {"pair_id": "positive", "validation_status": "pass", "pair_penalty": 0.05},
        {"pair_id": "zero", "validation_status": "pass", "pair_penalty": 0.0},
    ]

    ranked = design_service._rank_pairs(pairs)

    assert [pair["pair_id"] for pair in ranked] == ["zero", "positive"]


def test_single_left_design_candidates_all_have_quality_score(client, test_sequence):
    """(b) every single-primer candidate is scored, not just the last one."""
    response = client.post(
        "/api/v1/design",
        json={"sequence": test_sequence, "primer_type": "left", "num_return": 5},
    )
    assert response.status_code == 200, response.text

    pairs = response.json()["pairs"]
    assert pairs, "single-primer design returned no candidates"
    for index, pair in enumerate(pairs):
        quality_score = pair.get("quality_score")
        assert quality_score not in (None, ""), f"candidate {index} has no quality_score"
        assert float(quality_score) >= 0.0


def test_truncated_genome_scan_is_not_reported_as_pass(tmp_path):
    """(c) a capped binding-site scan poisons the report with a warning."""
    from primer3.web.services.specificity_service import SpecificityService

    # AAAA and CCCC each occur twice, but site_limit=1 caps the scan.
    fasta = _write_indexed_genome(tmp_path, "AAAACCCCAAAACCCC")
    service = SpecificityService(
        upload_repo=_FastaRepo(fasta, tmp_path), thermo_service=object()
    )

    result = service.genome_check(
        "genome-id",
        [{"left_sequence": "AAAA", "right_sequence": "CCCC"}],
        params={"window_size": 100, "site_limit": 1, "require_unique": False},
    )
    report = result["reports"][0]

    assert report["left_sites_may_be_truncated"] is True
    assert report["right_sites_may_be_truncated"] is True
    assert report["status"] != "pass"
    assert any("truncated" in warning.lower() for warning in report["warnings"])
    assert result["pass_count"] == 0


def test_exhaustive_genome_scan_control_still_passes(tmp_path):
    """(c control) an uncapped scan is still allowed to report pass."""
    from primer3.web.services.specificity_service import SpecificityService

    fasta = _write_indexed_genome(tmp_path, "AAAACCCCGGGGTTTT")
    service = SpecificityService(
        upload_repo=_FastaRepo(fasta, tmp_path), thermo_service=object()
    )

    result = service.genome_check(
        "genome-id",
        [{"left_sequence": "AAAA", "right_sequence": "CCCC"}],
        params={"window_size": 100, "site_limit": 5, "require_unique": False},
    )
    report = result["reports"][0]

    assert report["left_sites_may_be_truncated"] is False
    assert report["status"] == "pass"


def test_over_long_batch_sequence_is_rejected(monkeypatch, tmp_path):
    """(d) the batch length guard rejects an over-long row before design."""
    from primer3.web import input_limits
    from primer3.web.errors import ValidationError
    from primer3.web.services.batch_service import BatchService

    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(input_limits, "MAX_REQUEST_SEQUENCE_LENGTH", 8)

    # The guard itself raises ValidationError...
    with pytest.raises(ValidationError):
        input_limits.enforce_text_length("ACGT" * 10, "sequence")

    # ...and process_batch turns that into a rejected row instead of running
    # Primer3 on the oversized sequence.
    service = BatchService()
    result = service.process_batch(
        pd.DataFrame([{"name": "too-long", "sequence": "ACGT" * 10}]),
        params={"sequence_column": "sequence", "name_column": "name"},
    )

    assert result["total_rows"] == 1
    assert result["failed_rows"] == 1
    row = result["rows"][0]
    assert row["status"] == "error"
    assert "exceed" in row["error"]
    assert "8" in row["error"]


def test_truncated_bowtie_evidence_is_not_reported_as_pass():
    """(e) capped Bowtie hit collections cannot yield a passing status."""
    from primer3.web.services.bowtie_service import BowtieService

    sam = "\n".join(
        [
            "pair1_left\t0\tchr1\t11\t255\t4M\t*\t0\t0\tAAGC\tIIII\tNM:i:0",
            "pair1_left\t0\tchr1\t21\t255\t4M\t*\t0\t0\tAAGC\tIIII\tNM:i:0",
            "pair1_right\t16\tchr1\t31\t255\t4M\t*\t0\t0\tGCTA\tIIII\tNM:i:0",
        ]
    )
    lengths = {"pair1_left": 4, "pair1_right": 4}
    parsed = BowtieService._parse_sam(sam, lengths, 1)
    assert getattr(parsed["pair1_left"], "truncated", False) is True

    reports = BowtieService()._make_reports(
        [{"pair_id": 0, "left_seq": "AAGC", "right_seq": "GCTA"}],
        parsed,
        {"pair1_left": "AAGC", "pair1_right": "GCTA"},
        lambda _hit: "AAGC",
        site_limit=1,
    )
    report = reports[0]

    assert report["left_hits_truncated"] is True
    assert report["status"] != "pass"


def test_untruncated_bowtie_evidence_control_still_passes():
    """(e control) the same pair without a capped hit collection passes."""
    from primer3.web.services.bowtie_service import BowtieService

    sam = "\n".join(
        [
            "pair1_left\t0\tchr1\t11\t255\t4M\t*\t0\t0\tAAGC\tIIII\tNM:i:0",
            "pair1_right\t16\tchr1\t31\t255\t4M\t*\t0\t0\tGCTA\tIIII\tNM:i:0",
        ]
    )
    lengths = {"pair1_left": 4, "pair1_right": 4}
    parsed = BowtieService._parse_sam(sam, lengths, 10)

    reports = BowtieService()._make_reports(
        [{"pair_id": 0, "left_seq": "AAGC", "right_seq": "GCTA"}],
        parsed,
        {"pair1_left": "AAGC", "pair1_right": "GCTA"},
        lambda _hit: "AAGC",
        site_limit=10,
    )
    report = reports[0]

    assert report["left_hits_truncated"] is False
    assert report["status"] == "pass"
