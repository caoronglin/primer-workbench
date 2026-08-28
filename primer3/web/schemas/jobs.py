"""Job/task schemas for long-running operations."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class JobType(str, Enum):
    GENOME_UPLOAD = "genome_upload"
    GENOME_RESOURCE_INSTALL = "genome_resource_install"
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
    metadata: dict[str, Any] = Field(default_factory=dict)
    resource_class: str = "cpu"
    queue_position: int | None = None


class JobCreatedResponse(BaseModel):
    job_id: str
    status: JobStatus


class CancelJobResponse(BaseModel):
    job_id: str
    cancelled: bool
