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
data: {"job_id": "...", "status": "completed", "result": {...}}
```

The initial frame is `status`; terminal frames are exactly one of `completed`,
`failed`, `cancelled`, or `interrupted`, followed by stream closure. The stream does not
currently provide event IDs or replay missed progress after reconnect.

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
