"""Synthesis optimisation endpoint: submit a job, then read the report."""
import hashlib
import json

from fastapi import APIRouter, Request

from ...errors import NotFoundError, ValidationError
from ...repositories.job_repository import get_job_repository
from ...schemas.synthesis import (
    SynthesisJobResponse,
    SynthesisRequest,
    SynthesisTemplateRequest,
)
from ...services.synthesis_service import (
    SynthesisEngineUnavailableError,
    SynthesisService,
    codon_table_snapshot,
)
from ...settings import get_settings
from ...workers.executor import get_executor

router = APIRouter(tags=["synthesis"])


def get_synthesis_service() -> SynthesisService:
    return SynthesisService()


@router.post("/synthesis/optimize")
def optimize(body: SynthesisRequest):
    """Start a codon-optimisation job.

    Asynchronous because the solve is the slowest thing this service does: a
    long CDS with a homopolymer limit can run for minutes, and a synchronous
    request would hold a worker for that whole time with no way to cancel.
    """
    try:
        # Fail at submit time rather than inside the job: a caller with the
        # solver missing should be told now, not after watching a queued job
        # fail.
        codon_table_snapshot()
    except SynthesisEngineUnavailableError as exc:
        raise ValidationError(str(exc)) from exc

    # Hash the validated request, including defaults and every constraint.
    # Sequence-only hashing incorrectly reused an active job with other rules.
    payload = json.dumps(body.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    request_digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    executor = get_executor()
    job = executor.submit(
        "synthesis_optimize",
        get_synthesis_service().optimize,
        metadata={
            "input_kind": body.input_kind,
            "genetic_code": body.genetic_code,
            "seed": body.seed,
            "input_length": len(body.sequence),
            "engine": "dnachisel",
        },
        priority="interactive",
        # A fixed-length digest stays below the executor's 4096-byte cap even
        # at the declared 30k input limit. Keep list order: it reaches the solver.
        dedupe_key=f"synthesis:v2:{request_digest}",
        request=body,
        # Zero means "no deadline", which is the only honest spelling of that.
        timeout_seconds=get_settings().synthesis_timeout_seconds or None,
    )
    return SynthesisJobResponse(
        job_id=job.job_id,
        status=job.status,
        input_kind=body.input_kind,
        genetic_code=body.genetic_code,
        seed=body.seed,
    )


@router.post("/synthesis/jobs/{job_id}/save-template")
async def save_synthesis_template(job_id: str, body: SynthesisTemplateRequest, request: Request):
    """Persist a finished run as a new library entry derived from its source.

    The entry holds both the optimised product and the baseline it was derived
    from, so the original is not replaced by the thing derived from it. A run
    that is not `completed` has nothing worth persisting, so it is refused
    rather than saved as a half-finished record.
    """
    repo = get_job_repository()
    job = repo.get(job_id, owner_id=getattr(request.state, "job_owner", None))
    if not job:
        raise NotFoundError("Job", job_id)
    return get_synthesis_service().save_derived_template(job=job, name=body.name)
