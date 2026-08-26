"""Typed application settings loaded from environment variables."""
from __future__ import annotations

from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings."""
    model_config = SettingsConfigDict(
        env_prefix="PRIMER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server
    web_host: str = "0.0.0.0"
    web_port: int = 8000

    # Data directory
    data_dir: Path = Path("./primer-data")

    # Local reference/template directory
    # Set PRIMER_LOCAL_DATA_ROOT to permit a separate host-local data folder.
    local_data_root: Path | None = None

    # Upload limits
    # Keep a 4 GiB raw-file ceiling; large genomes are still uploaded in chunks.
    max_upload_size: int = 4 * 1024 * 1024 * 1024  # 4 GiB
    chunk_size: int = 1024 * 1024  # 1 MB chunks for large files
    # Sequence/batch/annotation parsers materialize parsed input; keep their
    # per-request memory budget deliberately below the raw upload cap.
    # Annotation/GFF uploads are parsed in bounded chunks but materialized for indexing.
    # Parsers stay bounded; raw genome uploads use chunked storage up to the configured 4 GiB cap.
    max_parse_size: int = 64 * 1024 * 1024  # 64 MiB in-memory parser limit

    # Worker pool
    max_workers: int = 4

    @model_validator(mode="after")
    def validate_upload_limits(self):
        if self.max_upload_size <= 0:
            raise ValueError("max_upload_size must be positive")
        if self.max_parse_size <= 0:
            raise ValueError("max_parse_size must be positive")
        if self.max_parse_size > self.max_upload_size:
            raise ValueError("max_parse_size must not exceed max_upload_size")
        if self.chunk_size <= 0:
            raise ValueError("chunk_size must be positive")
        return self


    # Primer3
    primer3_core_path: str | None = None
    use_bindings: bool = True

    # Browser
    open_browser: bool = True

    # Cache
    thermo_cache_size: int = 10000

    # Cleanup
    upload_ttl_hours: int = 72
    job_ttl_hours: int = 168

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
        """Create data directories if they don't exist."""
        for d in [self.data_dir, self.local_data_dir, self.uploads_dir, self.jobs_dir, self.tmp_dir]:
            d.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    """Get settings instance, creating directories as needed."""
    s = Settings()
    s.ensure_dirs()
    return s
