"""Primer design endpoints."""
from fastapi import APIRouter

from ...errors import ValidationError
from ...schemas.design import PrimerDesignRequest
from ...services.design_service import get_design_service
from ...services.design_specificity_workflow import queue_automatic_blast
from ...services.genome_service import get_genome_service
from ...workers import get_executor

router = APIRouter(tags=["design"])


@router.post("/design")
def design_primers(request: PrimerDesignRequest):
    """Design primers for a given sequence.

    Runs synchronously in FastAPI's thread pool (not async) because Primer3
    calls are CPU-bound and must not block the event loop.
    """
    service = get_design_service()
    executor = get_executor()
    request_data = request.model_dump()
    genome_info = None
    if request.genome_id:
        genome_info = get_genome_service().get_genome_info(request.genome_id)
        if not genome_info.get("indexed"):
            raise ValidationError(f"Reference genome is not indexed: {request.genome_id}")
    metadata = {
        "preset_id": request.preset_id,
        "sequence_id": request.sequence_id,
        "task_mode": request.task_mode,
        "primer_type": request.primer_type,
        "genome_id": request.genome_id,
        "genome_name": genome_info.get("name") if genome_info else None,
    }
    try:
        result = service.design(request_data)
    except Exception as exc:
        executor.record_terminal("primer_design", status="failed", error=str(exc), metadata=metadata)
        raise

    # Keep history useful without duplicating the raw Primer3 dump in every record.
    history_result = dict(result) if isinstance(result, dict) else result
    if isinstance(history_result, dict):
        history_result.pop("raw", None)
    job = executor.record_terminal(
        "primer_design",
        result=history_result,
        metadata={**metadata, "pair_count": result.get("pair_count", 0)},
    )
    try:
        specificity = queue_automatic_blast(
            executor=executor,
            design_job_id=job.job_id,
            genome_id=request.genome_id,
            pairs=result.get("pairs", []),
            max_mismatches=request.specificity_max_mismatches,
        )
    except Exception as exc:
        specificity = {
            "specificity_status": "failed",
            "specificity_error": str(exc),
            "specificity_message": "Automatic BLAST specificity verification could not be queued.",
        }
    return {
        **result,
        **specificity,
        "job_id": job.job_id,
        "task_mode": request.task_mode,
        "primer_type": request.primer_type,
        "genome_id": request.genome_id,
        "genome_name": genome_info.get("name") if genome_info else None,
    }
