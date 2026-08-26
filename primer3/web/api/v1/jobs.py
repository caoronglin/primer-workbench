"""Job management and SSE progress endpoints."""

import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from ...errors import NotFoundError
from ...repositories.job_repository import get_job_repository

router = APIRouter(tags=["jobs"])


@router.get("/jobs/{job_id}")
async def get_job(request: Request, job_id: str):
    """Get job status and result."""
    repo = get_job_repository()
    job = repo.get(job_id, owner_id=getattr(request.state, "job_owner", None))  # Already returns dict via to_dict()
    if not job:
        raise NotFoundError("Job", job_id)
    return job


@router.get("/jobs")
async def list_jobs(request: Request, job_type: str | None = None, status: str | None = None, limit: int = 50):
    """List recent jobs."""
    repo = get_job_repository()
    return {"jobs": repo.list(job_type=job_type, status=status, limit=limit, owner_id=getattr(request.state, "job_owner", None))}


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(request: Request, job_id: str):
    """Cancel a running job."""
    repo = get_job_repository()
    cancelled = repo.cancel(job_id, owner_id=getattr(request.state, "job_owner", None))
    return {"job_id": job_id, "cancelled": cancelled}


@router.get("/jobs/{job_id}/events")
async def job_events(request: Request, job_id: str):
    """Stream job updates as named Server-Sent Events.

    Events are ``status`` (initial/current state), ``progress`` (progress
    object), and one terminal event (``completed``, ``failed`` or
    ``cancelled``).  Named events keep browser EventSource consumers from
    having to infer the payload shape.
    """
    repo = get_job_repository()
    job = repo.get_job(job_id, owner_id=getattr(request.state, "job_owner", None))
    if not job:
        raise NotFoundError("Job", job_id)

    def encode(event: str, payload: dict) -> str:
        return f"event: {event}\ndata: {json.dumps(payload, default=str)}\n\n"

    async def event_generator():
        queue: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def on_progress(data: dict):
            # Callback runs in worker thread; always schedule on the stream
            # loop captured above (get_event_loop() is invalid there on 3.11+).
            loop.call_soon_threadsafe(queue.put_nowait, data)

        job.subscribe(on_progress)
        terminal = {"completed", "failed", "cancelled"}
        try:
            state = job.to_dict()
            yield encode("status", state)
            if state["status"] in terminal:
                yield encode(state["status"], state)
                return
            while not await request.is_disconnected():
                try:
                    progress = await asyncio.wait_for(queue.get(), timeout=1.0)
                    yield encode("progress", progress)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                state = job.to_dict()
                if state["status"] in terminal:
                    yield encode(state["status"], state)
                    return
        finally:
            job.unsubscribe(on_progress)

    return StreamingResponse(
        event_generator(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )
