# API Documentation

Primer3 Web Workbench exposes two API namespaces:

- **`/api/v1/*`** — Versioned v1 API (recommended for new clients)
- **`/api/*`** — Transitional legacy shims; new clients must use v1, and historical response shapes are not guaranteed

## Error Format

All errors follow problem+json style:

```json
{
  "status": "error",
  "error": {
    "code": "validation_error",
    "message": "Human-readable error message",
    "details": {...},
    "request_id": "uuid"
  }
}
```

## Request and upload limits

- `PRIMER_MAX_UPLOAD_SIZE` defaults to 8 GiB for persisted uploads.
- `PRIMER_MAX_PARSE_SIZE` defaults to 256 MiB for sequence, batch, and annotation; genome files larger than the parser limit use chunked upload
  parser inputs. Inputs are consumed in bounded chunks and requests exceeding
  this limit receive HTTP 413; the parse limit must not exceed the upload limit.
- Compressed uploads are additionally bounded by `PRIMER_MAX_EXPANDED_SIZE` (default 8 GiB of decompressed output) and `PRIMER_MAX_COMPRESSION_RATIO` (default 200 expanded/compressed bytes); the expanded limit must not be smaller than the parse limit.
- Chunked and direct multipart uploads enforce the configured upload limit.
- Job admission is bounded by `PRIMER_MAX_WORKERS + PRIMER_JOB_QUEUE_SIZE`; a saturated queue returns HTTP 429 with error code `job_queue_full`.
- `PRIMER_JOB_IO_WORKERS` and `PRIMER_JOB_EXTERNAL_WORKERS` limit indexing/upload and Bowtie/BLAST lanes independently.


> 2026-10-09 复核提示：本页为精选端点摘要，并非完整 OpenAPI 导出。
> 已核对字段/错误/异步状态请参见 [runtime-contract.md](runtime-contract.md)，
> 所有真实运行时 OpenAPI 路由以服务当下提供的 `/openapi.json` 与对应 Schema 为准。
> 单设计全基因组筛查现以 `screen_specificity` 为唯一开关（默认 `false` 即不排队）；字段语义以 [runtime-contract.md](runtime-contract.md) 为准，不得按理想文档误述。

## v1 Endpoints

### Health & Engine

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/health` | Liveness check (always 200) |
| GET | `/api/v1/ready` | Readiness check (data dirs, engine) |
| GET | `/api/v1/engine` | Primer3 engine info and version |

### Primer3 Parameters

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/primer3/params` | Parameter registry (categories + metadata) |
| POST | `/api/v1/primer3/run` | Low-level runner: `reverse_complement`, `calc_tm`, `calc_hairpin_tm`, `engine_info`, or `available_operations` |

### Design

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/design` | Design primers (sequence + parameters) |

#### Staged specificity controls

The optional screening-prefilter and specificity-candidate request fields control the staged workflow when a reference genome is selected:

- specificity_prefilter_min_primer3_score (0–100, default 60): reject weaker Primer3 candidates before genome-wide screening.
- specificity_prefilter_min_validation_score (0–100, default 60): reject candidates below the composite quality score.
- specificity_candidate_multiplier (1–20, default 10): retain up to this many candidates per requested pair.
- specificity_candidate_cap (1–200, default 200): absolute cap passed to Bowtie/BLAST.
- bowtie_enabled (default false): opt in to a supplementary whole-genome Bowtie report; BLAST remains the only authority for real specificity scoring.

High thermodynamic-risk candidates are always excluded from specificity screening, and pairs reusing an identical primer sequence are ordered after sequence-diverse candidates. The response exposes the effective policy and counts under screening_prefilter.

### Thermodynamics

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/thermo` | Tm/hairpin/dimer analysis (single or pair) |

### Sequence Operations

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/sequence/analyze` | Sequence metrics (GC%, length, Ns, windows) |
| POST | `/api/v1/sequence/reverse-complement` | Reverse complement |
| POST | `/api/v1/sequence/extract` | Extract subsequence by coordinates |
| POST | `/api/v1/sequence/upload` | Upload and parse FASTA/FASTQ/plain |
| POST | `/api/v1/sequence/filter` | Preview strict ACGTN filtering |

### Genome & Uploads

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/genomes` | Direct multipart FASTA upload and indexing job |
| POST | `/api/v1/uploads` | Init chunked upload or direct multipart upload |
| POST | `/api/v1/uploads/{id}/chunks` | Upload one bounded raw-binary chunk (optional `X-Chunk-SHA256`) |
| POST | `/api/v1/uploads/{id}/complete` | Complete contiguous chunk set and start indexing |
| GET | `/api/v1/genomes` | List indexed genomes |
| GET | `/api/v1/genomes/{id}` | Get genome info |
| POST | `/api/v1/genomes/{id}/scan-cds` | Start CDS/ORF scan job |
| GET | `/api/v1/genomes/{id}/features` | Paginated features (CDS/ORF/annotations) |
| POST | `/api/v1/genomes/{id}/cds/extract` | Extract longest annotated CDS by exact `gene_id`; optional `transcript_id`; HTTP 202 and cancellable job |
| POST | `/api/v1/genomes/{id}/annotations` | Upload GFF/BED annotation |
| POST | `/api/v1/promoters/design` | Design promoter primers for a CDS |

### Specificity

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/specificity/local` | Check primer specificity in given template |
| POST | `/api/v1/specificity/genome` | Start genome-wide specificity check job |

### Batch

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/batch/design` | Submit batch design job (CSV/TSV/XLSX upload) |
| GET | `/api/v1/exports/{job_id}` | Download job results (format=csv/tsv/xlsx/json) |

### Presets

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/presets` | List all presets (built-in + custom) |
| POST | `/api/v1/presets` | Create custom preset |
| GET | `/api/v1/presets/{id}` | Get preset by ID |
| PATCH | `/api/v1/presets/{id}` | Update custom preset |
| DELETE | `/api/v1/presets/{id}` | Delete custom preset |

### Jobs

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/jobs` | List recent jobs |
| GET | `/api/v1/jobs/queue` | Get worker, queue, and resource-lane utilization |
| GET | `/api/v1/jobs/{id}` | Get job status/result |
| POST | `/api/v1/jobs/{id}/cancel` | Cancel a running job |
| GET | `/api/v1/jobs/{id}/events` | SSE event stream for progress |

## SSE Event Format

`GET /api/v1/jobs/{id}/events` returns `text/event-stream`:

```
event: status
data: {"job_id": "...", "status": "running", "progress": {"percent": 42, ...}}

event: progress
data: {"percent": 45, "stage": "Scanning sequence 3/10"}

: keepalive

event: completed
data: {"job_id": "...", "job_type": "...", "status": "completed", "progress": {"percent": 100, ...}, "error": null, "error_code": null, ...}
```

The initial frame is `status`; terminal frames are exactly one of `completed`,
`failed`, `cancelled`, or `interrupted`, followed by stream closure. Terminal frames carry the
same lifecycle snapshot as `GET /api/v1/jobs/{id}` but do **not** inline the result payload
(regression-locked by `tests/test_jobs_sse.py`); fetch the result and its archive metadata from
`GET /api/v1/jobs/{id}` after the terminal event. The stream does not currently provide event
IDs or replay missed progress after reconnect.

## Legacy API

The following legacy endpoints are transitional shims. Their historical response
shapes are not guaranteed; migrate integrations to the corresponding v1 endpoint.

| Method | Old Path | New Equivalent |
|--------|----------|---------------|
| GET | `/api/presets` | `/api/v1/presets` |
| GET | `/api/engine` | `/api/v1/engine` |
| POST | `/api/analyze` | `/api/v1/sequence/analyze` |
| POST | `/api/design` | `/api/v1/design` |
| POST | `/api/thermo` | `/api/v1/thermo` |
| POST | `/api/sequence/reverse-complement` | `/api/v1/sequence/reverse-complement` |
| POST | `/api/sequence/extract` | `/api/v1/sequence/extract` |
| POST | `/api/sequence/filter` | `/api/v1/sequence/filter` |


## Circular outward amplification

`POST /api/v1/cloning/outward-design/jobs` returns **202** with `{job_id, status}`.
Read the owned task at `GET /api/v1/jobs/{job_id}` or subscribe to `/events`;
`POST /api/v1/jobs/{job_id}/cancel` requests cooperative cancellation.
Cancellation is checked before and after the native call; a native call already
in progress runs to its next safe boundary. A task completed before cancellation
remains completed and cancellation returns false.

Provide exactly one source: `sequence` (ACGTN, up to 500,000 bases), or
`template_id` and optional `seqid` (required for a multi-record reference).
Declare circular topology through `operation`: `delete` with `start` and `end`,
or `linearize` with only `start`. Coordinates are **0-based half-open**;
`start > end` deletes clockwise across the origin. `forward_window` and
`reverse_window` default to 60 bp (20–5,000); `num_return` defaults to 3 (1–10).
Optional `forward_tail`, `reverse_tail` are literal 5′ tails; no overlap is inferred.
`product_size_range` accepts a single `min-max` range. The synchronous
`POST /api/v1/cloning/outward-design` remains available.

Results include `coordinate_system`, `transformation`, actual amplicon lengths,
original-circle segments, binding regions, annealing sequences and full oligos.
`position_constraint_enforced` describes the Primer3 window constraint only;
it does not represent whole-genome specificity screening. Engine coordinates
outside the windows or inconsistent binding sequences fail the task. Raw sequence,
coordinate, file access and form-controlled argument overrides are rejected.
