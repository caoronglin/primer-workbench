"""Health and readiness endpoints."""
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ...settings import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check():
    """Liveness check."""
    return {"status": "ok", "service": "primer-web"}


@router.get("/ready")
async def readiness_check():
    """Readiness check - verifies data directories exist and Primer3 engine is available."""
    settings = get_settings()
    checks = {
        "data_dir": settings.data_dir.exists(),
        "uploads_dir": settings.uploads_dir.exists(),
        "jobs_dir": settings.jobs_dir.exists(),
    }

    # Check Primer3 availability
    engine_ok = False
    engine_info = {"type": "unavailable"}
    try:
        from ...primer3_adapter import get_runner
        runner = get_runner()
        engine_info["type"] = type(runner).__name__
        engine_ok = True
    except Exception as e:
        engine_info["error"] = str(e)

    checks["primer3_engine"] = engine_ok

    all_ok = all(checks.values())
    payload = {
        "status": "ready" if all_ok else "not_ready",
        "checks": checks,
        "engine": engine_info,
    }
    return JSONResponse(status_code=200 if all_ok else 503, content=payload)
