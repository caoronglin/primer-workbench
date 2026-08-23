"""Thermodynamic analysis endpoints."""

from fastapi import APIRouter
from pydantic import ValidationError as PydanticValidationError

from ...schemas.thermo import ThermoRequest, PairThermoRequest
from ...services.thermo_service import get_thermo_service
from ...errors import ValidationError

router = APIRouter(tags=["thermo"])


@router.post("/thermo")
def thermo_analysis(body: dict):
    """Run thermodynamic analysis."""
    service = get_thermo_service()
    try:
        if "left_sequence" in body and "right_sequence" in body:
            req = PairThermoRequest(**body)
            result = service.analyze_pair(
                req.left_sequence, req.right_sequence,
                mv_conc=req.mv_conc, dv_conc=req.dv_conc,
                dntp_conc=req.dntp_conc, dna_conc=req.dna_conc, temp_c=req.temp_c,
            )
            return result
        else:
            req = ThermoRequest(**body)
            result = service.analyze_single(
                req.sequence,
                mv_conc=req.mv_conc, dv_conc=req.dv_conc,
                dntp_conc=req.dntp_conc, dna_conc=req.dna_conc, temp_c=req.temp_c,
            )
            return result
    except PydanticValidationError as e:
        raise ValidationError(str(e))
