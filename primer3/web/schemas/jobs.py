"""Job/task schemas for long-running operations."""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class JobStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class JobType(StrEnum):
    GENOME_UPLOAD = "genome_upload"
    GENOME_RESOURCE_INSTALL = "genome_resource_install"
    GENOME_SCAN_CDS = "genome_scan_cds"
    OUTWARD_DESIGN = "outward_design"
    GENE_CDS_EXTRACT = "gene_cds_extract"
    PRIMER_DESIGN = "primer_design"
    ANNOTATION_UPLOAD = "annotation_upload"
    SPECIFICITY_CHECK = "specificity_check"
    BATCH_DESIGN = "batch_design"
    PROMOTER_DESIGN = "promoter_design"
    EXPORT = "export"


class JobProgress(BaseModel):
    """Job progress information."""
    percent: float = Field(default=0, ge=0, le=100)
    message: str = ""
    stage: str = ""
    items_processed: int = 0
    items_total: int = 0


class JobInfo(BaseModel):
    """Job metadata."""
    job_id: str
    job_type: JobType
    status: JobStatus = JobStatus.PENDING
    progress: JobProgress = Field(default_factory=JobProgress)
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    result: Any = None
    error: str | None = None
    # Machine-readable companion to `error`. Without it a client can only show
    # the message, which cannot distinguish "your constraints are impossible"
    # from "the solver ran out of time" from an unexpected crash.
    error_code: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    resource_class: str = "cpu"
    queue_position: int | None = None


class JobHistorySummary(BaseModel):
    """Bounded projection returned by the default history-list endpoint."""
    job_id: str
    job_type: str
    label: str
    status: JobStatus
    progress: JobProgress = Field(default_factory=JobProgress)
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    has_result: bool = False
    has_error: bool = False
    has_metadata: bool = False
    result_storage: dict[str, Any] | None = None
    resource_class: str = "cpu"
    queue_position: int | None = None


class JobCreatedResponse(BaseModel):
    job_id: str
    status: JobStatus


class CancelJobResponse(BaseModel):
    job_id: str
    cancelled: bool
