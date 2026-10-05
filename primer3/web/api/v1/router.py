"""API v1 router - aggregates all v1 endpoints."""
from fastapi import APIRouter

from . import (
    batch,
    cloning,
    design,
    engine,
    genome,
    health,
    jobs,
    local_data,
    methylation,
    presets,
    primer3,
    sequence,
    specificity,
    synthesis,
    thermo,
)

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(health.router)
api_router.include_router(engine.router)
api_router.include_router(primer3.router)
api_router.include_router(design.router)
api_router.include_router(thermo.router)
api_router.include_router(sequence.router)
api_router.include_router(genome.router)
api_router.include_router(specificity.router)
api_router.include_router(batch.router)
api_router.include_router(presets.router)
api_router.include_router(jobs.router)
api_router.include_router(local_data.router)
api_router.include_router(methylation.router)
api_router.include_router(cloning.router)
api_router.include_router(synthesis.router)
