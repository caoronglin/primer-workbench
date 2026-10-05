"""Cloning check endpoints: the enzyme catalogue and virtual digestion.

Digestion is synchronous on purpose. The measured cost of the worst case the UI
can ask for — every enzyme in the library against a 5 kb template — is ~230 ms
P50, so a persisted job would add queueing, cancellation and resume machinery
around an operation the user waits out anyway. The request bound (2 Mbase) is
what keeps it synchronous-safe.
"""
from fastapi import APIRouter

from ...errors import ValidationError
from ...schemas.cloning import DigestRequest
from ...services.cloning_service import CloningService, DigestUnavailableError

router = APIRouter(tags=["cloning"])


def get_cloning_service() -> CloningService:
    return CloningService()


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
