"""Specificity checking endpoints."""

import hashlib
import json
import re
from typing import Any

from fastapi import APIRouter, Form
from pydantic import BaseModel, Field, field_validator
from pydantic import ValidationError as PydanticValidationError

from ...errors import ValidationError
from ...input_limits import enforce_text_length
from ...repositories.upload_repository import get_upload_repository
from ...schemas.common import MAX_REQUEST_SEQUENCE_LENGTH
from ...schemas.specificity import (
    MAX_SPECIFICITY_PAIR_PAYLOAD_CHARS,
    BlastSpecificityRequest,
    BowtieSpecificityRequest,
    LegacyGenomeSpecificityRequest,
    _validate_specificity_pairs,
)
from ...services.blast_service import get_blast_service
from ...services.bowtie_service import get_bowtie_service
from ...services.specificity_service import get_specificity_service
from ...workers import get_executor

router = APIRouter(tags=["specificity"])
_CONTENT_ID_RE = re.compile(r"^[0-9a-f]{64}$", re.IGNORECASE)


def _specificity_dedupe_key(engine: str, genome_id: str, request_json: str) -> str:
    max_chars = MAX_SPECIFICITY_PAIR_PAYLOAD_CHARS + 16_384
    if len(request_json) > max_chars:
        raise ValidationError(f"Specificity request fingerprint exceeds {max_chars} characters")
    digest = hashlib.sha256()
    digest.update(f"{engine}:{genome_id}:".encode())
    digest.update(request_json.encode())
    return digest.hexdigest()


def _resolve_genome_id(genome_id: str) -> str:
    """Migrate a uniquely resolvable legacy genome label at the API boundary."""
    resolved = get_upload_repository().resolve_genome_id(genome_id)
    if not _CONTENT_ID_RE.fullmatch(resolved):
        raise ValidationError("Reference genome is unavailable. Select it again from Template Library.")
    return resolved.lower()


class LocalSpecificityRequest(BaseModel):
    """Request body for single-primer local specificity check."""
    primer_seq: str = Field(..., min_length=1, max_length=MAX_REQUEST_SEQUENCE_LENGTH, description="Primer sequence to check")
    template_seq: str | None = Field(default=None, max_length=MAX_REQUEST_SEQUENCE_LENGTH, description="Template sequence to scan against")
    max_mismatches: int = Field(default=0, ge=0, le=5, description="Maximum allowed mismatches")


class LocalPairSpecificityRequest(BaseModel):
    """Request body for pair-based local specificity check."""
    sequence: str = Field(..., min_length=1, max_length=MAX_REQUEST_SEQUENCE_LENGTH)
    pairs: list[dict[str, Any]] = Field(..., min_length=1, max_length=200)
    max_mismatches: int = Field(default=0, ge=0, le=5)

    @field_validator("pairs")
    @classmethod
    def validate_pair_payload(cls, pairs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # Local scans must not bypass genome-scan total payload/primer bounds.
        return _validate_specificity_pairs(pairs)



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
            # ``sequence`` is the legacy alias for ``template_seq``.  It is not a
            # field on the request model, so pydantic drops it and the value has
            # to be read out of the raw body -- which means the declared
            # max_length never applies to it.  Coerce exactly the way the
            # service does, then run the same cap over the result, so the alias
            # is not a way around it.
            raw_template = request.template_seq or body.get("sequence", "")
            template_seq = raw_template if isinstance(raw_template, str) else str(raw_template)
            enforce_text_length(template_seq, "template_seq")
            return service.check_local_single(request.primer_seq, template_seq, request.max_mismatches)

        request = LocalPairSpecificityRequest(**body)
        for pair in request.pairs:
            for key in ("left_seq", "right_seq", "left_sequence", "right_sequence"):
                value = pair.get(key)
                if isinstance(value, str):
                    enforce_text_length(value, key)
        return service.local_check(request.sequence, request.pairs, request.max_mismatches)
    except PydanticValidationError as exc:
        raise ValidationError(str(exc)) from exc


@router.post("/specificity/genome")
def genome_specificity(
    genome_id: str = Form(...),
    pairs_json: str = Form(...),
    max_mismatches: int = Form(0),
):
    """Start a bounded genome-wide specificity check job."""
    try:
        payload = LegacyGenomeSpecificityRequest(
            genome_id=genome_id,
            pairs=json.loads(pairs_json),
            max_mismatches=max_mismatches,
        )
    except json.JSONDecodeError as exc:
        raise ValidationError("pairs_json must contain a JSON list of primer pairs.") from exc
    except PydanticValidationError as exc:
        raise ValidationError(str(exc)) from exc

    genome_id = _resolve_genome_id(payload.genome_id)
    service = get_specificity_service()
    executor = get_executor()
    job = executor.submit(
        "specificity_check",
        service.genome_check,
        metadata={"genome_id": genome_id, "pair_count": len(payload.pairs)},
        priority="interactive",
        dedupe_key=_specificity_dedupe_key("legacy", genome_id, payload.model_dump_json()),
        genome_id=genome_id,
        pairs=payload.pairs,
        params={"max_mismatches": payload.max_mismatches},
    )
    return {"job_id": job.job_id, "status": job.status}


@router.post("/specificity/blast")
def blast_specificity(body: BlastSpecificityRequest):
    """Start a local NCBI BLAST+ Primer-BLAST-style specificity job."""
    genome_id = _resolve_genome_id(body.genome_id)
    service = get_blast_service()
    executor = get_executor()
    params = body.model_dump(exclude={"genome_id", "pairs"})
    job = executor.submit(
        "specificity_check",
        service.check_genome,
        metadata={"genome_id": genome_id, "pair_count": len(body.pairs), "engine": "NCBI BLAST+"},
        priority="interactive",
        dedupe_key=_specificity_dedupe_key("blast", genome_id, body.model_dump_json()),
        genome_id=genome_id,
        pairs=body.pairs,
        params=params,
    )
    return {"job_id": job.job_id, "status": job.status, "engine": "NCBI BLAST+"}


@router.post("/specificity/bowtie")
def bowtie_specificity(body: BowtieSpecificityRequest):
    """Start a Bowtie 1 mismatch-scoring job."""
    genome_id = _resolve_genome_id(body.genome_id)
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
        metadata={"genome_id": genome_id, "pair_count": len(body.pairs), "engine": "Bowtie 1"},
        priority="interactive",
        dedupe_key=_specificity_dedupe_key("bowtie", genome_id, body.model_dump_json()),
        genome_id=genome_id,
        pairs=body.pairs,
        params=params,
    )
    return {"job_id": job.job_id, "status": job.status, "engine": "Bowtie 1", "scope": "10kb_window" if body.seqid else "whole_genome"}
