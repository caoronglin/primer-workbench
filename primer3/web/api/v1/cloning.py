"""Cloning check endpoints: the enzyme catalogue, virtual digestion, and
outward amplification on a circular template.

Digestion is synchronous on purpose. The measured cost of the worst case the UI
can ask for — every enzyme in the library against a 5 kb template — is ~230 ms
P50, so a persisted job would add queueing, cancellation and resume machinery
around an operation the user waits out anyway. The request bound (2 Mbase) is
what keeps it synchronous-safe.

Outward design also exposes an asynchronous job route for the production page.
"""
from fastapi import APIRouter

from ...errors import ValidationError
from ...schemas.cloning import DigestRequest, OutwardDesignRequest
from ...services.cloning_service import CloningService, DigestUnavailableError
from ...services.outward_design_service import OutwardDesignError, OutwardDesignService

router = APIRouter(tags=["cloning"])


def get_cloning_service() -> CloningService:
    return CloningService()


def get_outward_design_service() -> OutwardDesignService:
    return OutwardDesignService()


@router.get("/cloning/enzymes")
def list_enzymes():
    """Enzyme catalogue with the cut notation this build can stand behind."""
    try:
        return get_cloning_service().catalog()
    except DigestUnavailableError as exc:
        # No library: the UI must be able to tell "no enzymes" from "no engine".
        return {
            "engine": {"name": "biopython-restriction", "available": False, "error": str(exc)},
            "enzymes": [],
            "message": str(exc),
        }


@router.post("/cloning/digest")
def digest(body: DigestRequest):
    """Digest a pasted sequence or one stored template with an enzyme set."""
    try:
        return get_cloning_service().digest(body.model_dump())
    except DigestUnavailableError as exc:
        raise ValidationError(str(exc), details={"enzymes": body.enzymes}) from exc
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


@router.post("/cloning/outward-design")
def outward_design(body: OutwardDesignRequest):
    """Design an outward-facing pair on a circular template.

    Reports every interval as 0-based half-open on the submitted circle, and a
    product that crosses the origin as two segments rather than one start/end
    pair that does not exist.
    """
    try:
        return get_outward_design_service().design(body)
    except OutwardDesignError as exc:
        raise ValidationError(str(exc)) from exc
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def _outward_job(*, job, body):
    return get_outward_design_service().design(OutwardDesignRequest.model_validate(body), job=job).model_dump()


@router.post("/cloning/outward-design/jobs", status_code=202)
def outward_design_job(body: OutwardDesignRequest):
    """Queue a bounded circular design; cancellation is checked before publication."""
    import hashlib

    from ...workers.executor import get_executor

    payload = body.model_dump()
    digest = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
    job = get_executor().submit(
        "outward_design", _outward_job, body=payload,
        metadata={"resource_class": "cpu"}, priority="interactive",
        dedupe_key=f"outward:{digest}",
    )
    return {"job_id": job.job_id, "status": job.status}
