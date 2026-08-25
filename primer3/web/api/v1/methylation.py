"""Experimental bisulfite methylation primer design endpoint."""
from fastapi import APIRouter

from ...schemas.methylation import MethylationDesignRequest, MethylationDesignResponse
from ...services.methylation_service import get_methylation_design_service

router = APIRouter(tags=["methylation"])


@router.post("/methylation/design", response_model=MethylationDesignResponse)
def design_methylation_primers(request: MethylationDesignRequest):
    """Design experimental BSP or MSP primers with MethPrimer-inspired rules."""
    return get_methylation_design_service().design(request.model_dump())
