"""Genome upload, indexing, CDS scanning, and promoter design endpoints."""

import asyncio
import hashlib
import json
import threading
from typing import Literal

from fastapi import APIRouter, File, Form, Header, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from starlette.requests import ClientDisconnect

from ...errors import AppError, ValidationError
from ...primer3_args import validate_raw_primer3_args
from ...reference_resources import list_builtin_resources
from ...repositories.upload_repository import get_upload_repository
from ...schemas.genome import (
    FeatureTypeCatalog,
    GeneCdsJobResponse,
    GeneCdsRequest,
    GenomeRenameRequest,
    PromoterDesignRequest,
    PromoterDesignResult,
    SequenceTemplateCreateRequest,
)
from ...services.genome_service import get_genome_service
from ...settings import get_settings
from ...upload_limits import stage_request_limited
from ...workers import get_executor, get_io_executor

router = APIRouter(tags=["genome"])


async def _validate_fasta_upload(file: UploadFile) -> None:
    """Validate a genome upload as FASTA before persisting or indexing it."""
    loop = asyncio.get_running_loop()
    validator = get_upload_repository().storage
    await loop.run_in_executor(
        get_io_executor(),
        validator.validate_stream,
        file.file,
        file.filename or "upload.bin",
        file.content_type,
        "fasta",
    )


# ---------- Simple multipart FASTA upload (convenience endpoint) ----------
@router.post("/genomes")
async def upload_genome(
    file: UploadFile = File(...),
):
    """Upload a FASTA file (multipart/form-data) and immediately start indexing.

    Returns genome_id and the indexing job_id.
    """
    if not file.filename:
        raise ValidationError("A file must be provided")
    service = get_genome_service()
    await _validate_fasta_upload(file)
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(
        get_io_executor(), service.save_direct_stream, file.file, file.filename or "upload.bin", file.content_type, "fasta"
    )
    if result["file_size"] == 0:
        raise ValidationError("Uploaded file is empty")
    executor = get_executor()
    job = executor.submit(
        "genome_upload",
        service.index_uploaded_genome,
        metadata={"file_hash": result["file_hash"], "filename": result["filename"]},
        priority="background",
        dedupe_key=f"genome-index:{result['file_hash']}",
        file_hash=result["file_hash"],
        filename=result["filename"],
        stored_path=result["stored_path"],
    )
    return {
        "genome_id": result["file_hash"],
        "filename": result["filename"],
        "file_size": result["file_size"],
        "index_job": {"job_id": job.job_id, "status": job.status},
    }


@router.post("/genomes/from-sequence")
async def create_genome_from_sequence(body: SequenceTemplateCreateRequest):
    """Save a pasted template sequence as a single-contig FASTA genome.

    Mirrors upload_genome: persist, then start indexing so the template can be
    reused by BLAST/Bowtie specificity checks. Returns genome_id + job_id.
    """
    service = get_genome_service()
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(
        get_io_executor(),
        service.save_sequence_as_genome,
        body.name,
        body.sequence,
    )
    executor = get_executor()
    job = executor.submit(
        "genome_upload",
        service.index_uploaded_genome,
        metadata={"file_hash": result["file_hash"], "filename": result["filename"]},
        priority="background",
        dedupe_key=f"genome-index:{result['file_hash']}",
        file_hash=result["file_hash"],
        filename=result["filename"],
        stored_path=result["stored_path"],
    )
    return {
        "genome_id": result["file_hash"],
        "filename": result["filename"],
        "file_size": result["file_size"],
        "index_job": {"job_id": job.job_id, "status": job.status},
    }


# ---------- Chunked uploads (for large files) ----------
# One admission lock for "decide + submit" so two simultaneous ``complete``
# requests for the same upload cannot both inspect the staged directory before
# either has queued (or been handed) the shared job.  It is held only for the
# cheap preconditions and ``executor.submit`` -- never across the finalize work.
_upload_complete_lock = threading.Lock()


def _chunks_are_contiguous(chunk_sizes: list[int]) -> bool:
    """Return whether a staged chunk set exists and holds no empty chunk.

    ``chunk_sizes`` comes from :func:`_staged_chunk_sizes`, which lists the
    index-ordered ``chunk_*`` files: a hole would leave the highest index
    greater than ``len(chunk_sizes) - 1``, which the caller detects.  Zero-byte
    chunks are rejected because concatenating them would silently corrupt the
    assembled payload.
    """
    return bool(chunk_sizes) and all(size > 0 for size in chunk_sizes)


def _staged_chunk_sizes(upload_dir) -> list[int] | None:
    """Return staged chunk sizes in index order, or None when listing fails."""
    try:
        staged = sorted(
            (int(path.name.split("_", 1)[1]), path.stat().st_size)
            for path in upload_dir.glob("chunk_*")
            if path.is_file()
        )
    except (OSError, ValueError):
        return None
    return [size for _index, size in staged]


def _staged_chunk_span(upload_dir) -> int | None:
    """Highest staged chunk index, or None when no chunk file is present."""
    try:
        indices = [
            int(path.name.split("_", 1)[1])
            for path in upload_dir.glob("chunk_*")
            if path.is_file()
        ]
    except (OSError, ValueError):
        return None
    return max(indices) if indices else None


def _declared_file_size(upload_dir) -> int | None:
    """Read the declared byte total from the staged ``meta.json``, if present.

    The manifest is the public artifact ``init_upload`` publishes (its contents
    are exactly the init response); reading the file keeps the endpoint off
    ``UploadStorage._read_meta`` while still letting it validate the cheap
    "are all declared bytes staged" condition.
    """
    try:
        with (upload_dir / "meta.json").open(encoding="utf-8") as handle:
            declared = json.load(handle).get("file_size")
    except (OSError, ValueError, AttributeError):
        return None
    if isinstance(declared, bool) or not isinstance(declared, int) or declared < 0:
        return None
    return declared


def _upload_filename(upload_dir) -> str:
    """Best-effort client filename for history labels; empty when unreadable.

    The storage layer keeps ``meta.json`` in the staged directory.  Only the
    public manifest file is read (never ``UploadStorage._read_meta``), and a
    malformed manifest is not fatal here: the job's own finalize step reports
    the authoritative error.
    """
    try:
        with (upload_dir / "meta.json").open(encoding="utf-8") as handle:
            name = json.load(handle).get("filename")
    except (OSError, ValueError, AttributeError):
        return ""
    return name if isinstance(name, str) else ""


def _published_upload(upload_id: str, storage=None) -> dict | None:
    """Return the already-finalized genome for ``upload_id``, if it exists.

    ``UploadStorage.complete_upload`` deletes the staged directory once the
    payload is published, so after a successful finalize the upload id can no
    longer be resolved from ``tmp``.  The published manifest the storage layer
    writes for every genome records ``upload_id``, which makes a repeated
    ``complete`` idempotent instead of destructive.
    """
    storage = storage or get_upload_repository().storage
    for meta_path in storage.uploads_dir.glob("*/*/meta.json"):
        try:
            with meta_path.open(encoding="utf-8") as handle:
                meta = json.load(handle)
        except (OSError, ValueError):
            continue
        if meta.get("upload_id") == upload_id and meta.get("file_hash"):
            return meta
    return None


def _progress(job, *, percent: float | None = None, message: str = "", stage: str = "") -> None:
    """Report job progress when a job is attached, mirroring the service helper."""
    if job is not None and hasattr(job, "progress"):
        job.progress.update(percent=percent, message=message, stage=stage)


def _complete_upload_job(upload_id: str, job=None) -> dict:
    """Finalize one chunked upload and index it, as a single background job.

    Module level (not a service method) so the service layer stays free of
    FastAPI/worker types while the API layer can still drive both steps of the
    upload workflow.  ``job`` is injected by ``JobExecutor``; it both reports
    progress and carries the cancellation token.

    Progress is a coarse *stage estimate*: the finalize step (concatenate,
    expand, validate, hash) is handed 10%->60%, and the indexing step that
    reports its own real percentages continues from 60%->100%.  No attempt is
    made to fabricate a finer percentage for work that cannot report one.
    """
    service = get_genome_service()
    storage = get_upload_repository().storage
    _progress(job, percent=10, message="Finalizing upload...", stage="finalizing")
    if job is not None:
        job.cancellation_token.check()

    try:
        upload = _published_upload(upload_id, storage)
        if upload is not None:
            # The staged directory is gone and the genome is already published:
            # this upload was finalized by an earlier request, so do not fail.
            recovered = True
            _progress(job, percent=60, message="Upload already finalized; indexing...", stage="finalizing")
        else:
            recovered = False
            upload = service.complete_upload(upload_id)
    except AppError as exc:
        # ``JobExecutor`` records ``str(error)`` only, which would drop
        # ``error_code`` for clients.  Prefix it so ``job.error`` stays readable
        # and machine-matchable without touching the executor.
        code = getattr(exc, "error_code", "") or "app_error"
        raise AppError(f"{code}: {exc}", status_code=exc.status_code, error_code=code) from exc

    if job is not None:
        # Finalize is the only uninterruptible step (storage publishes the
        # payload atomically).  Re-checking immediately after it returns means a
        # cancel that arrived while it ran still stops indexing and leaves the
        # job ``cancelled`` rather than a half-finished success.
        job.cancellation_token.check()
    _progress(job, percent=60, message="Upload finalized; indexing genome...", stage="indexing")

    # The executor cannot register this job against a genome id at submission
    # time (the content hash only becomes known after finalize).  Hold the reader
    # reference explicitly for the indexing phase, so a concurrent DELETE of the
    # freshly published genome is refused with 409 instead of deleting bytes
    # underneath a running index job.
    from ...genome.references import get_genome_reference_registry

    with get_genome_reference_registry().reference(
        upload["file_hash"], "genome_upload", job_id=getattr(job, "job_id", None)
    ):
        index = service.index_uploaded_genome(
            upload["file_hash"],
            filename=upload.get("filename", ""),
            stored_path=upload.get("stored_path", ""),
            job=job,
        )
    _progress(job, percent=100, message="Genome upload complete", stage="indexing")
    return {
        "genome_id": upload["file_hash"],
        "upload": upload,
        "index": index,
        "recovered": recovered,
    }


@router.post("/uploads")
async def init_or_direct_upload(
    file: UploadFile | None = File(None),
    filename: str | None = Form(None),
    file_size: int | None = Form(None),
):
    """Handle uploads: small files via multipart, large via chunked init."""
    service = get_genome_service()
    if file is not None:
        await _validate_fasta_upload(file)
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            get_io_executor(), service.save_direct_stream, file.file, file.filename or "upload.bin", file.content_type, "fasta"
        )
        result["detected_format"] = "fasta"
        executor = get_executor()
        job = executor.submit(
            "genome_upload",
            service.index_uploaded_genome,
            metadata={"file_hash": result["file_hash"], "filename": result["filename"]},
            priority="background",
            dedupe_key=f"genome-index:{result['file_hash']}",
            file_hash=result["file_hash"],
            filename=result["filename"],
            stored_path=result["stored_path"],
        )
        return {"upload": result, "index_job": {"job_id": job.job_id, "status": job.status},
                "genome_id": result["file_hash"]}
    else:
        if not filename or file_size is None:
            raise ValidationError("filename and file_size required for chunked upload init")
        loop = asyncio.get_running_loop()
        validator = get_upload_repository().storage
        return await loop.run_in_executor(
            get_io_executor(), validator.init_upload, filename, file_size, None, "fasta"
        )


@router.post("/uploads/{upload_id}/chunks")
async def upload_chunk(
    request: Request,
    upload_id: str,
    chunk_index: int = Query(0),
    x_chunk_sha256: str | None = Header(None),
):
    """Stream one raw chunk to disk before atomically publishing it to storage."""
    storage = get_upload_repository().storage
    try:
        staged_path, _size = await stage_request_limited(request, storage.tmp_dir, get_settings().chunk_size)
    except ClientDisconnect:
        # A browser refresh/cancel or a flaky link can abort the chunk body after
        # some bytes arrived.  ``stage_request_limited`` already deleted the
        # partial ``.chunk-request-*.part`` file and no upload metadata was
        # touched, so the chunk stays re-sendable.  Answer 499 (nginx
        # "client closed request") rather than letting the exception become an
        # ASGI 500 + ERROR traceback; uvicorn discards the response body once the
        # socket is gone, so this is best-effort bookkeeping for logs/clients.
        return JSONResponse(
            status_code=499,
            content={
                "detail": "Client disconnected while streaming the chunk.",
                "upload_id": upload_id,
                "chunk_index": chunk_index,
            },
        )
    try:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            get_io_executor(), get_genome_service().write_upload_chunk_file,
            upload_id, chunk_index, staged_path, x_chunk_sha256,
        )
    finally:
        staged_path.unlink(missing_ok=True)


@router.post("/uploads/{upload_id}/complete")
def complete_upload(upload_id: str):
    """Accept a finished chunked upload and queue finalize + indexing.

    Only cheap preconditions run in the request: the staged directory/chunk set
    must exist and be contiguous.  The expensive work (concatenate, expand,
    validate, hash, index) is one background job, so the request answers 202
    immediately and the client tracks it through ``GET /jobs/{job_id}``.

    Idempotency: while that job is active, ``dedupe_key`` hands the same job to
    a repeated call; once it has finished, the staged directory is gone and the
    published manifest for this upload id is returned instead of a second
    finalize.  ``_upload_complete_lock`` makes the "inspect then submit"
    decision atomic for two simultaneous requests.
    """
    storage = get_upload_repository().storage
    upload_dir = storage.tmp_dir / upload_id
    with _upload_complete_lock:
        # 后台发布会移走分块并删除临时目录；先复用活动任务，
        # 避免在其清理与 manifest 发布之间误报分块缺失。
        executor = get_executor()
        dedupe_key = f"upload-finalize:{upload_id}"
        active = executor.reuse_active("genome_upload", dedupe_key)
        if active is not None:
            return JSONResponse(
                status_code=202,
                content={"job_id": active.job_id, "status": active.status,
                         "upload_id": upload_id, "phase": "finalizing"},
            )
        if not upload_dir.exists():
            published = _published_upload(upload_id, storage)
            if published is not None:
                # Already finalized by an earlier (possibly lost) response.
                return JSONResponse(
                    status_code=200,
                    content={
                        "genome_id": published["file_hash"],
                        "upload_id": upload_id,
                        "phase": "finalized",
                        "recovered": True,
                    },
                )
            raise AppError(
                f"Upload {upload_id} not found",
                status_code=404,
                error_code="upload_not_found",
            )

        chunk_sizes = _staged_chunk_sizes(upload_dir)
        chunk_span = _staged_chunk_span(upload_dir)
        declared_size = _declared_file_size(upload_dir)
        # Reject the two cheap, unambiguous cases in the request instead of
        # queueing a job that can only fail: a gap in the staged index range
        # (``0..span``) cannot be concatenated in order, and a byte total below
        # the declared ``file_size`` cannot become the promised payload.  The
        # byte total is only rejected when it is *smaller*; a larger total also
        # fails finalize, but that path is left to the job so this endpoint never
        # needs to know the negotiated chunk size.
        if (
            chunk_sizes is None
            or chunk_span is None
            or chunk_span + 1 != len(chunk_sizes)
            or not _chunks_are_contiguous(chunk_sizes)
            or (declared_size is not None and sum(chunk_sizes) < declared_size)
        ):
            raise AppError("Missing upload chunks", error_code="upload_chunks_missing")

        job = executor.submit(
            "genome_upload",
            _complete_upload_job,
            metadata={"upload_id": upload_id, "filename": _upload_filename(upload_dir)},
            priority="background",
            dedupe_key=dedupe_key,
            upload_id=upload_id,
        )
        return JSONResponse(
            status_code=202,
            content={
                "job_id": job.job_id,
                "status": job.status,
                "upload_id": upload_id,
                "phase": "finalizing",
            },
        )


@router.delete("/uploads/{upload_id}")
def cancel_upload(upload_id: str):
    """Remove staged chunks when a browser cancels or fails an upload."""
    return {"deleted": get_upload_repository().storage.cancel_upload(upload_id)}


# ---------- Bundled reference resources ----------
@router.get("/genome/resources")
def list_reference_resources():
    """List packaged demo/reference manifests available for local installation."""
    return {"resources": list_builtin_resources()}


@router.post("/genome/resources/{resource_id}/install")
def install_reference_resource(resource_id: str):
    """Install and index one packaged FASTA plus its bundled annotation."""
    service = get_genome_service()
    executor = get_executor()
    try:
        # Resolve early so an unknown id returns a validation error, not a job
        # that can only fail asynchronously.
        resource = next(item for item in list_builtin_resources() if item["id"] == resource_id)
    except StopIteration as exc:
        raise ValidationError(f"Unknown reference resource: {resource_id}") from exc
    job = executor.submit(
        "genome_resource_install",
        service.install_builtin_resource,
        metadata={"resource_id": resource_id, "resource_name": resource["name"]},
        priority="background",
        dedupe_key=f"genome-resource:{resource_id}",
        resource_id=resource_id,
    )
    return {"resource_id": resource_id, "job_id": job.job_id, "status": job.status}


# ---------- Genome CRUD ----------
@router.get("/genomes/{genome_id}")
def get_genome(genome_id: str):
    """Get genome info (metadata, stats)."""
    return get_genome_service().get_genome_info(genome_id)


@router.get("/genomes/{genome_id}/feature-types", response_model=FeatureTypeCatalog)
def get_feature_types(
    genome_id: str,
    seqid: str | None = Query(None),
    annotation_track: Literal["reference", "repeat", "te"] | None = Query(None, alias="track"),
):
    """List the annotation types a genome carries, with whole-selection counts.

    P2-h: counts come from the per-seqid partition manifest written during
    publication, so this never scans the annotation. A store without that
    histogram answers ``available: false`` instead of reading records.
    """
    return get_genome_service().get_feature_types(
        genome_id, seqid=seqid, annotation_track=annotation_track
    )


@router.get("/genomes")
def list_genomes(
    limit: int | None = Query(None, ge=1, le=500),
    offset: int = Query(0, ge=0),
    q: str | None = Query(None, max_length=200),
    source: str | None = Query(None, pattern="^(all|upload|reference)$"),
    view: str | None = Query(None, pattern="^summary$"),
):
    """List indexed genomes, optionally filtered and paginated.

    The full list stays available with no parameters (backward compatible).
    ``total`` always reports the number of rows matching ``q``/``source`` before
    slicing, and filtering/pagination happen at the service layer so a 50-row
    page never materialises the whole response.
    """
    service = get_genome_service()
    if view == "summary":
        # Template selectors only need identity/selector fields: skip the
        # per-row manifest refresh and ship a much smaller payload.
        rows, total = service.list_genomes_summary_page(
            limit=limit, offset=offset, query=q, source=source
        )
    else:
        rows, total = service.list_genomes_page(
            limit=limit, offset=offset, query=q, source=source
        )
    return {"genomes": rows, "total": total, "limit": limit, "offset": offset}


@router.patch("/genomes/{genome_id}")
def rename_genome(genome_id: str, request: GenomeRenameRequest):
    """Rename a genome display label without changing its content hash."""
    return get_genome_service().rename_genome(genome_id, request.name)



@router.get("/genomes/{genome_id}/features")
def get_features(
    genome_id: str,
    feature_type: str | None = Query(None, alias="type"),
    seqid: str | None = Query(None),
    search: str | None = Query(None),
    min_length: int | None = Query(None),
    max_length: int | None = Query(None),
    strand: str | None = Query(None),
    region_start: int | None = Query(None, alias="start", ge=1),
    region_end: int | None = Query(None, alias="end", ge=1),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    include_ancestors: bool = Query(False),
    annotation_track: Literal["reference", "repeat", "te"] | None = Query(None, alias="track"),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
):
    """Get paginated CDS/ORF/annotation features with optional GFF/GTF parent closure."""
    # If page/page_size provided use those, else fall back to offset/limit
    p = page
    ps = page_size
    use_page = True
    # offset/limit override page/page_size if offset > 0 or limit != 50
    if offset > 0 or limit != 50:
        use_page = False
    if use_page:
        return get_genome_service().get_features(
            genome_id, feature_type=feature_type, seqid=seqid, search=search,
            min_length=min_length, max_length=max_length, strand=strand,
            region_start=region_start, region_end=region_end,
            page=p, page_size=ps, include_ancestors=include_ancestors,
            annotation_track=annotation_track,
        )
    return get_genome_service().get_features(
        genome_id, feature_type=feature_type, seqid=seqid, search=search,
        min_length=min_length, max_length=max_length, strand=strand,
        region_start=region_start, region_end=region_end,
        offset=offset, limit=limit, include_ancestors=include_ancestors,
        annotation_track=annotation_track,
    )


# ---------- Promoter design ----------
def _run_promoter_design(service, **kwargs):
    """Validate the worker result against the declared response contract.

    The endpoint returns a job id, so the payload a client reads from
    ``GET /jobs/{id}`` is the real response.  Round-tripping it through
    ``PromoterDesignResult`` keeps the coordinate annotations declared in
    ``schemas/genome.py`` from silently disappearing from that payload.
    """
    return PromoterDesignResult.model_validate(service.design_promoter_primers(**kwargs)).model_dump()


@router.post("/promoters/design")
def design_promoter(request: PromoterDesignRequest):
    """Design promoter primers for a CDS region."""
    # Reject unsafe raw Primer3 keys synchronously (same guard/error_code as
    # /design) instead of queueing a job that can only fail in libprimer3.
    try:
        validate_raw_primer3_args(request.design_params, context="global_args")
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    service = get_genome_service()
    executor = get_executor()
    job = executor.submit(
        "promoter_design",
        _run_promoter_design,
        metadata={"genome_id": request.genome_id},
        priority="interactive",
        genome_id=request.genome_id,
        feature_id=request.feature_id,
        seqid=request.seqid,
        cds_start=request.cds_start,
        cds_end=request.cds_end,
        strand=request.strand,
        upstream=request.upstream,
        downstream=request.downstream,
        design_params=request.design_params,
        service=service,
    )
    return {"job_id": job.job_id, "status": job.status}


# ---------- Annotations ----------
async def _validate_annotation_upload(file: UploadFile, annotation_type: str) -> None:
    """Validate one multipart annotation without publishing genome state."""
    loop = asyncio.get_running_loop()
    validator = get_upload_repository().storage
    await loop.run_in_executor(
        get_io_executor(),
        validator.validate_stream,
        file.file,
        file.filename or "annotation.txt",
        file.content_type,
        annotation_type,
    )


async def _publish_annotation_upload(
    genome_id: str,
    file: UploadFile,
    annotation_type: str,
    role: str,
):
    """Stream one already-validated annotation through the IO pool."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        get_io_executor(),
        get_genome_service().add_annotation_stream,
        genome_id,
        file.file,
        file.filename or "annotation.txt",
        annotation_type,
        role,
    )


async def _store_annotation_upload(
    genome_id: str,
    file: UploadFile,
    annotation_type: str,
    role: str,
):
    """Validate and publish one biological annotation."""
    await _validate_annotation_upload(file, annotation_type)
    return await _publish_annotation_upload(genome_id, file, annotation_type, role)


@router.post("/genomes/{genome_id}/annotations")
async def upload_annotation(
    genome_id: str,
    file: UploadFile = File(...),
    annotation_type: str = Form("auto"),
    annotation_role: str = Form("reference"),
):
    """Upload a reference or repeat GFF, GTF, or BED annotation."""
    return await _store_annotation_upload(genome_id, file, annotation_type, annotation_role)


@router.post("/genomes/{genome_id}/repeat-annotations")
async def upload_repeat_annotation(
    genome_id: str,
    file: UploadFile = File(...),
    annotation_type: str = Form("auto"),
):
    """Upload or replace the current TE/repeat overlay without replacing gene models."""
    return await _store_annotation_upload(genome_id, file, annotation_type, "repeat")


@router.post("/genomes/{genome_id}/supporting-files")
async def upload_supporting_files(
    genome_id: str,
    annotation: UploadFile | None = File(None),
    repeat_annotation: UploadFile | None = File(None),
    fai: UploadFile | None = File(None),
    annotation_type: str = Form("auto"),
    repeat_annotation_type: str = Form("auto"),
):
    """Attach gene annotation, the current TE/repeat overlay, and/or samtools .fai."""
    service = get_genome_service()
    info = service.get_genome_info(genome_id)
    if not info.get("indexed"):
        raise ValidationError("Supporting files can be attached after FASTA indexing completes.")
    if annotation is None and repeat_annotation is None and fai is None:
        raise ValidationError("Provide an annotation file, a repeat annotation, an FAI file, or a combination.")

    loop = asyncio.get_running_loop()
    # Reject invalid siblings before the first asset is published. Parsing and
    # publication remain sequential so large multipart streams stay bounded.
    if annotation is not None:
        await _validate_annotation_upload(annotation, annotation_type)
    if repeat_annotation is not None:
        await _validate_annotation_upload(repeat_annotation, repeat_annotation_type)
    if fai is not None:
        await loop.run_in_executor(get_io_executor(), service.validate_fai_stream, fai.file)

    result: dict[str, object] = {"genome_id": genome_id}
    if annotation is not None:
        result["annotation"] = await _publish_annotation_upload(
            genome_id, annotation, annotation_type, "reference",
        )
    if repeat_annotation is not None:
        result["repeat_annotation"] = await _publish_annotation_upload(
            genome_id, repeat_annotation, repeat_annotation_type, "repeat",
        )
    if fai is not None:
        result["fai"] = await loop.run_in_executor(
            get_io_executor(), service.add_fai_stream, genome_id, fai.file, fai.filename or "reference.fai"
        )
    result["genome"] = service.get_genome_info(genome_id)
    return result


@router.get("/genomes/{genome_id}/region")
def extract_genome_region(
    genome_id: str,
    seqid: str = Query(..., min_length=1),
    position: int = Query(..., ge=1, description="1-based chromosome coordinate"),
    upstream: int = Query(500, ge=0, le=1_000_000),
    downstream: int = Query(500, ge=0, le=1_000_000),
):
    """Extract sequence around a 1-based chromosome coordinate."""
    return get_genome_service().extract_coordinate_region(
        genome_id, seqid, position, upstream, downstream,
    )


@router.post("/genomes/{genome_id}/cds/extract", status_code=202, response_model=GeneCdsJobResponse)
def extract_gene_cds(genome_id: str, request: GeneCdsRequest):
    """按精确 Gene ID 排队提取拼接 CDS；通过 jobs API 查询或取消。"""
    service = get_genome_service()
    info = service.get_genome_info(genome_id)
    if not info.get("indexed"):
        raise ValidationError("请先完成参考基因组索引。")
    canonical_id = info["genome_id"]
    digest = hashlib.sha256(json.dumps(
        [canonical_id, request.model_dump()], sort_keys=True, ensure_ascii=False,
    ).encode()).hexdigest()
    job = get_executor().submit(
        "gene_cds_extract", service.extract_gene_cds,
        metadata={"genome_id": canonical_id, "gene_id": request.gene_id, "resource_class": "io"},
        priority="interactive", dedupe_key=f"gene-cds:{digest}",
        genome_id=canonical_id, gene_id=request.gene_id, transcript_id=request.transcript_id,
    )
    return {"job_id": job.job_id, "status": job.status, "genome_id": canonical_id}


@router.delete("/genomes/{genome_id}")
def delete_genome(genome_id: str):
    """Delete a genome and all derived indexes/reference sidecars."""
    return get_genome_service().delete_genome(genome_id)
