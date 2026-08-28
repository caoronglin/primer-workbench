# Changelog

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
