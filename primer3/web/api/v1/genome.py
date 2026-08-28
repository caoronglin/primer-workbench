"""Genome upload, indexing, CDS scanning, and promoter design endpoints."""

import asyncio
from typing import Optional

from fastapi import APIRouter, Body, File, Form, Header, Query, UploadFile

from ...errors import NotFoundError, ValidationError
from ...reference_resources import list_builtin_resources
from ...repositories.upload_repository import get_upload_repository
from ...schemas.genome import (
    GenomeRenameRequest,
    PromoterDesignRequest,
)
from ...services.genome_service import get_genome_service
from ...upload_limits import read_upload_limited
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
@router.post("/uploads")
async def init_or_direct_upload(
    file: Optional[UploadFile] = File(None),
    filename: Optional[str] = Form(None),
    file_size: Optional[int] = Form(None),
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
def upload_chunk(
    upload_id: str,
    chunk_index: int = Query(0),
    body: bytes = Body(...),
    x_chunk_sha256: Optional[str] = Header(None),
):
    """Upload a single chunk (raw binary body)."""
    return get_genome_service().write_upload_chunk(upload_id, chunk_index, body, x_chunk_sha256)


@router.post("/uploads/{upload_id}/complete")
def complete_upload(upload_id: str):
    """Complete a chunked upload and start indexing."""
    service = get_genome_service()
    result = service.complete_upload(upload_id)
    executor = get_executor()
    job = executor.submit(
        "genome_upload",
        service.index_uploaded_genome,
        metadata={"file_hash": result["file_hash"], "filename": result["filename"]},
        file_hash=result["file_hash"],
        filename=result["filename"],
        stored_path=result["stored_path"],
    )
    return {"upload": result, "index_job": {"job_id": job.job_id, "status": job.status},
            "genome_id": result["file_hash"]}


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
        resource_id=resource_id,
    )
    return {"resource_id": resource_id, "job_id": job.job_id, "status": job.status}


# ---------- Genome CRUD ----------
@router.get("/genomes/{genome_id}")
def get_genome(genome_id: str):
    """Get genome info (metadata, stats)."""
    return get_genome_service().get_genome_info(genome_id)


@router.get("/genomes")
def list_genomes():
    """List all indexed genomes."""
    return {"genomes": get_genome_service().list_genomes()}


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
    offset: int = 0,
    limit: int = 50,
):
    """Get paginated CDS/ORF/annotation features."""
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
            page=p, page_size=ps,
        )
    return get_genome_service().get_features(
        genome_id, feature_type=feature_type, seqid=seqid, search=search,
        min_length=min_length, max_length=max_length, strand=strand,
        region_start=region_start, region_end=region_end,
        offset=offset, limit=limit,
    )


# ---------- Promoter design ----------
@router.post("/promoters/design")
def design_promoter(request: PromoterDesignRequest):
    """Design promoter primers for a CDS region."""
    service = get_genome_service()
    executor = get_executor()
    job = executor.submit(
        "promoter_design",
        service.design_promoter_primers,
        metadata={"genome_id": request.genome_id},
        genome_id=request.genome_id,
        feature_id=request.feature_id,
        seqid=request.seqid,
        cds_start=request.cds_start,
        cds_end=request.cds_end,
        strand=request.strand,
        upstream=request.upstream,
        downstream=request.downstream,
        design_params=request.design_params,
    )
    return {"job_id": job.job_id, "status": job.status}


# ---------- Annotations ----------
@router.post("/genomes/{genome_id}/annotations")
async def upload_annotation(
    genome_id: str,
    file: UploadFile = File(...),
    annotation_type: str = Form("auto"),
):
    """Validate and upload a GFF, GTF, or BED annotation file for a genome."""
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
    # The annotation service accepts bytes; this helper enforces the configured
    # max_parse_size while collecting chunks, rather than the larger upload cap.
    data = await read_upload_limited(file)
    service = get_genome_service()
    return await loop.run_in_executor(
        get_io_executor(), service.add_annotation, genome_id, data, file.filename or "annotation.txt", annotation_type
    )


@router.post("/genomes/{genome_id}/supporting-files")
async def upload_supporting_files(
    genome_id: str,
    annotation: Optional[UploadFile] = File(None),
    fai: Optional[UploadFile] = File(None),
    annotation_type: str = Form("auto"),
):
    """Attach annotation and/or a samtools .fai in one multipart request."""
    service = get_genome_service()
    info = service.get_genome_info(genome_id)
    if not info.get("indexed"):
        raise ValidationError("Supporting files can be attached after FASTA indexing completes.")
    if annotation is None and fai is None:
        raise ValidationError("Provide an annotation file, an FAI file, or both.")

    loop = asyncio.get_running_loop()
    result: dict[str, object] = {"genome_id": genome_id}
    if annotation is not None:
        validator = get_upload_repository().storage
        await loop.run_in_executor(
            get_io_executor(), validator.validate_stream, annotation.file, annotation.filename or "annotation.txt", annotation.content_type, annotation_type
        )
        data = await read_upload_limited(annotation)
        result["annotation"] = await loop.run_in_executor(
            get_io_executor(), service.add_annotation, genome_id, data, annotation.filename or "annotation.txt", annotation_type
        )
    if fai is not None:
        data = await read_upload_limited(fai)
        result["fai"] = await loop.run_in_executor(
            get_io_executor(), service.add_fai, genome_id, data, fai.filename or "reference.fai"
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


@router.delete("/genomes/{genome_id}")
def delete_genome(genome_id: str):
    """Delete a genome and all derived indexes/reference sidecars."""
    return get_genome_service().delete_genome(genome_id)
