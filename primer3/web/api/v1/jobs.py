"""Job management and SSE progress endpoints."""

import asyncio
import json
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from ...errors import NotFoundError
from ...repositories.job_repository import get_job_repository

router = APIRouter(tags=["jobs"])


@router.get("/jobs/queue")
async def get_queue_status(request: Request):
    """Return bounded-queue telemetry scoped to this browser capability."""
    owner_id = getattr(request.state, "job_owner", None)
    return get_job_repository().executor.owner_queue_stats(owner_id)


@router.get("/jobs/{job_id}")
async def get_job(request: Request, job_id: str):
    """Get job status and result."""
    repo = get_job_repository()
    job = repo.get(job_id, owner_id=getattr(request.state, "job_owner", None))  # Already returns dict via to_dict()
    if not job:
        raise NotFoundError("Job", job_id)
    return job


@router.get("/jobs")
async def list_jobs(
    request: Request,
    job_type: str | None = None,
    status: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    """List recent owned jobs as compact summaries by default.

    Full result/metadata payloads remain available only through
    ``GET /jobs/{job_id}``.
    """
    repo = get_job_repository()
    return {
        "jobs": repo.list(
            job_type=job_type,
            status=status,
            limit=limit,
            owner_id=getattr(request.state, "job_owner", None),
        )
    }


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
    object), and one terminal event (``completed``, ``failed``, ``cancelled`` or
    ``interrupted``).  Named events keep browser EventSource consumers from
    having to infer the payload shape.
    """
    repo = get_job_repository()
    job = repo.get_job(job_id, owner_id=getattr(request.state, "job_owner", None))
    if not job:
        raise NotFoundError("Job", job_id)

    def encode(event: str, payload: dict) -> str:
        return f"event: {event}\ndata: {json.dumps(payload, default=str)}\n\n"

    async def event_generator():
        # Keep only the newest progress snapshots; a slow SSE client must not
        # retain an unbounded queue of updates in memory.
        queue: asyncio.Queue = asyncio.Queue(maxsize=32)
        loop = asyncio.get_running_loop()

        def enqueue_progress(data: dict):
            try:
                if queue.full():
                    queue.get_nowait()
                queue.put_nowait(data)
            except asyncio.QueueEmpty:
                queue.put_nowait(data)
            except asyncio.QueueFull:
                # Another callback may have filled the queue between full() and
                # put_nowait(); dropping this stale snapshot is safe.
                pass

        def on_progress(data: dict):
            # Callback runs in worker thread; always schedule on the stream
            # loop captured above (get_event_loop() is invalid there on 3.11+).
            loop.call_soon_threadsafe(enqueue_progress, data)

        job.subscribe(on_progress)
        terminal = {"completed", "failed", "cancelled", "interrupted"}
        try:
            state = job.to_status_dict()
            yield encode("status", state)
            if state["status"] in terminal:
                yield encode(state["status"], state)
                return
            while not await request.is_disconnected():
                try:
                    progress = await asyncio.wait_for(queue.get(), timeout=1.0)
                    yield encode("progress", progress)
                except TimeoutError:
                    yield ": keepalive\n\n"
                state = job.to_status_dict()
                if state["status"] in terminal:
                    yield encode(state["status"], state)
                    return
        finally:
            job.unsubscribe(on_progress)

    return StreamingResponse(
        event_generator(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )
