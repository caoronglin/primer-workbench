"""Typed application settings loaded from environment variables."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Loopback dev origins only. The workbench is local-first and single-user;
# see SECURITY.md before widening this list.
_DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

_LOG_LEVELS = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}


def _ensure_private_dir(directory: Path) -> None:
    """Create ``directory`` with 0700 permissions when it does not exist yet."""
    existed = directory.is_dir()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if existed:
        return
    try:
        os.chmod(directory, 0o700)
    except OSError:
        # Filesystems without POSIX modes (or a read-only data volume) keep
        # their platform defaults; the operator-facing docs cover that case.
        pass


class Settings(BaseSettings):
    """Application settings."""
    model_config = SettingsConfigDict(
        env_prefix="PRIMER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server.
    #
    # Default to loopback: the workbench is local-first and single-user with no
    # built-in authentication (see SECURITY.md and README), so binding to every
    # interface by default exposes sequence data and the unauthenticated API to
    # the whole network. Set PRIMER_WEB_HOST explicitly (e.g. 0.0.0.0) only
    # behind an authenticated TLS reverse proxy with rate limiting.
    web_host: str = "127.0.0.1"
    web_port: int = 8000
    # Application log level; accepts standard logging level names.
    log_level: str = "INFO"

    @field_validator("log_level")
    @classmethod
    def _normalise_log_level(cls, value: str) -> str:
        level = str(value).strip().upper()
        if level not in _LOG_LEVELS:
            raise ValueError(
                f"log_level must be one of {', '.join(sorted(_LOG_LEVELS))} (got {value!r})"
            )
        return level

    # Data directory
    data_dir: Path = Path("./primer-data")

    # Local reference/template directory
    # Set PRIMER_LOCAL_DATA_ROOT to permit a separate host-local data folder.
    # Only this optional path treats blank strings as unset. Other settings
    # retain their own empty-value semantics (e.g. empty CORS disables origins).
    local_data_root: Path | None = None

    @field_validator("local_data_root", mode="before")
    @classmethod
    def _empty_local_data_root(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    # Browser origins allowed to send the job-owner cookie. The wildcard is
    # rejected: credentialed CORS must use an explicit allowlist rather than
    # reflecting arbitrary origins. This is not an authentication mechanism.
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: list(_DEFAULT_CORS_ORIGINS))

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value):
        # Settings sources normally JSON-decode list fields before validators.
        # NoDecode preserves the documented comma-separated environment syntax.
        return value.split(",") if isinstance(value, str) else value

    @field_validator("cors_origins")
    @classmethod
    def _validate_cors_origins(cls, value: list[str]) -> list[str]:
        normalized = [origin.strip() for origin in value if origin.strip()]
        if any(origin == "*" for origin in normalized):
            raise ValueError(
                "PRIMER_CORS_ORIGINS must list explicit origins; '*' with credentials "
                "would allow credentialed CORS responses to arbitrary origins"
            )
        return normalized

    # Upload limits
    # Keep a 4 GiB raw-file ceiling; large genomes are still uploaded in chunks.
    max_upload_size: int = 4 * 1024 * 1024 * 1024  # 4 GiB
    chunk_size: int = 4 * 1024 * 1024  # 4 MiB; bounded per request and fewer round trips
    # Sequence and batch parsers materialize input; keep their per-request
    # memory budget deliberately below the raw upload cap. Genome annotations
    # are staged and indexed as streams, so they use max_upload_size instead.
    max_parse_size: int = 64 * 1024 * 1024  # 64 MiB in-memory parser limit

    # Worker pool
    # ``max_workers`` controls concurrently running jobs; the queue is bounded
    # separately so an upload burst cannot create unbounded futures in memory.
    max_workers: int = 4
    job_queue_size: int = 32
    # Keep disk/indexing and external-aligner work from monopolizing all CPU
    # workers; values are clamped to max_workers by JobExecutor.
    job_io_workers: int = 2
    job_external_workers: int = 2
    # Persist progress at most this often per job; SSE subscribers still receive
    # every update, while disk writes stay bounded for large scans.
    job_progress_persist_interval: float = 0.25

    # Retention sweeps (abandoned upload staging + per-window Bowtie caches).
    # 0 disables the periodic sweep; startup still performs one sweep.
    cleanup_interval_seconds: float = 3600.0
    # Newest cached 10 KB window indexes kept per genome; 0 disables pruning.
    bowtie_window_cache_limit: int = 64

    @model_validator(mode="after")
    def validate_upload_limits(self):
        if self.max_workers < 1:
            raise ValueError("max_workers must be at least 1")
        if self.job_queue_size < 0:
            raise ValueError("job_queue_size must not be negative")
        if self.job_io_workers < 1:
            raise ValueError("job_io_workers must be at least 1")
        if self.job_external_workers < 1:
            raise ValueError("job_external_workers must be at least 1")
        if self.job_progress_persist_interval < 0:
            raise ValueError("job_progress_persist_interval must not be negative")
        if self.cleanup_interval_seconds < 0:
            raise ValueError("cleanup_interval_seconds must not be negative")
        if self.bowtie_window_cache_limit < 0:
            raise ValueError("bowtie_window_cache_limit must not be negative")
        if self.job_ttl_hours < 0:
            raise ValueError("job_ttl_hours must not be negative")
        if self.job_history_max_records < 0:
            raise ValueError("job_history_max_records must not be negative")
        if self.job_history_inline_result_bytes < 0:
            raise ValueError("job_history_inline_result_bytes must not be negative")
        if self.bowtie_build_timeout_seconds <= 0:
            raise ValueError("bowtie_build_timeout_seconds must be positive")
        if not 1 <= self.bowtie_build_threads <= 16:
            raise ValueError("bowtie_build_threads must be between 1 and 16")
        if self.max_upload_size <= 0:
            raise ValueError("max_upload_size must be positive")
        if self.max_parse_size <= 0:
            raise ValueError("max_parse_size must be positive")
        if self.max_parse_size > self.max_upload_size:
            raise ValueError("max_parse_size must not exceed max_upload_size")
        if self.chunk_size <= 0:
            raise ValueError("chunk_size must be positive")
        if self.fasta_indexer.lower() not in {"auto", "python", "samtools", "htslib", "seqkit", "seqtools", "seqtols"}:
            raise ValueError("fasta_indexer must be auto, python, samtools, htslib, seqkit, seqtools, or seqtols")
        return self


    # Primer3 and optional external aligners
    # PRIMER3_CORE_PATH is the documented override name; the derived
    # PRIMER_PRIMER3_CORE_PATH spelling is accepted for backward compatibility.
    primer3_core_path: str | None = Field(
        default=None,
        validation_alias=AliasChoices("PRIMER3_CORE_PATH", "PRIMER_PRIMER3_CORE_PATH"),
    )
    bowtie_bin: str | None = None
    bowtie_build: str | None = None
    # First-time whole-genome index construction can exceed a one-hour tool run.
    # Keep the timeout finite so a hung external process cannot hold a worker forever.
    bowtie_build_timeout_seconds: int = 4 * 60 * 60
    # Bowtie 1 can parallelize first-time index construction. The service also
    # caps this request to the host's reported CPU count.
    bowtie_build_threads: int = 4
    # Optional mature FASTA indexers. ``auto`` prefers samtools/htslib, then
    # SeqKit, and finally the bounded Python fallback.
    fasta_indexer: str = "auto"
    samtools_bin: str | None = None
    seqkit_bin: str | None = None
    # Optional BLAST+ executable overrides (also configurable via legacy env vars).
    blastn_bin: str | None = None
    makeblastdb_bin: str | None = None
    use_bindings: bool = True

    # Browser
    open_browser: bool = True

    # Cache
    # PRIMER_THERMO_CACHE_SIZE is the documented name; PRIMER_THERMO_CACHE is
    # accepted for backward compatibility only.
    thermo_cache_size: int = Field(
        default=10000,
        validation_alias=AliasChoices("PRIMER_THERMO_CACHE_SIZE", "PRIMER_THERMO_CACHE"),
    )

    # Cleanup and compact history retention. Terminal job envelopes older than
    # this are pruned; large immutable result payloads use compressed sidecars.
    upload_ttl_hours: int = 72
    job_ttl_hours: int = 168
    job_history_max_records: int = 500
    job_history_inline_result_bytes: int = 64 * 1024

    @property
    def local_data_dir(self) -> Path:
        return self.local_data_root or (self.data_dir / "local-data")

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir / "jobs"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def presets_file(self) -> Path:
        return self.data_dir / "presets.json"

    @property
    def storage_file(self) -> Path:
        return self.data_dir / "workbench-data.json"

    def ensure_dirs(self) -> None:
        """Create data directories if they don't exist.

        Directories we create are private (0700): genome files and job results
        are sensitive local research data, and a shared host must not expose
        them through default umask permissions. Pre-existing directories keep
        whatever mode the operator chose (plan.md 2026-09-16 P2-5).
        """
        for d in [self.data_dir, self.local_data_dir, self.uploads_dir, self.jobs_dir, self.tmp_dir]:
            _ensure_private_dir(d)


def get_settings() -> Settings:
    """Get settings instance, creating directories as needed."""
    s = Settings()
    s.ensure_dirs()
    return s
