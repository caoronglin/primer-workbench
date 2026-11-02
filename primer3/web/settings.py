"""Typed application settings loaded from environment variables."""
from __future__ import annotations

import os
from collections.abc import Mapping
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


def _is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


class _AliasAwareSource:
    """Wrap a settings source so a blank canonical alias falls through.

    pydantic-settings resolves ``AliasChoices`` by taking the *first name that
    is present*, and it drops the losing names before handing the values to
    validation -- so by the time a ``model_validator(mode="before")`` runs, the
    alias an operator configured is already gone and cannot be recovered.  The
    only place the choice can still be corrected is inside the source, which
    is what this does.  A blank winning name means one of two things, and both
    are resolved here:

    * another accepted name carries a real value -- that value wins;
    * no name carries one -- the field was never configured, so the key is
      dropped and the Settings default applies rather than a blank reaching a
      typed field.

    Scoped to aliased fields on purpose.  ``env_ignore_empty`` would be the
    blunt equivalent, but blank is a meaningful value elsewhere in this model
    (``PRIMER_CORS_ORIGINS=`` turns cross-origin access off), so a global switch
    would trade one silent override for a security regression.
    """

    def __init__(self, source):
        self._source = source

    def _raw_values(self) -> Mapping[str, str | None]:
        """The unfiltered, lower-cased mapping this source layer would read.

        Read straight from the dotenv file and the process environment rather
        than from the source, because by the time a source has produced its
        output it has already picked an alias and rewritten the keys: the
        losing alias is gone, which is exactly the value this needs.  The
        process environment is layered last so it keeps winning over the file,
        matching pydantic's own source order.  Keys are lower-cased because the
        model is case-insensitive by default.
        """
        from dotenv import dotenv_values

        merged: dict[str, str | None] = {}
        env_file = getattr(self._source, "env_file", None)
        if env_file is not None and not isinstance(env_file, (str, os.PathLike)):
            env_file = None
        for path in [env_file] if isinstance(env_file, (str, os.PathLike)) else []:
            try:
                merged.update({k.lower(): v for k, v in dotenv_values(path).items()})
            except (OSError, UnicodeDecodeError):
                continue
        merged.update({k.lower(): v for k, v in os.environ.items()})
        return merged

    def __call__(self):
        # pydantic-settings >= 2.15 calls a source with no arguments; the source
        # holds the settings class it was built for.
        values = self._source()
        groups = _aliased_name_groups()
        if not groups or not values:
            return values
        raw = self._raw_values()
        promoted: dict = {}
        dropped: list[str] = []
        for first, aliases in groups.items():
            if first not in values or not _is_blank(values[first]):
                continue
            replacement = next(
                (raw[alias.lower()] for alias in aliases if not _is_blank(raw.get(alias.lower()))),
                None,
            )
            if replacement is not None:
                promoted[first] = replacement
            else:
                # Every accepted name is blank, so the field was never really
                # configured: drop the key and let the Settings default apply
                # instead of handing a blank to a typed field.
                dropped.append(first)
        if not promoted and not dropped:
            return values
        merged = {**values, **promoted}
        for key in dropped:
            merged.pop(key, None)
        return merged


_ALIAS_GROUPS_CACHE: tuple[int, dict[str, list[str]]] | None = None


def _aliased_name_groups() -> dict[str, list[str]]:
    """Map each aliased field's winning name to its ordered fallback names.

    Cached on the field count: the model is immutable after class creation, so
    a count change is the only signal that the map is stale.
    """
    global _ALIAS_GROUPS_CACHE
    signature = len(Settings.model_fields)
    cached = _ALIAS_GROUPS_CACHE
    if cached is not None and cached[0] == signature:
        return cached[1]
    groups: dict[str, list[str]] = {}
    for field in Settings.model_fields.values():
        alias = field.validation_alias
        if not isinstance(alias, AliasChoices):
            continue
        names = [str(choice) for choice in alias.choices if isinstance(choice, str)]
        if len(names) > 1:
            groups[names[0]] = names[1:]
    _ALIAS_GROUPS_CACHE = (signature, groups)
    return groups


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
    # ``populate_by_name`` keeps by-field-name construction
    # (``Settings(blastn_bin=...)``) working for fields that declare a
    # ``validation_alias``. Without it pydantic ignores such kwargs and the
    # value is silently dropped. It is model-wide because pydantic has no
    # per-field switch for this, and every aliased field here
    # (primer3_core_path, blastn_bin, thermo_cache_size) shares the regression.
    # It only widens the accepted *input keys*; environment resolution still
    # reads the ``PRIMER_``-prefixed names and documented aliases, so no
    # documented variable changes.
    model_config = SettingsConfigDict(
        env_prefix="PRIMER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
        # `env_ignore_empty` is deliberately left False.  It is a global switch,
        # and this model uses a blank value to mean something real
        # (`PRIMER_CORS_ORIGINS=` disables cross-origin access,
        # `PRIMER_LOCAL_DATA_ROOT=` means "unset").  The one place a blank is
        # purely an artefact is a field that declares AliasChoices, where the
        # blank canonical name wins the lookup and hides the alias the operator
        # actually configured; that case is handled per-field by
        # _AliasAwareSource below.
    )

    @classmethod
    def settings_customise_sources(
        cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings
    ):
        # Only the two text sources need the blank-alias rule; init kwargs are an
        # explicit caller choice and keep winning over everything else.
        return (
            init_settings,
            _AliasAwareSource(env_settings),
            _AliasAwareSource(dotenv_settings),
            file_secret_settings,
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
    # Keep an 8 GiB raw-file ceiling; large genomes are still uploaded in chunks.
    max_upload_size: int = 8 * 1024 * 1024 * 1024  # 8 GiB
    chunk_size: int = 4 * 1024 * 1024  # 4 MiB; bounded per request and fewer round trips
    # Sequence and batch parsers materialize input; keep their per-request
    # memory budget deliberately below the raw upload cap. Genome annotations
    # are staged and indexed as streams, so they use max_upload_size instead.
    max_parse_size: int = 256 * 1024 * 1024  # 256 MiB in-memory parser limit
    # Decompression-bomb guards for compressed uploads (gzip/BGZF). A tiny
    # compressed payload can expand without bound, so cap the total number of
    # bytes one upload may decompress to (max_expanded_size) and the
    # expanded/compressed byte ratio (max_compression_ratio). Both are
    # independent of max_parse_size, which bounds one materialized parser input.
    max_expanded_size: int = 8 * 1024 * 1024 * 1024  # 8 GiB decompressed ceiling
    max_compression_ratio: int = 200  # expanded bytes / compressed bytes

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
    # Validated FASTA indexes are cached in-process for this many seconds so a
    # coordinate read reuses the parsed/validated index instead of re-loading it
    # (the one-time payload SHA fingerprint is cached separately by
    # payload_sha256). 0 disables the index-level cache.
    index_cache_ttl_seconds: float = 30.0
    # Resident feature-partition cache budget for whole-partition reads. A large
    # chromosome partition can exceed 200 MiB (B73 chr1 reference ~286 MiB
    # estimated, repeat ~518 MiB). Coordinate-window queries read the persisted
    # byte-offset window_index instead and do not need the partition resident;
    # 512 keeps the common reference track, 1024 also keeps the repeat track.
    # 0 disables residency.
    feature_cache_max_mb: int = 512
    # Gene CDS extraction budget. One streaming pass keeps a compact CDS column
    # for every CDS record of the genome, so its peak memory scales with the
    # annotation, not with the requested gene. When the store's published type
    # counts put the CDS row count above this budget, extraction re-scans
    # instead: pass one keeps only the gene/transcript rows, pass two collects
    # just the CDS rows that belong to this gene, and the assembly below is the
    # same code either way. 0 always takes the two-pass (minimum-memory) path;
    # a store without published counts stays on the single pass.
    gene_cds_max_in_memory_cds_rows: int = 500000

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
        if self.synthesis_timeout_seconds < 0:
            raise ValueError("synthesis_timeout_seconds must not be negative (0 disables the deadline)")
        if self.bowtie_window_cache_limit < 0:
            raise ValueError("bowtie_window_cache_limit must not be negative")
        if self.index_cache_ttl_seconds < 0:
            raise ValueError("index_cache_ttl_seconds must not be negative (0 disables the index cache)")
        if self.feature_cache_max_mb < 0:
            raise ValueError("feature_cache_max_mb must not be negative (0 disables resident feature partitions)")
        if self.gene_cds_max_in_memory_cds_rows < 0:
            raise ValueError(
                "gene_cds_max_in_memory_cds_rows must not be negative (0 always uses the two-pass path)"
            )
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
        if self.max_expanded_size <= 0:
            raise ValueError("max_expanded_size must be positive")
        if self.max_compression_ratio <= 0:
            raise ValueError("max_compression_ratio must be positive")
        # Consistency, not a safety bound: max_parse_size is the in-memory
        # budget for one parser input, and a compressed upload can only reach
        # that parser after expansion, so an expansion ceiling below the parse
        # budget would be a misconfiguration. The upload cap stays outside the
        # chain because a compressed file legitimately expands past its size.
        if self.max_expanded_size < self.max_parse_size:
            raise ValueError("max_expanded_size must not be smaller than max_parse_size")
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
    # A codon optimisation that runs for minutes is usually a constraint set the
    # solver cannot satisfy rather than a slow one. The deadline is checked at
    # stage boundaries and reports a timeout instead of returning a partial
    # sequence, because a half-solved sequence that looks finished would never
    # get the independent re-check that would catch it. Zero disables the
    # deadline; a negative value is rejected so "no limit" has one spelling.
    synthesis_timeout_seconds: float = 300.0
    # Optional mature FASTA indexers. ``auto`` prefers samtools/htslib, then
    # SeqKit, and finally the bounded Python fallback.
    fasta_indexer: str = "auto"
    samtools_bin: str | None = None
    seqkit_bin: str | None = None
    # Optional BLAST+ executable overrides. ``PRIMER_BLASTN_BIN`` is the
    # Settings-derived name and wins; ``PRIMER_BLAST_BIN`` is retained as a
    # documented legacy alias resolved through Settings (never a raw os.getenv
    # shadow read, which used to outrank the canonical name and never saw .env).
    # ``Settings(blastn_bin=...)`` also works (model_config.populate_by_name).
    blastn_bin: str | None = Field(
        default=None,
        validation_alias=AliasChoices("PRIMER_BLASTN_BIN", "PRIMER_BLAST_BIN"),
    )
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
