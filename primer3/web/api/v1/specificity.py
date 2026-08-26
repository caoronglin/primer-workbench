"""Specificity checking endpoints."""

import json
from typing import Any

from fastapi import APIRouter, Form
from pydantic import BaseModel, Field

from ...errors import ValidationError
from ...services.blast_service import get_blast_service
from ...services.specificity_service import get_specificity_service
from ...workers import get_executor

router = APIRouter(tags=["specificity"])


class LocalSpecificityRequest(BaseModel):
    """Request body for single-primer local specificity check."""
    primer_seq: str = Field(..., description="Primer sequence to check")
    template_seq: str = Field(..., description="Template sequence to scan against")
    max_mismatches: int = Field(default=0, ge=0, le=5, description="Maximum allowed mismatches")


class LocalPairSpecificityRequest(BaseModel):
    """Request body for pair-based local specificity check."""
    sequence: str
    pairs: list[dict]


class BlastSpecificityRequest(BaseModel):
    """Primer-BLAST-style genome specificity request."""
    # Uploaded genome IDs are SHA-256 content hashes used by the storage layer.
    genome_id: str = Field(..., min_length=64, max_length=64, pattern=r"^[0-9a-fA-F]{64}$")
    pairs: list[dict[str, Any]] = Field(..., min_length=1, max_length=200)
    max_mismatches: int = Field(default=0, ge=0, le=5)
    word_size: int = Field(default=7, ge=4, le=20)
    evalue: float = Field(default=1000, gt=0)
    site_limit: int = Field(default=100, ge=1, le=1000)
    max_amplicon_length: int = Field(default=5000, ge=1, le=100000)


@router.get("/specificity/blast/status")
def blast_status():
    """Report whether local NCBI BLAST+ can be used without unpacking archives."""
    return get_blast_service().availability()


@router.post("/specificity/local")
def local_specificity(body: dict):
    """Check primer specificity within the provided template sequence.

    Supports two formats:
    1. Single-primer: {primer_seq, template_seq, max_mismatches} -> binding_sites list
    2. Pair-based: {sequence, pairs: [{left_sequence, right_sequence}]} -> per-pair report
    """
    service = get_specificity_service()

    # Single-primer mode
    if "primer_seq" in body and ("template_seq" in body or "sequence" in body):
        primer_seq = body.get("primer_seq", "")
        template_seq = body.get("template_seq") or body.get("sequence", "")
        max_mismatches = int(body.get("max_mismatches", 0))
        return service.check_local_single(primer_seq, template_seq, max_mismatches)

    # Pair-based mode
    sequence = body.get("sequence", "")
    pairs = body.get("pairs", [])
    max_mismatches = int(body.get("max_mismatches", 0))
    if not sequence or not pairs:
        raise ValidationError("Provide either {primer_seq, template_seq} or {sequence, pairs}")
    return service.local_check(sequence, pairs, max_mismatches)


@router.post("/specificity/genome")
def genome_specificity(
    genome_id: str = Form(...),
    pairs_json: str = Form(...),
    max_mismatches: int = Form(0),
):
    """Start genome-wide specificity check job."""
    pairs = json.loads(pairs_json)
    service = get_specificity_service()
    executor = get_executor()
    job = executor.submit(
        "specificity_check",
        service.genome_check,
        metadata={"genome_id": genome_id, "pair_count": len(pairs)},
        genome_id=genome_id,
        pairs=pairs,
        params={"max_mismatches": max_mismatches},
    )
    return {"job_id": job.job_id, "status": job.status}


@router.post("/specificity/blast")
def blast_specificity(body: BlastSpecificityRequest):
    """Start a local NCBI BLAST+ Primer-BLAST-style specificity job."""
    service = get_blast_service()
    executor = get_executor()
    params = body.model_dump(exclude={"genome_id", "pairs"})
    job = executor.submit(
        "specificity_check",
        service.check_genome,
        metadata={"genome_id": body.genome_id, "pair_count": len(body.pairs), "engine": "NCBI BLAST+"},
        genome_id=body.genome_id,
        pairs=body.pairs,
        params=params,
    )
    return {"job_id": job.job_id, "status": job.status, "engine": "NCBI BLAST+"}
