"""Synthesis optimisation endpoint: submit a job, then read the report."""
import hashlib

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
        # A digest, not the payload: the executor caps a dedupe key at 4096
        # bytes, and embedding the sequence made every protein past roughly four
        # thousand residues fail submission with an opaque 500. Hashing keeps
        # identical requests deduplicating while the key length stops depending
        # on the input.
        dedupe_key=(
            f"synthesis:{body.input_kind}:{body.genetic_code}:{body.seed}:"
            f"{hashlib.sha256(body.sequence.encode()).hexdigest()}"
        ),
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
