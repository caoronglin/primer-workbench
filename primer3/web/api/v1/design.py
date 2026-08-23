"""Primer design endpoints."""
from fastapi import APIRouter

from ...schemas.design import PrimerDesignRequest
from ...services.design_service import get_design_service

router = APIRouter(tags=["design"])


@router.post("/design")
def design_primers(request: PrimerDesignRequest):
    """Design primers for a given sequence.

    Runs synchronously in FastAPI's thread pool (not async) because Primer3
    calls are CPU-bound and must not block the event loop.
    """
    service = get_design_service()
    result = service.design(request.model_dump())
    return result
