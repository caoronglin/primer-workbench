# Changelog

All notable changes to Primer3 Workbench are documented here.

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
