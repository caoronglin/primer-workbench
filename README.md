# Primer3 Web Workbench

A local, web-based primer design workbench powered by [Primer3](https://primer3.org/).
Design PCR, qPCR, cloning, sequencing, CDS, and promoter primers right from your
browser — everything runs locally on your machine, no data leaves your computer.

> The supported release artifact is built from `frontend/dist` and copied into
> `primer3/web_assets`; screenshots are intentionally not treated as a build input.
>
> **Security boundary:** v2.0.0 is a local-first, single-user application. Keep
> it on `127.0.0.1`. A public or shared-network deployment requires an
> authenticated TLS reverse proxy and request-rate/concurrency limits.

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
- **Genome Workspace** — Upload FASTA genomes, GFF/GTF annotations, BED files;
  browse chromosomes, extract subsequences, and design primers by gene name or
  coordinates
- **Batch Design** — Design primers for hundreds of sequences at once with
  progress tracking and Excel/CSV export
- **Thermodynamic Analysis** — Hairpin, homodimer, heterodimer, and 3'-end
  stability calculations
- **Sequence Tools** — Reverse complement, translation, ORF finding, promoter
  extraction, subsequence filtering
- **Specificity Checking** — Check for off-target binding against uploaded
  genomes
- **Preset Library** — Built-in presets for common applications; save and share
  your own parameter sets
- **Job History** — Persistent history of design jobs with results saved locally
- **Export Results** — Download results as Excel (.xlsx), CSV, or JSON

---

## Quick Start

### Option 1: pip install

```bash
pip install -e .
primer
```

The application starts on `http://127.0.0.1:8000` and opens your browser
automatically.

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
| `PRIMER_WEB_PORT`        | `8000`             | Bind port                                  |
| `PRIMER_DATA_DIR`        | `./primer-data`    | Directory for uploads, jobs, and state     |
| `PRIMER_MAX_UPLOAD_SIZE` | `524288000`        | Max storage upload size in bytes (500 MB)  |
| `PRIMER_MAX_PARSE_SIZE`  | `16777216`         | Max parser input in memory (16 MiB); must not exceed upload size |
| `PRIMER_MAX_WORKERS`     | `4`                | Worker threads for CPU-bound tasks         |
| `PRIMER3_CORE_PATH`      | (auto-detect)      | Path to `primer3_core` binary              |
| `PRIMER_OPEN_BROWSER`    | `true`             | Open browser on startup                    |
| `PRIMER_THERMO_CACHE`    | `10000`            | Thermodynamic calculation cache size       |

---

## Development Setup

### Prerequisites

- Python 3.10+ (3.12 recommended)
- Node.js 20+
- C compiler (gcc/clang) if building Cython extensions from source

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

# Install dependencies
npm install

# Start dev server (proxies API requests to backend at :8000)
npm run dev
```

The Vite dev server runs at `http://127.0.0.1:5173` with hot module replacement.
API requests to `/api/*` are automatically proxied to the backend.

To build the frontend for production:

```bash
cd frontend
npm ci
npm run build
cd ..
node scripts/sync-web-assets.mjs
```

Vite writes the canonical bundle to `frontend/dist/`. Release/build scripts then
sync that exact bundle into `primer3/web_assets/`, which is served by FastAPI.
This keeps Docker, Tauri, and the Python package on one frontend artifact.

### Running tests

```bash
# Backend release test gate
python -m pytest tests/ -q

# Frontend release test gate
cd frontend
npm ci
npm run lint
npm run test:run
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
│   │   └── primer3_adapter/      # Abstraction over Cython bindings / subprocess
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
├── packaging/                    # PyInstaller packaging
│   ├── primer-backend.spec       # Supported PyInstaller backend spec
│   └── primer-backend-entry.py   # Frozen backend entry point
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
(cd frontend && npm ci && npm run build)
node scripts/sync-web-assets.mjs

# Install the pinned release tool
pip install "pyinstaller==6.22.1"

# Build Primer3 command-line binaries and a clean native ABI, then package.
make -C primer3/src/libprimer3 clean all
python setup.py build_ext --inplace
pyinstaller packaging/primer-backend.spec --clean --noconfirm
```

The resulting binary is placed in `dist/primer-backend/primer-backend`.
Run its `--help` smoke check before publishing, and run frontend tests after
installing frontend dependencies with `npm ci`. Platform-native portable
carriers are built by `scripts/build-portable.sh` (Linux),
`scripts/build-portable-macos.sh` (macOS), and
`scripts\build-portable-win.bat` (Windows). Each builds Primer3 binaries from
source and performs a readiness smoke check. GitHub Actions builds candidate
carriers after merges to `main` and publishes all platform carriers only for
`v*` release tags.

The frozen backend entry point is `packaging/primer-backend-entry.py`. It reads
`PRIMER_HOST`, `PRIMER_PORT`, and `PRIMER_DATA_DIR`, configures bundled resource
paths when frozen, and starts the FastAPI application with Uvicorn.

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

Legacy endpoints at `/api/*` are transitional compatibility shims only. New
clients should use `/api/v1/*`; legacy response shapes are not guaranteed to
match every historical Primer3Web v1 behavior.

---

## Docker Details

The `Dockerfile` uses a three-stage build:

1. **node-builder** (`node:20-alpine`) — Installs npm dependencies and runs
   `npm run build` to produce static assets in `primer3/web_assets/`.
2. **python-builder** (`python:3.12-slim`) — Installs build-essential, builds
   libprimer3 from source via `make`, compiles Cython C extensions from
   pre-generated `.c` files using the repository `setup.py`, and pip-installs
   Python packages.
3. **runtime** (`python:3.12-slim`) — Copies only the installed packages,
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

The Python bindings (primer3-py) are Copyright (C) 2014-2025 Ben Pruitt &
Nick Conway; 2014-2018 Wyss Institute.

---

## Acknowledgments

- [Primer3](https://primer3.org/) — The underlying primer design engine
- [primer3-py](https://github.com/libnano/primer3-py) — Python/Cython bindings
  that this project builds upon
