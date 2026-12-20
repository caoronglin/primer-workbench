# Architecture Design — Primer3 Workbench v4

## 1. Design Goals
1. **100% Authentic Primer3 (C) Fidelity**: Execute official `libprimer3 release 2.6.1` binaries (`primer3_core`, `oligotm`, `ntthal`, `amplicon3_core`) rather than reimplementing or approximating thermodynamic algorithms.
2. **Zero-CGO Native Desktop & Single-Binary Server**: Compile both `primer-desktop` (via `github.com/egoist/mygo`) and `primer-server` with `CGO_ENABLED=0` so cross-platform builds remain fast, deterministic, and dependency-free.
3. **Scientific Minimalist UI**: React 19 + Tailwind CSS v4 + Radix UI with clear 3-group navigation (`Design`, `Analysis`, `Library`), instant single-sequence design entry, responsive layouts, and zero lint warnings.

## 2. Backend Architecture (Go 1.27)

### 2.1 Persistent Primer3 C Worker Pool (`internal/primer3/pool.go`)
- Spawning `primer3_core` per HTTP request incurs process-creation and thermodynamic-table load overhead on every call.
- `Pool` maintains a fixed channel of long-lived `primer3_core` subprocesses communicating over stdin/stdout via the official **Boulder-IO** protocol (`KEY=VALUE\n...\n=\n`).
- Each request carries a `context.Context` deadline; if a worker times out or exits unexpectedly, the pool kills and respawns a clean replacement worker without blocking healthy workers.
- `ThermoRunner` wraps `oligotm`, `ntthal`, and `amplicon3_core` with a bounded mutex-protected LRU cache to accelerate repeated thermodynamic queries while capping memory.

### 2.2 Streaming Genome & Coordinate Semantics (`internal/genome/genome.go`)
- Builds `.fai` byte-offset indices in a single streaming pass (never loads multi-gigabyte FASTA files into RAM).
- Random-access sequence slicing uses `os.File.ReadAt` / `Seek` in $O(1)$ time.
- **Coordinate Contract**:
  - Primer3 / internal slices: **0-based half-open** `[start, end)`.
  - GFF3 / GTF annotations: **1-based inclusive** `[start, end]`, converted explicitly at boundaries.

### 2.3 Modular Bioinformatics Services
- `internal/cloning`: 36 REBASE Type-II restriction enzymes supporting both linear and circular (wrap-around) digests, plus circular outward amplification (inverse PCR) powered by Primer3 C.
- `internal/synthesis`: Host-specific codon optimizer (*E. coli*, *H. sapiens*, *S. cerevisiae*, *A. thaliana*) with 1-codon backtracking for forbidden restriction sites and homopolymers, followed by an **independent re-translation & motif verifier**.
- `internal/methylation`: Bisulfite conversion (methylated vs unmethylated strands), Gardiner-Frommer CpG island detection, and MSP/BSP primer design via Primer3 C.
- `internal/specificity`: Explicit opt-in screening; probes real `blastn`/`bowtie` binaries and honestly reports `unavailable` when absent—never masks missing tools as `pass`.
- `internal/jobs`: Persistent background job registry with SSE progress streams, cancellation, and startup recovery marking unfinished prior-run jobs as `interrupted`.

## 3. Desktop GUI Architecture (MYGO)
- `cmd/primer-desktop/main.go` boots the Go API server on an ephemeral loopback port (`127.0.0.1:0`), verifies `/api/v1/health`, and launches a native OS WebView window via `github.com/egoist/mygo` pointed at the local embedded React 19 + Tailwind CSS v4 frontend.
- Closing the window triggers graceful shutdown of the HTTP server and clean termination of all `primer3_core` pool workers.

## 4. Frontend Architecture (React 19 + Tailwind CSS v4)
- **Core UI**: React 19 + Tailwind CSS v4 + Radix UI primitives, light/dark theme toggle, and ZH/EN i18n.
- **Data & I/O**: TanStack Query for server state, TanStack Virtual for long lists, React Hook Form + Zod for input validation, and IndexedDB (`idb-keyval`) for local draft caching.
- **Data Visualization**: SVG-based amplicon melting curve, candidate pair Tm comparison, and proportional amplicon position track.
- **State Isolation**: Strict MVU runtime (`src/mvu/runtime.js`) with REST JSON / Multipart / SSE transport to the Go backend.
- **Quality Gates**: ESLint, Vitest, and Vite production build (`pnpm lint`, `pnpm test:run`, `pnpm build`).


## MVU (Model-View-Update) & Frontend/Backend Isolation

```
┌──────────────────────────────────────────────────────────────────────┐
│  Frontend (Strict MVU · Zero Direct I/O in View)                     │
│   View(model, dispatch) ──Msg──▶ Pure update(model, msg)             │
│         ▲                              │ [nextModel, Cmd]            │
│         └───────── immutable Model ────┴──▶ Isolated Effect Runner   │
└───────────────────────────────────────────────────────┬──────────────┘
                                                        │ REST JSON / Multipart / SSE
┌───────────────────────────────────────────────────────▼──────────────┐
│  Go 1.27 Backend (CGO_ENABLED=0 · MyGo Desktop + Headless Server)    │
│   • internal/primer3     (Primer3 2.6.1 C Pool · oligotm · ntthal)   │
│   • internal/assembly    (Gibson 50°C Overlaps · Golden Gate 4-nt)   │
│   • internal/multiplex   (N×N ntthal Cross-Dimer Matrix & Selector)  │
│   • internal/sanger      (Pure-Go ABIF .ab1 Parser + SNP/Indel Aln)  │
│   • internal/assays      (Exon-Exon Junction RT-qPCR · ARMS / KASP)  │
│   • internal/specificity (SeqKit amplicon + Pigeonhole-SIMD 3'-End)  │
│   • internal/genome      (Streaming .fai + GFF3 + CDS Splicing)      │
│   • internal/jobs        (Bounded Concurrency Pool + Panic Recovery) │
└──────────────────────────────────────────────────────────────────────┘
```
