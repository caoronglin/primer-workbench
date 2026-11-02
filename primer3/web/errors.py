"""Typed application errors and exception handlers."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class AppError(Exception):
    """Base application error with typed structure."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        error_code: str = "app_error",
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ):
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.details = details or {}
        self.headers = headers or {}
        super().__init__(message)


class ValidationError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(message, status_code=422, error_code="validation_error", details=details)


class NotFoundError(AppError):
    def __init__(self, resource: str, resource_id: str):
        super().__init__(
            f"{resource} not found: {resource_id}",
            status_code=404,
            error_code="not_found",
            details={"resource": resource, "id": resource_id},
        )


class FileTooLargeError(AppError):
    def __init__(self, size: int, max_size: int):
        super().__init__(
            f"File too large: {size} bytes exceeds maximum of {max_size} bytes",
            status_code=413,
            error_code="file_too_large",
            details={"size": size, "max_size": max_size},
        )


class InvalidSequenceError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(message, status_code=400, error_code="invalid_sequence", details=details)


class JobCancelledError(AppError):
    def __init__(self, job_id: str):
        super().__init__(
            f"Job {job_id} was cancelled",
            status_code=409,
            error_code="job_cancelled",
            details={"job_id": job_id},
        )


class ResourceBusyError(AppError):
    """Raised when a resource is in use and the request must not proceed.

    Used by the genome delete path: the payload is deleted first and the
    metadata afterwards, so a job still reading those bytes has to be told to
    wait rather than have the genome pulled out from under it. The blocking job
    ids travel in `details` so the UI can name what the user is waiting for.
    """

    def __init__(
        self,
        resource: str,
        *,
        job_ids: list[str] | None = None,
        operation: str = "operation",
    ):
        blocking = [job_id for job_id in (job_ids or []) if job_id]
        message = (
            f"Genome {resource} is in use; retry when the running job finishes."
            if blocking
            else f"Genome {resource} is being removed; retry once the current operation finishes."
        )
        super().__init__(
            message,
            status_code=409,
            error_code="resource_busy",
            details={
                "resource": resource,
                "resource_type": "genome",
                "operation": operation,
                "job_ids": blocking,
            },
        )


class SynthesisInfeasibleError(AppError):
    """Raised when the constraints cannot all hold on the given sequence.

    This is a distinct state, not a validation error and not a solver crash: the
    input is well formed, the solver ran, and the answer is "no". Reporting it
    as a failure would blame the tool for a request that is simply impossible,
    so the offending constraint travels with the message to make it actionable.
    """

    def __init__(self, *, constraint_id: str | None = None, detail: str = "", engine_error: str = ""):
        where = constraint_id or "the constraint set"
        message = f"No sequence satisfies {where} together with the other constraints."
        if detail:
            message = f"{message} {detail}"
        if engine_error:
            # Kept separate: the engine's own text is often an internal
            # AttributeError, which explains the failure but not the fix.
            message = f"{message} Solver detail: {engine_error}"
        super().__init__(
            message,
            status_code=422,
            error_code="synthesis_infeasible",
            details={"constraint_id": constraint_id, "engine_error": engine_error},
        )


class SynthesisNotSavableError(AppError):
    """Raised when a job that is not `completed` is asked to persist a template.

    A distinct state from "failed": the run may have failed, been cancelled or
    timed out, and none of those produce a sequence worth storing. Saving one
    anyway would put a partial record in the library wearing the appearance of
    a product, which is exactly what the report's independent re-check exists
    to prevent.
    """

    def __init__(self, *, status: str, job_id: str):
        super().__init__(
            f"Job {job_id} is '{status}', not 'completed'; there is no finished sequence to save.",
            status_code=422,
            error_code="synthesis_not_savable",
            details={"status": status, "job_id": job_id},
        )


class SynthesisResultUnavailableError(AppError):
    """Raised when a completed job's report cannot be read back.

    Distinct from "not savable": the run finished, so the honest report is that
    the result could not be retrieved, not that there was no result. Merging the
    two once produced a message saying a completed job was "not completed".
    """

    def __init__(self, *, job_id: str):
        super().__init__(
            f"Job {job_id} finished but its report could not be read back; nothing was saved.",
            status_code=500,
            error_code="synthesis_result_unavailable",
            details={"job_id": job_id},
        )


class SynthesisTimeoutError(AppError):
    """Raised when optimisation passes its deadline.

    A timeout is reported rather than returned as a partial sequence: a
    half-solved sequence that looks finished is the worse outcome, because the
    independent re-check would never get the chance to catch it.
    """

    def __init__(self, *, timeout_seconds: float, elapsed_ms: float = 0.0):
        super().__init__(
            f"Optimisation exceeded its {timeout_seconds:g}s deadline and was stopped; no sequence was produced.",
            status_code=504,
            error_code="synthesis_timeout",
            details={"timeout_seconds": timeout_seconds, "elapsed_ms": elapsed_ms},
        )


class JobQueueFullError(AppError):
    """Raised when the bounded worker queue cannot accept another job."""

    def __init__(self, queue_size: int, running: int, queued: int):
        super().__init__(
            "Job queue is full; retry when a worker becomes available.",
            status_code=429,
            error_code="job_queue_full",
            details={
                "queue_size": queue_size,
                "running": running,
                "queued": queued,
            },
            # The queue drains as workers finish; tell generic HTTP clients when
            # a retry is reasonable instead of only describing it in JSON.
            headers={"Retry-After": "1"},
        )


class Primer3Error(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(message, status_code=500, error_code="primer3_error", details=details)


def _error_response(
    request: Request,
    status_code: int,
    error_code: str,
    message: str,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build a problem+json style error response."""
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "error",
            "error": {
                "code": error_code,
                "message": message,
                "details": details or {},
                "request_id": request_id,
            },
        },
        headers=headers,
    )


def register_error_handlers(app: FastAPI) -> None:
    """Register exception handlers on the FastAPI app."""

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        return _error_response(
            request, exc.status_code, exc.error_code, exc.message, exc.details, exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        return _error_response(
            request,
            422,
            "validation_error",
            "Request validation failed",
            {"errors": [{k: v for k, v in item.items() if k != "ctx"} for item in exc.errors()]},
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        # Log the full error server-side, return generic message
        import logging
        logger = logging.getLogger("primer3.web")
        logger.exception("Unhandled error: %s", exc, exc_info=exc)
        return _error_response(request, 500, "internal_error", "Internal server error")
