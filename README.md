# D509引物设计平台 (D509 Primer Design Platform)

A local, web-based primer design platform powered by [Primer3](https://primer3.org/).
Design PCR, qPCR, cloning, sequencing, CDS, and promoter primers right from your
browser — everything runs locally on your machine, no data leaves your computer.

> The supported release artifact is built from `frontend/dist` and copied into
> `primer3/web_assets`; screenshots are intentionally not treated as a build input.
>
> **Security boundary:** v3.9.0 is a local-first, single-user application. Keep
> it on `127.0.0.1`. A public or shared-network deployment requires an
> authenticated TLS reverse proxy and request-rate/concurrency limits.

Architecture, FASTA indexer selection, and BLAST evidence boundaries are documented in
[`docs/project-architecture.md`](docs/project-architecture.md).

---

## Features

- **PCR Primer Design** — Standard PCR primers with full parameter control
  (product size, Tm, GC content, primer length, poly-X, 3' stability, etc.)
- **qPCR Primer Design** — Optimized for quantitative PCR with amplicon size
  constraints and secondary structure checks
- **Cloning Primer Design** — Add restriction sites, overhangs, and tags
- **Sequencing Primer Design** — Primers for Sanger / NGS verification
- **CDS Primer Design** — Design primers within coding sequences, spanning
  intron/exon boundaries when using genome coordinates
- **Promoter Primer Design** — Target promoter regions upstream of genes
- **Genome Workspace** — Upload FASTA genomes (including streaming `.fasta.gz`/`.fa.gz`), GFF/GTF annotations, BED files;
  browse chromosomes, extract subsequences, and design primers by gene name or
  coordinates
- **Batch Design** — Design primers for hundreds of sequences at once with
  progress tracking and Excel/CSV export
- **Gene ID → CDS** — Extract the longest spliced CDS from the selected FASTA
  and GFF3/GTF, or choose a transcript explicitly; reverse-complement minus
  strands and copy/download FASTA with reference and annotation provenance
- **Thermodynamic Analysis** — Hairpin, homodimer, heterodimer, and 3'-end
  stability calculations
- **Sequence Tools** — Reverse complement, translation, ORF finding, promoter
  extraction, subsequence filtering
- **Specificity Checking** — Check for off-target binding against uploaded
  genomes with local orientation-aware scanning
- **Bowtie 1 Primer Scoring** — Score each primer independently at 0/1/2/3
  mismatches (100/80/55/25), apply the terminal 3′ penalty, and combine paired
  loci using the 10 KB product-distance rule
- **IGV-style Context Map** — Inspect a 10 KB window with gene, transcript,
  5′UTR, CDS, 3′UTR, primer arrows, amplicon bridges, hover details, and SVG export
- **Preset Library** — Built-in presets for common applications; save and share
  your own parameter sets
- **Job History** — Persistent history of design jobs with results saved locally
- **Export Results** — Download results as Excel (.xlsx), CSV, or JSON

## Design workflow

The recommended workflow is: prepare a sequence → choose a preset → choose a Primer3 task mode and oligo type → set interval and physical constraints → review candidates → run specificity checks → export and record the result. The form exposes common controls without removing the complete registered `global_args` editor.

### Structured design controls

`POST /api/v1/design` accepts the following high-level controls in addition to the advanced Primer3 arguments:

| Control | Meaning |
|---|---|
| `task_mode` | `generic`, `pick_pcr_primers`, `pick_pcr_primers_and_hybridization_probe`, `pick_left_only`, `pick_right_only`, `pick_hyb_probe_only`, or `check_primers` |
| `primer_type` | `pair`, `left`, `right`, or `probe`; mapped to the Primer3 pick flags |
| `included_regions` | Search windows as `{start,length}` objects |
| `target_regions` | Target intervals as `{start,length}` objects |
| `excluded_regions` | Forbidden intervals as `{start,length}` objects |
| `primer_size_*`, `primer_tm_*`, `primer_gc_*` | Length/Tm/GC minimum, optimum, and maximum values |
| `product_size_ranges` | One or more `[min,max]` product ranges |
| `num_return` | Number of candidate pairs to return |

Primer3 regions use **0-based, half-open** coordinates. For example, `{ "start": 100, "length": 50 }` means `[100,150)`. GFF/GTF coordinates are normally 1-based closed and BED coordinates are 0-based half-open; convert explicitly before sending design coordinates. The server validates intervals against the template length.

Example:

```json
{
  "sequence": ">amplicon\nACGT...",
  "preset_id": "qpcr",
  "task_mode": "pick_pcr_primers",
  "primer_type": "pair",
  "target_regions": [{"start": 240, "length": 30}],
  "excluded_regions": [{"start": 300, "length": 20}],
  "primer_size_min": 18,
  "primer_size_opt": 20,
  "primer_size_max": 27,
  "primer_tm_min": 58,
  "primer_tm_opt": 60,
  "primer_tm_max": 63,
  "primer_gc_min": 35,
  "primer_gc_max": 65,
  "product_size_ranges": [[80, 180]],
  "num_return": 5
}
```

The response remains synchronous for interactive use and now includes a `job_id`. The same run is also persisted in Job History as `primer_design`, without duplicating the full raw Primer3 dump in the history record.

### Prebuilt genome and annotation resources

`GET /api/v1/genome/resources` lists packaged reference manifests. Each manifest includes the resource version, FASTA/GFF3 filenames, sizes, SHA-256 digests, and an explicit demo flag. The bundled `demo_amplicon_v1` is a small synthetic tutorial reference; it must not be interpreted as a complete biological genome.

Install and index a resource with:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/genome/resources/demo_amplicon_v1/install
# response: {"resource_id":"...", "job_id":"...", "status":"running"}
```

Installation is a Host job: FASTA is copied through content-addressed storage, indexed with streaming FASTA offsets, and the bundled annotation is parsed into local feature indexes. User-provided large FASTA/GFF/BED files should continue to use the upload/chunked-upload endpoints; `.fasta.gz`, `.fa.gz`, and related gzip FASTA names are expanded in bounded streaming chunks before indexing, then stored as a seekable canonical FASTA. The server does not read whole chromosomes into browser state.

### Unified third-party tools

All integrated command-line tools use the project-local `bin/` tree. The tracked
layout and versions are in [`bin/tools-manifest.json`](bin/tools-manifest.json):

```text
bin/blast/    # NCBI BLAST+ archive or blastn/makeblastdb
bin/bowtie/   # optional Bowtie 1 and bowtie-build
bin/samtools/ # optional samtools/HTSlib faidx
bin/seqkit/   # optional SeqKit faidx fallback
```

Large payloads are deliberately ignored by Git. To prepare the host-platform
BLAST archive for a local or portable build, run
`python scripts/prepare_tools.py`; CI runs the same helper and caches the result
per platform. Runtime discovery accepts `bin/<tool>/`, staged
`bin/<tool>/<platform>/bin/`, explicit `PRIMER_*_BIN` values, and then system
PATH where appropriate. SeqKit is an optional FASTA/Q utility, not an aligner,
and cannot replace BLAST or Bowtie.

### Specificity screening

Local screening is available at `POST /api/v1/specificity/local`. It supports a single primer or a pair report. Pair screening scans both orientations and accepts `max_mismatches` from 0–5; its `pass_count`, per-pair binding sites, and mismatch counts are intended as a transparent pre-screen, not a replacement for full aligners. Genome-wide screening is submitted to `POST /api/v1/specificity/genome` and runs as a persistent background job against an indexed genome.

Bowtie 1 and BLAST availability are reported by `GET /api/v1/specificity/bowtie/status` and `GET /api/v1/specificity/blast/status`. Manual whole-genome or coordinate-centered requests can be submitted to `POST /api/v1/specificity/bowtie` or `POST /api/v1/specificity/blast`; each returns a persisted job ID. Whole-genome BLAST is queued only when the request sets `screen_specificity=true`; the field defaults to `false`, so a design without it queues no whole-genome job and reports `specificity_status="not_requested"`. Selecting a genome does not enable screening on its own. API clients may explicitly set `bowtie_enabled=true` to add independent Bowtie evidence to a screening they requested. Coordinate fields remain available for target annotation and the separate 10 KB context visualization; they do not trigger synchronous mismatch scoring. When Bowtie is requested, its separate evidence follows these rules:

1. Each primer is matched independently with Bowtie 1 using `-a --best --strata -v 3`. Bowtie 1 cannot represent four or more mismatches in this mode, so no hit within the configured 0–3 limit is reported as `no_hit_or_high_mismatch` with score 0.
2. The single-primer scores are `0/1/2/3 mismatches = 100/80/55/25`; a mismatch in the final 3 bases subtracts 10. Additional best-stratum loci subtract 5 each, capped at 30.
3. Valid PCR orientations are left `+` and right `-`, on the same sequence with the right locus downstream. The product span `right.end - left.start + 1` is divided by 2 at `≤10,000 bp` and by 4 above `10,000 bp` (exactly 10,000 uses ÷2).
4. When a screening is requested, the persistent worker builds or reuses the whole-genome BLAST database and screens the candidate pairs. Explicit Bowtie requests build its index on demand and record a separate report; Bowtie availability cannot turn a missing BLAST report into a passing specificity result.

The design response and export retain `bowtie_status`, `bowtie_scope`, `bowtie_summary`, `blast_status`, `blast_scope`, and per-pair evidence for history/audit (all `not_requested` when no screening was queued), but the design results page does not render mismatch scores, candidate-pool summaries, or specificity status cards. BLAST reports update multi-factor ordering; only the final selected pairs are presented, and the original Primer3 design score remains unchanged. BLAST scores are screening evidence, not a claim of experimental PCR success. Genome-wide screening is submitted to `POST /api/v1/specificity/genome`, `POST /api/v1/specificity/bowtie`, or `POST /api/v1/specificity/blast` and runs as a persistent background job against an indexed genome.

Use a reference matching the biological sample. Repeats, paralogs, structural variants, and reference-version differences can change specificity conclusions.

See [Bowtie 1 primer specificity: literature and cases](docs/bowtie-primer-specificity.md) for the evidence basis, reproducible examples, GFF3 transcript-selection rule, and reporting limitations.

### History, restart recovery, and data safety

Jobs are stored under `PRIMER_DATA_DIR/jobs`. Interactive designs, batch design, genome indexing, CDS scans, and specificity scans share this history. List requests use a bounded summary projection; oversized terminal results are kept in adjacent gzip JSON sidecars and loaded only for the selected record or export. Closing the browser does not cancel Host work. On process restart, jobs that were `pending`, `queued`, or running are marked `interrupted` with a recovery note rather than being resumed unsafely or reported as successful. Terminal records are pruned after `PRIMER_JOB_TTL_HOURS` (default 168) and the retained terminal record cap (default 500) is enforced as records complete; set either retention value to `0` to disable that specific limit. Legacy records without a trustworthy terminal timestamp are retained conservatively.

The application is local-first and single-user. Keep the server bound to `127.0.0.1`; records can contain sequences and design parameters, so protect the data directory.

---

## Quick Start

### Option 1: pip install

```bash
pip install -e .
primer
```

The application starts on `http://127.0.0.1:8000` and opens your browser
automatically.

#### Optional extra: virtual cloning check

The cloning check (virtual restriction digestion) uses Biopython's enzyme
catalogue, which ships as the `cloning` extra:

```bash
pip install -e ".[cloning]"
```

It is also in `requirements.txt`, so the container and portable builds include
it. Without it the app still runs: the cloning page reports the enzyme library
as unavailable instead of showing an empty digestion.

### Option 2: Docker Compose

```bash
docker compose up --build
```

Then open `http://localhost:8000` in your browser. Data is persisted in a
Docker named volume (`primer-data`).

```bash
# Run in detached mode
docker compose up -d --build

# View logs
docker compose logs -f

# Stop
docker compose down
```

### Option 3: Development mode

See [Development Setup](#development-setup) below.

---

## Configuration

Configuration is via environment variables (prefixed with `PRIMER_`) or a `.env`
file in the working directory. Copy `.env.example` to `.env` to get started:

| Variable                 | Default            | Description                                |
|--------------------------|--------------------|--------------------------------------------|
| `PRIMER_WEB_HOST`        | `127.0.0.1`        | Bind address                               |
| `PRIMER_LOG_LEVEL`       | `INFO`             | Application log level (`DEBUG`/`INFO`/`WARNING`/`ERROR`/`CRITICAL`) |
| `PRIMER_WEB_PORT`        | `8000`             | Bind port for the CLI/uvicorn entries. The Docker image listens on a fixed internal `8000`; change the host mapping in `docker-compose.yml` instead |
| `PRIMER_DATA_DIR`        | `./primer-data`    | Directory for uploads, jobs, and state     |
| `PRIMER_LOCAL_DATA_ROOT` | (unset)            | Optional separate host directory for reference/template files; blank values use `PRIMER_DATA_DIR/local-data`, not the working directory |
| `PRIMER_MAX_UPLOAD_SIZE` | `8589934592`       | Max storage upload size in bytes (8 GiB)  |
| `PRIMER_MAX_PARSE_SIZE`  | `268435456`        | Max parser input in memory (256 MiB); must not exceed upload size |
| `PRIMER_MAX_EXPANDED_SIZE` | `8589934592`     | Max bytes one compressed upload may decompress to (8 GiB); must not be smaller than the parse limit |
| `PRIMER_MAX_COMPRESSION_RATIO` | `200`         | Max expanded/compressed byte ratio for one compressed upload |
| `PRIMER_CHUNK_SIZE`      | `4194304`          | Chunk size in bytes for chunked uploads (4 MiB) |
| `PRIMER_MAX_WORKERS`     | `4`                | Concurrent persisted-job workers            |
| `PRIMER_JOB_QUEUE_SIZE`  | `32`               | Pending jobs admitted beyond active workers|
| `PRIMER_JOB_IO_WORKERS`  | `2`                | Concurrent genome/upload I/O jobs          |
| `PRIMER_JOB_EXTERNAL_WORKERS` | `2`           | Concurrent Bowtie/BLAST jobs              |
| `PRIMER_JOB_PROGRESS_PERSIST_INTERVAL` | `0.25` | Minimum seconds between progress snapshots |
| `PRIMER_CLEANUP_INTERVAL_SECONDS` | `3600` | Periodic retention sweep interval for abandoned uploads and window caches; `0` disables the periodic sweep (startup still sweeps) |
| `PRIMER_BOWTIE_WINDOW_CACHE_LIMIT` | `64` | Newest cached 10 KB Bowtie window indexes kept per genome; `0` disables pruning |
| `PRIMER_INDEX_CACHE_TTL_SECONDS` | `30` | In-process reuse of a validated FASTA index between coordinate reads (the one-time payload SHA fingerprint is cached separately). `0` disables the index-level cache |
| `PRIMER_FEATURE_CACHE_MAX_MB` | `512` | Resident feature-partition cache budget in MiB for whole-partition reads. Coordinate-window queries use the persisted byte-offset `window_index/` instead and do not need the partition resident; `1024` also keeps large repeat partitions resident for full scans, `0` disables residency |
| `PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS` | `500000` | CDS rows one Gene CDS extraction may hold in memory in a single pass. When the annotation store's published CDS row count (partition manifest `type_counts`, otherwise the complete type histogram) exceeds it, extraction re-scans: pass one keeps only gene/transcript rows, pass two collects only this gene's CDS rows, and the assembled FASTA is unchanged. `0` always uses the two-pass (minimum-memory) path; a store without published counts stays on the single pass |
| `PRIMER_JOB_TTL_HOURS` | `168` | Terminal history retention period; `0` disables TTL pruning |
| `PRIMER_UPLOAD_TTL_HOURS` | `72` | Retention period for abandoned upload sessions |
| `PRIMER_JOB_HISTORY_MAX_RECORDS` | `500` | Maximum retained terminal records; `0` disables the cap |
| `PRIMER_JOB_HISTORY_INLINE_RESULT_BYTES` | `65536` | Result size threshold before gzip sidecar archival |
| `PRIMER3_CORE_PATH`      | (auto-detect)      | Path to `primer3_core` binary. `PRIMER_PRIMER3_CORE_PATH` is still accepted as a legacy alias |
| `PRIMER_USE_BINDINGS`    | `true`             | Prefer the Cython bindings; set `false` to force the `primer3_core` subprocess engine |
| `PRIMER_BOWTIE_BIN`      | (auto-detect)      | Optional path to Bowtie 1 executable       |
| `PRIMER_BOWTIE_BUILD`    | (auto-detect)      | Optional path to `bowtie-build` executable |
| `PRIMER_BOWTIE_BUILD_TIMEOUT_SECONDS` | `14400` | Finite seconds allowed for reusable Bowtie index construction; raise for expected large references |
| `PRIMER_BOWTIE_BUILD_THREADS` | `4` | Threads inside one serialized `bowtie-build` process (1–16; capped by host CPU count) |
| `PRIMER_FASTA_INDEXER`   | `auto`             | `samtools` → `seqkit` → Python fallback   |
| `PRIMER_SAMTOOLS_BIN`    | (auto-detect)      | Optional path to bundled/system `samtools` |
| `PRIMER_SEQKIT_BIN`      | (auto-detect)      | Optional path to bundled/system `seqkit`   |
| `PRIMER_BLASTN_BIN`      | (auto-detect)      | Optional path to `blastn` executable. `PRIMER_BLAST_BIN` is still accepted as a legacy alias (the canonical name wins) |
| `PRIMER_MAKEBLASTDB_BIN` | (auto-detect)      | Optional path to `makeblastdb` executable  |
| `PRIMER_OPEN_BROWSER`    | `true`             | Open browser on startup (CLI entry)        |
| `PRIMER_THERMO_CACHE_SIZE` | `10000`          | Thermodynamic calculation cache size. `PRIMER_THERMO_CACHE` is still accepted as a legacy alias |
| `PRIMER_CORS_ORIGINS`    | localhost/127.0.0.1 port 5173 | Comma-separated explicit origins, loaded through Settings from environment or `.env`; environment takes precedence. `*` is rejected; an empty list disables cross-origin access. Port 3080 must now be listed explicitly if needed |

`PRIMER_BOWTIE_BUILD_TIMEOUT_SECONDS` applies only to reusable whole-genome or window index construction, not a completed-index search. Keep it finite and coordinate it with process-manager and job-runner limits. `PRIMER_BOWTIE_BUILD_THREADS` accelerates a single serialized first-time builder; it does not launch competing builders for the same genome and does not change completed-index search options. Its default is 4 (bounded by the host CPU count); set it to `1` when memory headroom is limited. The setting affects a newly built or deliberately rebuilt index only—an already published index is reused immediately and is not rebuilt merely because the thread setting changes. Under the current blocking external-tool implementation, a cancellation request during an active index build is recorded but takes effect after the child process returns.

---

## Development Setup

### Prerequisites

- Python 3.14+ (3.14 and 3.15 locally verified; 3.14 remains the release target)
- Node.js 22+ (supported LTS)
- C compiler (gcc/clang) if building Cython extensions from source
- Bowtie 1 (`bowtie` and `bowtie-build`) for mismatch scoring; the UI continues without it and reports the unavailable status

Install Bowtie 1 with Mamba into the ignored project-local `bin/` tool tree (the backend auto-detects it):

```bash
mamba create -p ./bin/bowtie -y --override-channels -c conda-forge -c bioconda bowtie
```

### Backend

```bash
# Clone the repository
git clone https://github.com/caoronglin/primer-workbench.git primer-workbench
cd primer-workbench

# Create virtual environment
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# Install in editable mode with dev dependencies
pip install -e ".[dev]"

# Run with auto-reload
primer --reload --no-browser
```

The backend API is available at `http://127.0.0.1:8000`.

### Frontend

```bash
cd frontend

# Install dependencies (pnpm is the only supported package manager;
# the version is pinned by package.json `packageManager`)
pnpm install

# Start dev server (proxies API requests to backend at :8000)
pnpm run dev
```

The Vite dev server runs at `http://127.0.0.1:5173` with hot module replacement.
API requests to `/api/*` are automatically proxied to the backend.

To build the frontend for production:

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm run build
cd ..
node scripts/sync-web-assets.mjs
```

Vite writes the canonical bundle to `frontend/dist/`. Release/build scripts then
sync that exact bundle into `primer3/web_assets/`, which is served by FastAPI.
This keeps Docker and the Python package on one frontend artifact.

### Running tests

```bash
# Backend release test gate
python -m pytest tests/ -q

# Frontend release test gate
cd frontend
pnpm install --frozen-lockfile
pnpm run lint
pnpm run test:run
```

---

## Project Structure

```
primer-web/
├── primer3/                      # Main Python package
│   ├── __init__.py               # Package init, version, bindings import
│   ├── bindings.py               # Cython binding wrappers (calc_tm, design_primers, etc.)
│   ├── core.py                   # Subprocess wrapper for primer3_core binary
│   ├── analysis.py               # Higher-level analysis utilities
│   ├── argdefaults.py            # Primer3 default arguments / boulder IO
│   ├── p3helpers.pyx / .c / .so  # Cython helper extension (rev-comp, sanitize)
│   ├── thermoanalysis.pyx/.c/.so # Cython thermodynamics extension
│   ├── web/                      # FastAPI web application (v2 modular architecture)
│   │   ├── __init__.py           # App factory + CLI entry point (main())
│   │   ├── app.py                # FastAPI application factory
│   │   ├── settings.py           # Pydantic-settings configuration
│   │   ├── errors.py             # Error handlers
│   │   ├── logging.py            # Logging setup and middleware
│   │   ├── api/v1/               # REST API routes
│   │   │   ├── router.py         # API router aggregator
│   │   │   ├── health.py         # Health/readiness checks
│   │   │   ├── design.py         # Primer design endpoints
│   │   │   ├── thermo.py         # Thermodynamic analysis
│   │   │   ├── sequence.py       # Sequence utilities
│   │   │   ├── genome.py         # Genome workspace
│   │   │   ├── specificity.py    # Specificity checking
│   │   │   ├── batch.py          # Batch design jobs
│   │   │   ├── presets.py        # Preset management
│   │   │   ├── jobs.py           # Job history
│   │   │   ├── primer3.py        # Raw Primer3 parameter access
│   │   │   └── engine.py         # Engine info endpoint
│   │   ├── services/             # Business logic layer
│   │   ├── repositories/         # Data persistence layer
│   │   ├── schemas/              # Pydantic request/response models
│   │   ├── genome/               # Genome parsers (FASTA, GFF, BED, ORF, promoter)
│   │   ├── storage/              # File storage for uploads
│   │   ├── workers/              # Thread pool executor
│   │   ├── primer3_adapter/      # Abstraction over Cython bindings / subprocess
│   │   ├── reference_resources.py # Packaged reference manifest and digests
│   │   └── reference_data/        # Explicitly labelled demo FASTA/GFF3 files
│   ├── web_assets/               # Built frontend (index.html + assets/)
│   └── src/libprimer3/           # Primer3 C library source + binaries
│       ├── primer3_core          # Compiled primer3 binary
│       ├── Makefile              # Build instructions for C library
│       └── primer3_config/       # Thermodynamic parameter files
├── frontend/                     # React + Vite frontend
│   ├── src/                      # React source code
│   ├── index.html                # Vite entry HTML
│   ├── package.json
│   └── vite.config.js            # Vite config (proxy, build output)
├── bin/                          # Third-party tools and release assets
│   ├── blast/                     # NCBI BLAST+ archives (downloaded, not committed)
│   ├── bowtie/                    # Optional staged Bowtie 1 payload
│   ├── samtools/                  # Optional staged samtools/HTSlib payload
│   ├── seqkit/                    # Optional staged SeqKit payload
│   └── tools-manifest.json        # Versions, sources, and target mapping
├── packaging/                    # PyInstaller packaging
│   ├── primer-backend.spec       # Supported PyInstaller backend spec
│   └── primer-backend-entry.py   # Frozen backend entry point
├── scripts/                      # Release/build helpers
│   └── prepare_tools.py          # Download/validate host-platform tools
├── tests/                        # Test suite
├── pyproject.toml                # Project metadata and dependencies
├── requirements.txt              # Pip dependencies (for Docker)
├── Dockerfile                    # Multi-stage Docker build
├── docker-compose.yml            # Docker Compose service definition
├── .env.example                  # Example environment configuration
└── README.md                     # This file
```

---

## Technology Stack

### Backend
- **[FastAPI](https://fastapi.tiangolo.com/)** — Modern async web framework
- **[Uvicorn](https://www.uvicorn.org/)** — ASGI server
- **[Pydantic](https://docs.pydantic.dev/) / pydantic-settings** — Data validation and settings
- **[Primer3](https://primer3.org/)** — Core primer design engine (C library + Cython bindings)
- **[pandas](https://pandas.pydata.org/)** — Data processing for batch exports
- **[openpyxl](https://openpyxl.readthedocs.io/)** — Excel (.xlsx) export
- **[python-multipart](https://github.com/Kludex/python-multipart)** — File upload parsing

### Frontend
- **[React 18](https://react.dev/)** — UI framework
- **[Vite](https://vitejs.dev/)** — Build tool and dev server
- **[Tailwind CSS 4](https://tailwindcss.com/)** — Utility-first CSS
- **[TanStack Query](https://tanstack.com/query)** — Server state management
- **[TanStack Virtual](https://tanstack.com/virtual)** — Large list virtualization
- **[React Hook Form](https://react-hook-form.com/)** — Form state management
- **[Zod](https://zod.dev/)** — Schema validation
- **[Lucide React](https://lucide.dev/)** — Icon library
- **[idb-keyval](https://github.com/jakearchibald/idb-keyval)** — IndexedDB for local caching

---

## Building the Desktop App

The application can be packaged as a standalone desktop executable using
[PyInstaller](https://pyinstaller.org/):

```bash
# Build the canonical frontend bundle and copy it into the Python package
(cd frontend && pnpm install --frozen-lockfile && pnpm run build)
node scripts/sync-web-assets.mjs

# Use the build-system versions required by pyproject.toml, then install the pinned release tool
pip install --upgrade "setuptools>=84.0.0" "wheel>=0.48.0"
pip install "pyinstaller==6.22.3"

# Fetch/validate the host-platform BLAST+ archive into bin/blast/.
python scripts/prepare_tools.py

# Build Primer3 command-line binaries and a clean native ABI, then package.
make -C primer3/src/libprimer3 clean all
python setup.py build_ext --inplace
pyinstaller packaging/primer-backend.spec --clean --noconfirm
```

The resulting binary is placed in `dist/primer-backend/primer-backend`.
Run its `--help` smoke check before publishing, and run frontend tests after
installing frontend dependencies with `pnpm install --frozen-lockfile`. Platform-native portable
carriers are built by `scripts/build-portable.sh` (Linux),
`scripts/build-portable-macos.sh` (macOS), and
`scripts\build-portable-win.bat` (Windows). Each first runs
`scripts/prepare_tools.py`, which validates or downloads the matching NCBI BLAST+
archive into `bin/blast/`, then builds Primer3 binaries from source and performs
a readiness smoke check. GitHub Actions caches the per-platform archive, builds
Linux x86_64, Windows x86_64, and macOS x86_64 candidates in parallel, and
publishes all carriers only for `v*` release tags. Native macOS arm64 is not
listed because the official BLAST+ 2.17.0+ archive is x86_64-only; use an
Intel/Rosetta build until a native arm64 BLAST source is adopted.

The frozen backend entry point is `packaging/primer-backend-entry.py`. It reads
`PRIMER_HOST`, `PRIMER_PORT`, and `PRIMER_DATA_DIR`, configures bundled resource
paths when frozen, and starts the FastAPI application with Uvicorn. Third-party
executables and archives follow the tracked layout in `bin/`; large payloads are
ignored by Git and fetched by the release workflow.

---

## Deployment and Security

The supported deployment is local, single-user use. The CLI defaults to
`127.0.0.1`, and Docker Compose deliberately publishes only
`127.0.0.1:8000`. The application has no built-in user authentication or rate
limiting. Do not change the binding to a public interface unless an
**authenticated TLS reverse proxy** with request-size, rate, and concurrency
limits protects it.

See [SECURITY.md](SECURITY.md) and
[release readiness](docs/operations/release-readiness.md) for the release gate,
operational limitations, and artifact compatibility notes.

---

## API Documentation

When the server is running, interactive API documentation is available at:

- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`
- **OpenAPI JSON**: `http://localhost:8000/openapi.json`

Key API endpoints (prefixed with `/api/v1`):

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Liveness check |
| GET | `/ready` | Readiness check (engine + data dirs) |
| GET | `/engine` | Primer3 engine info |
| GET | `/primer3/params` | Primer3 parameter registry |
| POST | `/primer3/run` | Supported low-level operations: `reverse_complement`, `calc_tm`, `calc_hairpin_tm`, `engine_info`, `available_operations` |
| POST | `/design` | Design primers (single sequence) |
| POST | `/thermo` | Thermodynamic analysis |
| POST | `/batch/design` | Submit batch design job |
| GET | `/batch/{id}` | Get batch job status/results |
| GET | `/presets` | List presets |
| GET | `/cloning/enzymes` | Enzyme catalogue with the cut notation this build can stand behind |
| POST | `/cloning/digest` | Virtual restriction digestion (cloning check) |
| GET | `/genome/resources` | List packaged FASTA/GFF3 reference manifests |
| POST | `/genome/resources/{id}/install` | Install and index a bundled reference as a Host job |
| POST | `/genomes` | Direct genome FASTA upload and indexing job |
| POST | `/uploads` | Direct or chunked-upload initialization |
| POST | `/uploads/{id}/chunks` | Upload one bounded chunk |
| POST | `/uploads/{id}/complete` | Finalize a chunked upload |
| POST | `/sequence/reverse-complement` | Reverse complement |
| POST | `/sequence/extract` | Extract subsequence |
| GET | `/jobs` | Recent persisted jobs with optional filters |
| GET | `/jobs/{id}/events` | Named SSE job updates |
| POST | `/jobs/{id}/cancel` | Cancel an active job |
| POST | `/genomes/{id}/annotations` | Validate and attach GFF/GTF/BED annotation |
| POST | `/specificity/local` | Local single-primer or pair specificity screening |
| POST | `/specificity/genome` | Background specificity scan against an indexed genome |

Legacy endpoints at `/api/*` are transitional compatibility shims only. New
clients should use `/api/v1/*`; legacy response shapes are not guaranteed to
match every historical Primer3Web v1 behavior.

---

## Docker Details

The `Dockerfile` uses a three-stage build:

1. **node-builder** (`node:26.13.0-alpine`) — Installs pnpm dependencies and runs
   `pnpm run build` to produce static assets in `primer3/web_assets/`.
2. **python-builder** (`python:3.14-slim`) — Installs build-essential, builds
   libprimer3 from source via `make`, compiles Cython C extensions from
   pre-generated `.c` files using the repository `setup.py`, and pip-installs
   Python packages.
3. **runtime** (`python:3.14-slim`) — Copies only the installed packages,
   compiled extensions, binaries, static assets, and Python source into a
   slim image. Runs as non-root user `primer`.

The image exposes port 8000 and uses a named volume at `/data/primer-data` for
persistent storage.

---

## License

This project is licensed under **GPL-2.0**, the same license as
[Primer3](https://github.com/primer3-org/primer3) itself. See
`primer3/src/libprimer3/LICENSE.txt` and `primer3/src/libprimer3/gpl-2.0.txt`
for the full license text.

Primer3 is Copyright (C) 1996-2018 Whitehead Institute for Biomedical Research,
Steve Rozen, Andreas Untergasser, and Helen Skaletsky.

The bundled Python bindings use primer3-py 2.3.0 (with the Workbench thread-safety patch) and are Copyright (C) 2014-2025 Ben Pruitt &
Nick Conway; 2014-2018 Wyss Institute.

---

## Acknowledgments

- [Primer3](https://primer3.org/) — The underlying primer design engine
- [primer3-py](https://github.com/libnano/primer3-py) — Python/Cython bindings
  that this project builds upon
