# Changelog

## [3.6.0] - 2026-08-29

### Added

- Restored **任务历史 / Job History** as a first-class sidebar destination, with responsive summary cards, bilingual labels, duration/progress context, accessible detail disclosure, copy controls, and on-demand raw-data inspection.
- Added compact job-history projections: list responses now carry only identity, lifecycle, progress, bounded result summary, and storage metadata; full records remain available from the per-job detail endpoint.
- Added compressed immutable result sidecars for oversized terminal job results. Progress updates now rewrite only the small mutable envelope, while detail retrieval and batch export continue to hydrate the full result transparently.
- Activated safe terminal-history retention (`PRIMER_JOB_TTL_HOURS`, default 168 hours) and a configurable retained-record cap. Active/recoverable records are never pruned.
- Added 3.6.0 release metadata across Python, frontend, Rust, Tauri, API/OpenAPI, packaging, and static guide surfaces.
- Added a reproducible B1 synthetic off-target benchmark and regression coverage for missing specificity evidence, stable `pair_id` report association, and auditable hard-fail evidence.
- Added explicit Bowtie/BLAST truncation diagnostics, multi-HSP and mismatch/gap controls, plus 3′-end hybridization-risk evidence that remains explicitly uncalibrated.
- Added genome-input and annotation safeguards: duplicate FASTA identifiers are rejected, GFF feature identities carry stable coordinate context while retaining legacy IDs, promoter extraction reports boundary clamping, and transcript selection returns its selected transcript identifier.
- Added FLIP candidate-list reorder transitions, visible status/progress/loading feedback, and reduced-motion fallbacks without adding an animation library.

### Changed

- Moved the persistent in-app guide from the footer to a dedicated header strip and expanded the Chinese/English operational guidance for evidence states, chemistry thresholds, and large-genome indexing.
- Increased the baseline interface reading weight slightly for improved scientific-workbench legibility.
- Reworked light/dark semantic color tokens, status surfaces, select chevrons, and navigation metadata for stronger text contrast and clearer focus/overlay states.
- **Breaking behavior:** changed the thermodynamic default dNTP concentration from 0.6 mM to 0.25 mM. Set `PRIMER_LEGACY_DNTP=1` to preserve the prior default during the compatibility period.
- Changed optional whole-genome specificity defaults to search up to 2 mismatches and 1 gap, report multiple HSPs, and use a configurable 2,000 bp default maximum amplicon length.
- Changed candidate ranking to use stable report association, conservative cross-engine specificity merging, explicit missing-evidence handling, and visible ranking/status transitions.
- Improved genome sequence indexing and region access by detecting inconsistent FASTA wrapping, preserving sequence case for optional soft masking, and separating public out-of-range errors from internal clamping.

### Fixed

- Prevented the history list from serializing and transferring unrestricted result or metadata blobs for every record.
- Aligned the job schema and filters with emitted `primer_design`, `genome_scan_cds`, annotation, and reference-install task types.
- Added directory-scoped interprocess locks and start-identity owner markers for temporary Bowtie index builds, so concurrent workers serialize construction/publication and later recovery reclaims only explicitly abandoned work without touching legacy/unverified directories.
- Made the finite Bowtie index-build timeout configurable with `PRIMER_BOWTIE_BUILD_TIMEOUT_SECONDS` (default 14,400 seconds) and report an actionable timeout error for expected large references.
- Added bounded `PRIMER_BOWTIE_BUILD_THREADS` (default 4) so a single, serialized Bowtie index builder can use supported intra-builder parallelism without changing completed-index search behavior; it applies only to new or deliberately rebuilt indexes, while published indexes remain reusable.
- Prevented candidates without specificity evidence from being treated as medium-confidence or included in `pass`; they remain `not_screened`.
- Fixed specificity hard-fail handling so multiple predicted products, off-target-only Bowtie results, and high-risk evidence cannot be outweighed by unrelated validation components.
- Fixed BLAST/Bowtie report-key mismatches, incomplete multiple-hit reporting, amplicon pairing boundaries/order, and truncation visibility that could otherwise distort candidate ranking.
- Fixed promoter-coordinate handling after boundary clamping and clarified ambiguous transcript selection behavior in genome annotation workflows.

## [3.4.9] - 2026-08-28

### Added

- Added Bowtie 1 and local NCBI BLAST+ specificity scoring for both primers, with background execution and combined candidate ranking.
- Added the IGV-style 10 KB gene-context view with connected transcript structures, 5′UTR/3′UTR/CDS tracks, exact genomic coordinates, and SVG export.
- Added indexed-genome metadata, configurable sequence coordinates, inclusive target intervals, and collapsible region guidance.
- Added bounded, resource-aware job scheduling with CPU, I/O, and external-tool lanes, queue metrics, cancellation-safe persistence, and interrupted-job recovery.
- Added cross-platform tool staging and portable release packaging checks for Linux, Windows, and macOS.

### Changed

- Updated the Workbench, Python package, Rust shell, frontend, Docker examples, and documentation to version 3.4.9.
- Kept BLAST and Bowtie work silent in the background so candidates are reranked only after verification completes.

## [3.0.1] - 2026-08-26

- Align the Workbench release metadata, Python 3.14 runtime, and bundled primer3-py 2.3.0 API.
- Add reference-genome sequence extraction to methylation design.
- Center confirmation dialogs, cache hashed web assets immutably, and keep static reference queries warm.
- Scope CDS annotations to the selected chromosome and region.
- Added a build-time static usage guide and moved Guide and Job History links into the footer.
- Added a durable IndexedDB sequence cache and a global sequence uploader available on every page.
- Renamed and repositioned Genome Workspace as the fourth Template Library navigation item.
- Added local NCBI BLAST+ 2.17.0+ resolution, lazy extraction, database caching, and Primer-BLAST-style pair reports.
- Refined typography, emphasis colors, native select styling, and concise engine-version footer metadata.


All notable changes to Primer3 Workbench are documented here.

## [Unreleased]

### CI/CD
- Added platform-native portable-package automation for Linux x86_64, Windows
  x86_64, macOS x86_64, and macOS arm64.
- Added PR quality gates, post-merge candidate artifacts, checksum verification,
  and a tag-only release aggregation job.

## [2.3.0] - 2026-08-26

### Added
- Added the experimental MethPrimer-inspired BSP/MSP methylation workflow.
- Added parity controls for batch design, local specificity screening, styled validation dialogs, and aligned primer-position maps.
- Added GFF annotation-format metadata so reference-template coordinates render correctly in design results.

### Packaging
- Raised the tested Python and frontend dependency baselines and pinned standalone runtime requirements.
- Reused the tested PyInstaller version when available and added health, readiness, engine, and design smoke gates to portable builds.
- Added source-distribution coverage for reference data and frontend fonts.

## [2.0.0] - 2026-08-23

### Added
- Modular FastAPI API, React workbench UI, Docker deployment, PyInstaller
  portable packaging, and optional Tauri/Rust integration scaffolding.
- Reproducible release gates for backend, frontend, wheel/sdist, and Rust
  sources in GitHub Actions.
- A source-distribution manifest and release artifact verifiers.

### Security
- Applied the same strict `PrimerDesignRequest` validation to legacy
  `POST /api/design` as to `/api/v1/design`; file/path/library parameters and
  raw region overrides no longer reach Primer3 through the compatibility route.
- Limited a single primer-design template to 1,000,000 characters.
- Documented that this is a local-first application: public or shared-network
  deployments require an authenticated reverse proxy, TLS, and rate limiting.

### Fixed
- Removed unused genome-workspace state that prevented the frontend ESLint gate
  from passing.
- Release scripts now build Primer3 command-line binaries from source before
  PyInstaller packaging.
