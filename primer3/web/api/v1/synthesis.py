"""Synthesis optimisation endpoint: submit a job, then read the report."""
from fastapi import APIRouter

from ...errors import ValidationError
from ...schemas.synthesis import SynthesisJobResponse, SynthesisRequest
from ...services.synthesis_service import (
    SynthesisEngineUnavailableError,
    SynthesisService,
    codon_table_snapshot,
)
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
        dedupe_key=f"synthesis:{body.input_kind}:{body.genetic_code}:{body.seed}:{body.model_dump_json()}",
        request=body,
    )
    return SynthesisJobResponse(
        job_id=job.job_id,
        status=job.status,
        input_kind=body.input_kind,
        genetic_code=body.genetic_code,
        seed=body.seed,
    )
