"""Automatic whole-genome specificity workflow for completed primer designs."""
from __future__ import annotations

from typing import Any

from .blast_service import get_blast_service


def queue_automatic_blast(
    *,
    executor: Any,
    design_job_id: str,
    genome_id: str | None,
    pairs: list[dict[str, Any]],
    max_mismatches: int = 0,
) -> dict[str, Any]:
    """Queue genome-wide BLAST for a successful design when a genome is selected.

    The design request remains synchronous, while the potentially long BLAST
    database/search work runs as a persisted JobExecutor job."""
    if not genome_id:
        return {
            "specificity_status": "not_requested",
            "specificity_message": "No indexed reference genome was selected.",
        }
    if not pairs:
        return {
            "specificity_status": "skipped",
            "specificity_message": "No primer pairs were produced, so BLAST was skipped.",
        }

    blast = get_blast_service()
    availability = blast.availability()
    if not availability.get("available"):
        return {
            "specificity_status": "unavailable",
            "specificity_error": availability.get("error") or "Local NCBI BLAST+ is unavailable.",
        }

    normalized_pairs = [
        {
            "left_sequence": pair.get("left_seq") or pair.get("left_sequence") or "",
            "right_sequence": pair.get("right_seq") or pair.get("right_sequence") or "",
        }
        for pair in pairs
    ]
    job = executor.submit(
        "specificity_check",
        blast.check_genome,
        metadata={
            "genome_id": genome_id,
            "pair_count": len(normalized_pairs),
            "engine": "NCBI BLAST+",
            "automatic": True,
            "parent_design_job_id": design_job_id,
        },
        genome_id=genome_id,
        pairs=normalized_pairs,
        params={
            "max_mismatches": max(0, min(5, int(max_mismatches))),
            "site_limit": 100,
            "max_amplicon_length": 5000,
        },
    )
    return {
        "specificity_job_id": job.job_id,
        "specificity_status": job.status or "queued",
        "specificity_engine": "NCBI BLAST+",
        "specificity_message": "Whole-genome BLAST specificity verification queued.",
    }
