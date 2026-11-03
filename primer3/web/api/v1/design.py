"""Primer design endpoints."""
from fastapi import APIRouter

from ...errors import ValidationError
from ...schemas.design import PrimerDesignRequest
from ...services.design_service import get_design_service
from ...services.design_specificity_workflow import queue_automatic_blast, queue_automatic_specificity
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
        "coordinate_seqid": request.coordinate_seqid,
        "coordinate_offset": request.coordinate_offset,
        "coordinate_position": request.coordinate_position,
        "coordinate_start": request.coordinate_start,
        "coordinate_end": request.coordinate_end,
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
        history_result.pop("screening_candidates", None)
    job = executor.record_terminal(
        "primer_design",
        result=history_result,
        metadata={
            **metadata,
            "pair_count": result.get("pair_count", 0),
            "primer3_candidate_count": result.get("candidate_count", 0),
            "screening_candidate_count": result.get("screening_candidate_count", 0),
            "screening_prefilter": result.get("screening_prefilter"),
        },
    )
    try:
        # Coordinate context is retained for target annotations, but design-time
        # specificity is always queued as a persisted whole-genome job. The
        # synchronous 10 KB path remains available only to explicit legacy API
        # clients; non-paired designs do not submit a pair-specificity job.
        design_pairs = result.get("screening_candidates") or result.get("pairs", [])
        can_score_pairs = all(pair.get("left_seq") and pair.get("right_seq") for pair in design_pairs)
        if not can_score_pairs:
            specificity = {
                "specificity_status": "not_requested",
                "specificity_message": "Pair specificity requires both forward and reverse primers.",
            }
        elif request.bowtie_window_scoring and result.get("bowtie_status") == "completed":
            # Preserve the explicit legacy window mode without queueing a second
            # engine or replacing its report with a background result.
            specificity = {
                "specificity_status": "completed",
                "specificity_engine": "Bowtie 1",
                "specificity_message": "Legacy Bowtie 10 KB specificity scoring completed during design.",
            }
        elif not request.screen_specificity:
            # `screen_specificity` is the single opt-in for whole-genome
            # verification. `bowtie_enabled` only adds Bowtie evidence to a
            # screening the caller already asked for; it must never start one.
            # A disabled screening reports "not_requested" rather than any
            # verdict, so missing evidence can never read as a pass.
            specificity = {
                "specificity_status": "not_requested",
                "specificity_message": "Whole-genome specificity screening was not requested.",
                "blast_status": "not_requested",
                "bowtie_status": "not_requested",
            }
        elif request.bowtie_enabled:
            specificity = queue_automatic_specificity(
                executor=executor,
                design_job_id=job.job_id,
                genome_id=request.genome_id,
                pairs=design_pairs,
                max_bowtie_mismatches=request.bowtie_max_mismatches,
                max_blast_mismatches=request.specificity_max_mismatches,
                prefilter_metadata=result.get("screening_prefilter"),
            )
        else:
            specificity = queue_automatic_blast(
                executor=executor,
                design_job_id=job.job_id,
                genome_id=request.genome_id,
                pairs=design_pairs,
                max_mismatches=request.specificity_max_mismatches,
                prefilter_metadata=result.get("screening_prefilter"),
            )
    except Exception as exc:
        specificity = {
            "specificity_status": "failed",
            "specificity_error": str(exc),
            "specificity_message": "Automatic primer specificity verification could not be queued.",
        }
    if (
        specificity.get("specificity_engine") == "Bowtie 1"
        and (result.get("bowtie_status") != "completed" or not request.bowtie_window_scoring)
    ):
        specificity = {
            **specificity,
            "bowtie_status": specificity.get("specificity_status"),
            "bowtie_scope": "whole_genome",
            "bowtie_message": specificity.get("specificity_message"),
            "bowtie_error": specificity.get("specificity_error"),
        }
    return {
        **result,
        **specificity,
        "job_id": job.job_id,
        "task_mode": request.task_mode,
        "primer_type": request.primer_type,
        "genome_id": request.genome_id,
        "genome_name": genome_info.get("name") if genome_info else None,
        "coordinate_seqid": request.coordinate_seqid,
        "coordinate_offset": request.coordinate_offset,
        "coordinate_position": request.coordinate_position,
        "coordinate_start": request.coordinate_start,
        "coordinate_end": request.coordinate_end,
    }
