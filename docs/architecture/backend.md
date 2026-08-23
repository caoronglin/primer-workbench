# Backend Architecture

## FastAPI Application Factory

`primer3/web/app.py:create_app()` creates and configures the FastAPI instance:
- Registers middleware (CORS, Request ID, logging)
- Registers error handlers (AppError, validation, generic)
- Includes `/api/v1` router
- Registers legacy `/api/*` compatibility routes
- Mounts static assets and SPA fallback
- Manages lifespan (startup/shutdown)

## Configuration

Settings via `primer3/web/settings.py` using Pydantic Settings:
- All env vars prefixed with `PRIMER_` (e.g., `PRIMER_WEB_PORT`, `PRIMER_DATA_DIR`)
- `.env` file auto-loaded
- Type-safe access via `get_settings()`
- Data directories auto-created

## Error Handling

`primer3/web/errors.py` defines typed errors and problem+json responses:
- `AppError` base class with status_code, error_code, message, details
- Specialized: ValidationError, NotFoundError, FileTooLargeError, Primer3Error, etc.
- All errors include `request_id` for tracing
- Unhandled exceptions return 500 with generic message (no data leakage)

## Service Layer

Services are classes with singleton accessors (`get_X_service()`):

| Service | Methods |
|---------|---------|
| DesignService | `design(request)` - primer design with auto-optimization |
| ThermoService | `analyze_single(seq, **params)`, `analyze_pair(l, r, **params)` with LRU cache |
| SequenceService | `analyze()`, `clean()`, `reverse_complement()`, `parse_uploaded_file()` |
| GenomeService | `init_upload()`, `write_chunk()`, `complete_upload()`, `index_genome()`, `scan_cds()`, `get_features()`, `design_promoter_primers()` |
| SpecificityService | `check_local()`, `check_genome()` (async job) |
| BatchService | `process_batch()` (async job) |
| PresetService | CRUD for parameter presets |
| ExportService | CSV/TSV/XLSX/JSON/Boulder-IO export |
| JobService | Job management + SSE event stream |

## Primer3 Adapter

`primer3/web/primer3_adapter/` abstracts over two backends:

1. **BindingsRunner** (default): Uses in-process Cython bindings (`primer3.bindings`, `primer3.thermoanalysis`). Fast, no process overhead. Each thread gets its own ThermoAnalysis instance to avoid shared mutable state.

2. **SubprocessRunner**: Shells out to `primer3_core` binary via Boulder-IO. Slower but fully isolated. Used as fallback when bindings unavailable.

`RunnerPool` maintains a pool of runners and hands them out round-robin, thread-safely.

## Job System

`primer3/web/workers/executor.py` implements:
- `JobExecutor`: ThreadPoolExecutor-based job runner
- `Job`: Metadata + progress + result/error
- `CancellationToken`: Thread-safe cancellation flag
- `ProgressReporter`: Stage/percent/items updates with SSE subscriber support
- Job persistence to JSON files in `primer-data/jobs/`

### SSE Progress Streaming

`GET /api/v1/jobs/{job_id}/events` returns an event-stream:
- Sends current state immediately on connect
- Pushes progress events as job runs
- Sends final event on completion/failure/cancellation
- 1-second keepalive for proxy timeouts
- Cleans up subscriber on disconnect

## Storage Layer

`primer3/web/storage/` manages file I/O:
- Uploads stored in `primer-data/uploads/{hash[:2]}/{hash}/` (content-addressed)
- Chunks assembled in `primer-data/tmp/{upload_id}/`
- FASTA indexes stored alongside genome data
- TTL-based cleanup of incomplete uploads
- 500MB default max upload size (configurable)
