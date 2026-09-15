"""Primer3 engine info endpoint."""
from fastapi import APIRouter

from ..._version import app_version

router = APIRouter(tags=["engine"])

_engine_cache = None


@router.get("/engine")
async def engine_info():
    """Get information about the Primer3 engine."""
    global _engine_cache
    if _engine_cache is not None:
        return _engine_cache

    info = {
        "name": "primer-web",
        "version": app_version(),
        "bindings_available": False,
        "subprocess_available": False,
        "default_engine": "bindings",
        "primer3_version": "2.6.1",
        "primer3_py_version": "2.3.0",
    }

    try:
        import primer3 as _primer3
        import primer3.bindings as _bindings
        import primer3.thermoanalysis as _thermoanalysis

        # Loading both modules is the compatibility check, not an unused import.
        _ = _bindings, _thermoanalysis
        info["primer3_py_version"] = getattr(_primer3, "__version__", info["primer3_py_version"])
        info["bindings_available"] = True
    except ImportError:
        pass

    try:
        import primer3.core as _c
        info["subprocess_available"] = hasattr(_c, "primer3_core_available") and _c.primer3_core_available()
    except Exception:
        pass

    if not info["bindings_available"] and not info["subprocess_available"]:
        info["default_engine"] = "unavailable"
    elif not info["bindings_available"]:
        info["default_engine"] = "subprocess"

    _engine_cache = info
    return info
