"""FastAPI application factory."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from ._version import app_version
from .api.v1 import api_router
from .errors import register_error_handlers
from .genome.references import get_genome_reference_registry
from .job_owner import JOB_OWNER_COOKIE, new_owner_token, reset_job_owner, set_job_owner
from .logging import register_middleware, resolve_log_level, setup_logging
from .maintenance import run_maintenance
from .settings import get_settings
from .workers import get_executor, get_io_executor, shutdown_io_executor

logger = logging.getLogger(__name__)


# ----- Legacy route helpers (module-level so they can be pickled by run_in_executor) -----

def _analyze_helper(svc, sequence, window_size):
    return svc.analyze(sequence, window_size=window_size)


def _thermo_helper(svc, body):
    # Filter out None values so service defaults apply
    params = {k: v for k, v in {
        "mv_conc": body.get("mv_conc"), "dv_conc": body.get("dv_conc"),
        "dntp_conc": body.get("dntp_conc"), "dna_conc": body.get("dna_conc"),
        "temp_c": body.get("temp_c"),
    }.items() if v is not None}
    if body.get("left_sequence") and body.get("right_sequence"):
        return svc.analyze_pair(
            body["left_sequence"], body["right_sequence"], **params
        )
    seq = body.get("sequence", "")
    if seq:
        return svc.analyze_single(seq, **params)
    return {"error": "Provide sequence or left_sequence+right_sequence"}


def _rc_helper(svc, body):
    seq = svc.reverse_complement(body.get("sequence", ""))
    return {"sequence": seq, "length": len(seq)}


def _extract_helper(svc, body):
    seq_in = body.get("sequence", "")
    start = body.get("start", 0)
    end = body.get("end", len(seq_in))
    sub = svc.subsequence(seq_in, start, end)
    return {"sequence": sub, "start": start, "end": end, "length": len(sub)}


def _filter_helper(svc, body):
    cleaned, removed = svc.clean_strict(body.get("sequence", ""))
    return {
        "filtered_sequence": cleaned,
        "removed_characters": removed,
        "original_length": len(body.get("sequence", "")),
        "filtered_length": len(cleaned),
    }


def _get_web_assets_dir() -> Path:
    pkg_dir = Path(__file__).parent.parent
    c = pkg_dir / "web_assets"
    if c.exists() and (c / "index.html").exists():
        return c
    return pkg_dir / "web_assets"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(resolve_log_level(settings.log_level))
    logger.info("Primer Web v%s starting...", app_version())
    logger.info("Data directory: %s", settings.data_dir)
    settings.ensure_dirs()
    executor = get_executor()
    # One process-wide registry: the worker loop takes reader references from
    # it and the genome service refuses deletes while one is held. Exposed on
    # app.state for diagnostics and tests, never persisted.
    app.state.executor = executor
    app.state.genome_references = get_genome_reference_registry()
    # All legacy run_in_executor(None, ...) calls share this bounded pool; do
    # not let asyncio create its larger per-loop default pool.
    asyncio.get_running_loop().set_default_executor(get_io_executor())
    queue_stats = executor.queue_stats()
    logger.info(
        "Job scheduler initialized with %d workers, %d pending queue slots, %d total admission slots, I/O lanes %d, external lanes %d",
        settings.max_workers,
        settings.job_queue_size,
        queue_stats["capacity"],
        settings.job_io_workers,
        settings.job_external_workers,
    )
    # Abandoned upload staging and per-window Bowtie caches are swept at
    # startup and then periodically: a long-running container would otherwise
    # keep both until the next restart (plan.md 2026-09-16 P2-4).
    try:
        run_maintenance(settings)
    except Exception:
        logger.warning("Startup retention sweep failed", exc_info=True)
    maintenance_task = None
    if settings.cleanup_interval_seconds > 0:
        maintenance_task = asyncio.create_task(_maintenance_loop(settings))
    core_name = "primer3_core.exe" if os.name == "nt" else "primer3_core"
    core_bin = Path(__file__).parent.parent / "src" / "libprimer3" / core_name
    if core_bin.exists():
        try:
            os.chmod(core_bin, 0o755)
        except Exception:
            pass
    yield
    logger.info("Primer Web shutting down...")
    if maintenance_task is not None:
        maintenance_task.cancel()
        with suppress(asyncio.CancelledError):
            await maintenance_task
    executor.shutdown(wait=False)
    shutdown_io_executor(wait=False)


async def _maintenance_loop(settings) -> None:
    """Run the retention sweep off the event loop at a bounded cadence."""
    loop = asyncio.get_running_loop()
    while True:
        await asyncio.sleep(settings.cleanup_interval_seconds)
        try:
            await loop.run_in_executor(get_io_executor(), run_maintenance, settings)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("Periodic retention sweep failed", exc_info=True)


class _RemoteOnlyGZipMiddleware(GZipMiddleware):
    """gzip large responses only for non-loopback clients.

    The workbench is local-first: a loopback request pays no meaningful transfer
    cost, so compressing it would trade CPU for nothing.  Remote/Hosted callers
    (bind to a non-loopback address, reverse proxy) still get the 6-7x smaller
    payload.
    """

    _LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1", "0.0.0.0"})

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            client = scope.get("client")
            host = client[0] if client else None
            if host in self._LOOPBACK_HOSTS:
                await self.app(scope, receive, send)
                return
        await super().__call__(scope, receive, send)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="D509引物设计平台 (D509 Primer Design Platform)",
        description="Local primer design workbench for PCR/qPCR/cloning/sequencing/CDS/promoter applications",
        version=app_version(),
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def job_owner_cookie(request: Request, call_next):
        owner = request.cookies.get(JOB_OWNER_COOKIE)
        created = not owner
        if created:
            owner = new_owner_token()
        request.state.job_owner = owner
        token = set_job_owner(owner)
        try:
            response = await call_next(request)
        finally:
            reset_job_owner(token)
        if created:
            response.set_cookie(
                JOB_OWNER_COOKIE,
                owner,
                httponly=True,
                samesite="lax",
                # Only mark the capability cookie Secure when this request
                # actually arrived over TLS (directly or via a proxy that sets
                # X-Forwarded-Proto); plain-http localhost must keep working.
                secure=request.url.scheme == "https",
                max_age=60 * 60 * 24 * 365,
                path="/",
            )
        return response

    @app.middleware("http")
    async def immutable_asset_cache(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/assets/") and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    # CORS is registered last so it wraps every other middleware: a rejected
    # oversized request (413 from RequestBodyLimitMiddleware) must still carry
    # CORS headers for browser clients (plan.md 2026-09-16 P2-1). Settings is
    # the single source, so .env works like every other variable and a
    # wildcard is rejected at startup (P1-1/P1-2).
    register_middleware(app, max_body_size=settings.max_upload_size)
    # Compress large responses for remote callers (genome lists can be several
    # MiB of repetitive JSON).  Loopback callers are intentionally exempt: on a
    # local socket the transfer is free, so gzip would only add CPU to the very
    # request it is meant to speed up.  Registered before CORS so CORS stays the
    # outermost middleware and still decorates every response.
    app.add_middleware(_RemoteOnlyGZipMiddleware, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)
    app.include_router(api_router)
    _register_legacy_routes(app)

    assets_dir = _get_web_assets_dir()
    assets_subdir = assets_dir / "assets"
    static_subdir = assets_dir / "static"

    if assets_dir.exists():
        if static_subdir.exists():
            app.mount("/static", StaticFiles(directory=str(static_subdir), html=True), name="static")
        if assets_subdir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_subdir), html=False), name="assets")

        @app.get("/")
        async def serve_index():
            p = assets_dir / "index.html"
            if p.exists():
                return FileResponse(str(p), headers={"Cache-Control": "no-cache"})
            return JSONResponse({"message": f"Primer Web {app_version()} API", "docs": "/docs"})

        @app.get("/index.html")
        async def serve_index_html():
            return await serve_index()

        @app.get("/{full_path:path}")
        async def spa_fallback(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            p = assets_dir / "index.html"
            if p.exists():
                return FileResponse(str(p), headers={"Cache-Control": "no-cache"})
            return JSONResponse({"detail": "Not found"}, status_code=404)
    else:
        @app.get("/")
        async def serve_index_dev():
            return JSONResponse({"message": f"Primer Web {app_version()} API", "docs": "/docs"})

    @app.get("/favicon.ico")
    async def favicon():
        return Response(status_code=204)

    return app


def _register_legacy_routes(app: FastAPI):
    """Legacy /api/* routes — all CPU-bound work is dispatched to a thread pool."""

    async def _run(fn, *args):
        loop = __import__("asyncio").get_running_loop()
        return await loop.run_in_executor(get_io_executor(), fn, *args)

    @app.post("/api/analyze")
    async def legacy_analyze(request: Request):
        body = await request.json()
        from .input_limits import enforce_text_length
        from .services.sequence_service import get_sequence_service
        enforce_text_length(body.get("sequence", ""), "sequence")
        svc = get_sequence_service()
        return await _run(_analyze_helper, svc, body.get("sequence", ""), body.get("window_size", 60))

    @app.post("/api/design")
    async def legacy_design(request: Request):
        body = await request.json()
        # The legacy route must enforce the same constraints as /api/v1/design.
        # PrimerDesignRequest rejects dangerous raw Primer3 args (file-path,
        # library, and raw region overrides) that were previously accepted here
        # and would make Primer3 open client-controlled paths.
        from pydantic import ValidationError as PydanticValidationError

        from .errors import ValidationError as AppValidationError
        from .schemas.design import PrimerDesignRequest
        try:
            validated = PrimerDesignRequest.model_validate(body)
        except PydanticValidationError as exc:
            errors = [{k: v for k, v in item.items() if k != "ctx"} for item in exc.errors()]
            raise AppValidationError("Request validation failed", details={"errors": errors})
        from .services.design_service import get_design_service
        svc = get_design_service()
        return await _run(svc.design, validated.model_dump())

    @app.get("/api/presets")
    async def legacy_presets():
        from .services.preset_service import get_preset_service
        svc = get_preset_service()
        return await _run(svc.list_presets)

    @app.get("/api/engine")
    async def legacy_engine():
        from .api.v1.engine import engine_info
        return await engine_info()

    @app.post("/api/thermo")
    async def legacy_thermo(request: Request):
        body = await request.json()
        from .input_limits import enforce_text_length
        from .services.thermo_service import get_thermo_service
        # _thermo_helper accepts sequence or left+right; bound whichever is used.
        enforce_text_length(body.get("sequence", ""), "sequence")
        enforce_text_length(body.get("left_sequence", ""), "left_sequence")
        enforce_text_length(body.get("right_sequence", ""), "right_sequence")
        svc = get_thermo_service()
        return await _run(_thermo_helper, svc, body)

    @app.post("/api/sequence/reverse-complement")
    async def legacy_rc(request: Request):
        body = await request.json()
        from .input_limits import enforce_text_length
        from .services.sequence_service import get_sequence_service
        enforce_text_length(body.get("sequence", ""), "sequence")
        svc = get_sequence_service()
        return await _run(_rc_helper, svc, body)

    @app.post("/api/sequence/extract")
    async def legacy_extract(request: Request):
        body = await request.json()
        from .input_limits import enforce_text_length
        from .services.sequence_service import get_sequence_service
        enforce_text_length(body.get("sequence", ""), "sequence")
        svc = get_sequence_service()
        return await _run(_extract_helper, svc, body)

    @app.post("/api/sequence/filter")
    async def legacy_filter(request: Request):
        body = await request.json()
        from .input_limits import enforce_text_length
        from .services.sequence_service import get_sequence_service
        enforce_text_length(body.get("sequence", ""), "sequence")
        svc = get_sequence_service()
        return await _run(_filter_helper, svc, body)
