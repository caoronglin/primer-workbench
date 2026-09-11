# Architecture Overview

Primer3 Web Workbench uses a **modular monolith** architecture: a FastAPI backend serving a React SPA, with optional desktop packaging via PyInstaller and Docker containerization.

## System Diagram

```
┌──────────────────────────────────────────────────────────┐
│                     Browser / Desktop                    │
│  ┌────────────────────────────────────────────────────┐  │
│  │              React 19 SPA (Vite-built)            │  │
│  │  ┌─────────┐ ┌──────────┐ ┌─────────┐ ┌────────┐  │  │
│  │  │  Primer │ │  Genome  │ │  Batch  │ │ Thermo │  │  │
│  │  │ Design  │ │ Workspace│ │ Design  │ │        │  │  │
│  │  └─────────┘ └──────────┘ └─────────┘ └────────┘  │  │
│  │  ┌─────────┐ ┌──────────┐ ┌─────────┐             │  │
│  │  │Specific- │ │ Presets  │ │ Results │             │  │
│  │  │  ity    │ │          │ │ Panel   │             │  │
│  │  └─────────┘ └──────────┘ └─────────┘             │  │
│  │     TanStack Query (server state)     │             │  │
│  └────────────────────────────────────────────────────┘  │
└────────────────────────┬─────────────────────────────────┘
                         │ HTTP / SSE
┌────────────────────────▼─────────────────────────────────┐
│                  FastAPI Application                     │
│  ┌────────────────────────────────────────────────────┐  │
│  │              API Layer (api/v1/)                   │  │
│  │  Routes: health, design, thermo, genome, jobs...  │  │
│  └────────────────────┬───────────────────────────────┘  │
│  ┌────────────────────▼───────────────────────────────┐  │
│  │            Service Layer (services/)               │  │
│  │  DesignService, ThermoService, GenomeService,    │  │
│  │  BatchService, PresetService, ExportService       │  │
│  └────────┬───────────────────────────┬──────────────┘  │
│  ┌────────▼────────┐         ┌────────▼──────────────┐   │
│  │Repositories     │         │ Primer3Adapter        │   │
│  │presets/jobs/    │         │ BindingsRunner /      │   │
│  │uploads          │         │ SubprocessRunner pool │   │
│  └─────────────────┘         └────────┬──────────────┘   │
│  ┌────────────────────────────────────▼──────────────┐   │
│  │  Workers/Executor (ThreadPool)                     │   │
│  │  - CancellationToken                             │   │
│  │  - ProgressReporter -> SSE                        │   │
│  └───────────────────────────────────────────────────┘   │
│  ┌───────────────────────────────────────────────────┐   │
│  │  Storage (uploads/, indexes/, tmp/)               │   │
│  │  - Content-addressed FASTA storage                │   │
│  │  - FASTA index (.json)                            │   │
│  │  - Annotation storage (GFF/BED)                   │   │
│  └───────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────┘
```

## Module Boundaries

### Backend (`primer3/web/`)

| Layer | Path | Responsibility |
|-------|------|---------------|
| API Routes | `api/v1/` | HTTP endpoints, request validation, response serialization |
| Schemas | `schemas/` | Pydantic models for requests/responses |
| Services | `services/` | Business logic (design, thermo, genome, batch, etc.) |
| Repositories | `repositories/` | Data persistence (presets, jobs, uploads) |
| Workers | `workers/` | Thread pool executor, jobs, progress, cancellation |
| Storage | `storage/` | File storage management (uploads, indexes) |
| Primer3 Adapter | `primer3_adapter/` | Abstraction over Cython bindings vs subprocess |
| Genome | `genome/` | FASTA streaming, ORF/CDS finding, GFF/BED parsing, promoter regions |

### Frontend (`frontend/src/`)

| Directory | Purpose |
|-----------|---------|
| `app/` | App shell: providers, navigation, routing, layout |
| `features/` | Feature modules (primer-design, genome, thermo, etc.) |
| `shared/api/` | API client, TanStack Query client, hooks |
| `shared/components/` | Reusable UI components (layout, feedback, forms) |
| `shared/hooks/` | Shared React hooks (abort, job events, storage) |
| `shared/lib/` | Utilities (i18n, primer3 values, sequence utils) |
| `shared/styles/` | Theme CSS and global styles |

## Data Flow

1. **HTTP Request** arrives at FastAPI route (`api/v1/`)
2. Route validates input via Pydantic schema
3. Route calls corresponding service method
4. Service orchestrates business logic:
   - Gets a Primer3 runner from the pool
   - Performs computation (possibly in thread pool for blocking work)
   - Reports progress via ProgressReporter for long jobs
5. Long-running jobs are submitted to JobExecutor:
   - Progress events are pushed to SSE subscribers
   - CancellationToken is checked at safe points
6. Service returns result dict
7. Route returns JSON response (or StreamingResponse for SSE/exports)

## Key Design Decisions

1. **Modular monolith, not microservices**: Single process, single deployable unit, internal layering for maintainability.
2. **Primer3 adapter pattern**: Swappable between in-process Cython bindings (fast, default) and subprocess (isolated, fallback).
3. **Thread-per-job model**: Local tool, so ThreadPoolExecutor is sufficient; no need for Celery/Redis.
4. **Content-addressed storage**: Uploaded genomes stored by SHA-256 hash for deduplication.
5. **Streaming FASTA**: Indexed random access avoids loading full genomes into memory.
6. **TanStack Query**: Server state management on frontend with caching, deduplication, background refetch.
7. **Code splitting**: React.lazy + Vite manualChunks for route-level code splitting.
8. **Optional Rust acceleration**: `crates/primer-core` provides safe-Rust primitives
   (FASTA indexing, k-mer index, ORF scanning, sliding GC), reached from Python through
   `primer3/_rust.py` only when the `primer_py` extension is installed. Pure-Python
   fallbacks keep the app working without it.

## Related documents

| Document | Scope |
|---|---|
| [`backend.md`](backend.md) | Backend layering, services, workers |
| [`frontend.md`](frontend.md) | React app structure and state handling |
| [`rust-core.md`](rust-core.md) | Rust crate layout, features, error type, Python contract |
| [`rust-core-remediation.md`](rust-core-remediation.md) | Defect log for the Rust acceleration layer |
| [`../repository-cleanup.md`](../repository-cleanup.md) | Removed artifacts and `.gitignore` policy |
