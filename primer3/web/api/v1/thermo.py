"""Thermodynamic analysis endpoints."""

from fastapi import APIRouter
from pydantic import ValidationError as PydanticValidationError

from ...errors import ValidationError
from ...schemas.thermo import PairThermoRequest, ThermoRequest
from ...services.thermo_service import get_thermo_service

router = APIRouter(tags=["thermo"])


def _conditions(request) -> dict:
    """Return all validated reaction/model parameters for ThermoAnalysis."""
    return request.model_dump(exclude={"sequence", "left_sequence", "right_sequence"})


@router.post("/thermo")
def thermo_analysis(body: dict):
    """Run Primer3 nearest-neighbor thermodynamic analysis."""
    service = get_thermo_service()
    try:
        if "left_sequence" in body and "right_sequence" in body:
            request = PairThermoRequest(**body)
            return service.analyze_pair(
                request.left_sequence,
                request.right_sequence,
                **_conditions(request),
            )
        request = ThermoRequest(**body)
        return service.analyze_single(request.sequence, **_conditions(request))
    except PydanticValidationError as exc:
        raise ValidationError(str(exc)) from exc
