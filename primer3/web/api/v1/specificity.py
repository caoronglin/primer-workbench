"""Specificity checking endpoints."""

import json
from typing import Any

from fastapi import APIRouter, Form
from pydantic import BaseModel, Field
from pydantic import ValidationError as PydanticValidationError

from ...errors import ValidationError
from ...schemas.specificity import BlastSpecificityRequest, BowtieSpecificityRequest
from ...services.blast_service import get_blast_service
from ...services.bowtie_service import get_bowtie_service
from ...services.specificity_service import get_specificity_service
from ...workers import get_executor

router = APIRouter(tags=["specificity"])


class LocalSpecificityRequest(BaseModel):
    """Request body for single-primer local specificity check."""
    primer_seq: str = Field(..., description="Primer sequence to check")
    template_seq: str | None = Field(default=None, description="Template sequence to scan against")
    max_mismatches: int = Field(default=0, ge=0, le=5, description="Maximum allowed mismatches")


class LocalPairSpecificityRequest(BaseModel):
    """Request body for pair-based local specificity check."""
    sequence: str = Field(..., min_length=1)
    pairs: list[dict[str, Any]] = Field(..., min_length=1, max_length=200)
    max_mismatches: int = Field(default=0, ge=0, le=5)



@router.get("/specificity/blast/status")
def blast_status():
    """Report whether local NCBI BLAST+ can be used without unpacking archives."""
    return get_blast_service().availability()


@router.get("/specificity/bowtie/status")
def bowtie_status():
    """Report whether Bowtie 1 and bowtie-build are available."""
    return get_bowtie_service().availability()

@router.post("/specificity/local")
def local_specificity(body: dict):
    """Check a primer or pair within a supplied local template."""
    service = get_specificity_service()

    try:
        if "primer_seq" in body and ("template_seq" in body or "sequence" in body):
            request = LocalSpecificityRequest(**body)
            template_seq = request.template_seq or body.get("sequence", "")
            return service.check_local_single(request.primer_seq, template_seq, request.max_mismatches)

        request = LocalPairSpecificityRequest(**body)
        return service.local_check(request.sequence, request.pairs, request.max_mismatches)
    except PydanticValidationError as exc:
        raise ValidationError(str(exc)) from exc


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


@router.post("/specificity/bowtie")
def bowtie_specificity(body: BowtieSpecificityRequest):
    """Start a Bowtie 1 mismatch-scoring job."""
    service = get_bowtie_service()
    availability = service.availability()
    if not availability.get("available"):
        raise ValidationError(availability.get("error") or "Bowtie 1 is unavailable.")
    if body.seqid is not None and body.position is None:
        raise ValidationError("position is required when seqid is provided")
    executor = get_executor()
    params = body.model_dump(exclude={"genome_id", "pairs"})
    job = executor.submit(
        "specificity_check",
        service.check_genome,
        metadata={"genome_id": body.genome_id, "pair_count": len(body.pairs), "engine": "Bowtie 1"},
        genome_id=body.genome_id,
        pairs=body.pairs,
        params=params,
    )
    return {"job_id": job.job_id, "status": job.status, "engine": "Bowtie 1", "scope": "10kb_window" if body.seqid else "whole_genome"}
