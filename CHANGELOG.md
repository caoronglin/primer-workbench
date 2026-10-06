# Changelog

## [3.9.0] - 2026-10-05

### Added

- **Codon and synthesis optimisation** (`#/synthesis`, `POST /api/v1/synthesis/optimize`). Takes a protein (back-translated, requires a seed) or a CDS (codons rewritten), and applies a declarative constraint set: translation preservation, selected-enzyme avoidance, a homopolymer length limit, and caller-supplied patterns. Runs as a job with four reported stages, because a long CDS under a homopolymer limit takes tens of seconds and a synchronous request would hold a worker with no way to cancel.
- **The synthesis result is re-checked by code that never ran the optimiser.** The product is re-translated with Biopython, its enzyme sites are found again with `Bio.Restriction`, its homopolymer runs are counted again, and protein identity is recomputed. A solver that reports its own constraints satisfied is not evidence, and the tests inject a solver that lies to prove the re-check catches it.
- Objective scores are published with what they are not. `objective_score_raw` is DnaChisel's `CodonOptimize` value with a note that it is neither a CAI nor an expression probability; `mean_codon_usage_frequency` is the un-normalised table frequency, not the CAI. The codon table is pinned into every report by SHA256. `MaximizeCAI` is deliberately unused.
- **Virtual digestion and a cloning check page** (`#/cloning`, `GET /api/v1/cloning/enzymes`, `POST /api/v1/cloning/digest`). Simulates restriction digestion in memory for a selected enzyme set and reports recognition sites, both strand cuts and fragment lengths. Every enzyme carries a capability verdict, so the UI cannot imply a confirmed digest for a library enzyme whose geometry was never verified. Optional `cloning` extra (Biopython); without it the endpoint reports `available: false` with the import error rather than an empty-but-successful result.
- **Outward amplification geometry for circular templates** (`POST /api/v1/cloning/outward-design`). A deletion on a circle is turned into the retained backbone with an explicit rotation origin, and coordinates are mapped back through `map_to_original`, splitting into two segments when a feature wraps the origin. The left and right primer binding sites use different `COORDS` conventions (5' end vs 3' end), and both are converted through named boundary functions.
  - **This endpoint is not production-ready and has no UI entry.** Primer3's position constraint is unusable in this build: the vendored bindings reject `SEQUENCE_PRIMER_PAIR_OK_REGION_LIST` with `Illegal ... value: 0,70 ; 470,70`, and the unprefixed `PRIMER_PAIR_OK_REGION_LIST` is accepted but silently inert — three different constraints and no constraint all return the same pair on a 540 bp backbone. Rather than reconstruct a constrained design by post-filtering candidates, the response carries `position_constraint_enforced: false` with the measurement. The geometry is unit-tested and ablation-verified; the design is not. See `docs/optimization/outward-amplification-p4-verification.md`.

### Fixed

- Deleting a genome that a background job still holds open is now rejected with `409 resource_busy` instead of pulling the file out from under the running job.
- The genome feature window and the reference track are now bound to one annotation snapshot. A type filter no longer re-reads features on its own schedule, so a filter and the track it filters cannot disagree about which revision they are looking at.

## [3.8.5] - 2026-09-25

### Changed

- The sidebar now starts collapsed (icon-only rail) instead of expanded. The preference key moved from `primer3-sidebar-collapsed-v1` to `-v2`, so browsers that stored the previous expanded default pick up the new one; an explicit expand/collapse toggle is still remembered afterwards.
- **Every dropdown in the app is now the same component.** The shared `Select` keeps its native call-site shape (`value` + `onChange({ target })` + `<option>` children) but renders the app's own listbox, so the primer-design page's picker style is shared by the batch, specificity, quality-review, thermo, job-history and methylation pages. This also fixes the visible defect on other pages where a long option label was hard-clipped mid-character by the browser's native select (the shared trigger truncates with an ellipsis). The dropdown contract (`selectTriggerClass`, `DROPDOWN_PANEL_CLASS`, `dropdownItemClass`) moved to `components/ui/dropdown.js` so `Select` and `SearchableSelect` share one implementation without a circular import, and `data-*` attributes are forwarded to the trigger.
- The four `{...register(...)}` dropdown call sites became `Controller`-driven. A non-native control cannot re-render from form state, so presets or programmatic updates would have left the trigger showing the first option.

### Fixed

- Keyboard navigation in the shared dropdown. Replacing the native `<select>` had left the custom listbox with open-on-keypress only: ArrowDown/ArrowUp re-opened the menu instead of walking the options, and Enter could not select. The listbox now tracks an active option with `aria-activedescendant`; ArrowDown/ArrowUp (plus Home/End) move it, Enter/Space select it, Escape closes and returns focus to the trigger, and the options stay out of the tab order so Tab moves on. The search field drives the same navigation while filtering, the active row is highlighted, and it is scrolled into view when it walks past the visible rows.

## [3.8.4] - 2026-09-25

### Changed

- The genome-context map now draws **every** candidate as its own primer row instead of only the selected one: the selected candidate keeps the primary highlight and the others render muted. Each row is clickable (with a transparent full-row hit area, since the primer marks are thin lines) and selects that candidate, so the map is now the candidate overview. The two-line candidate summary list below the map was removed; the design-results panel keeps its candidate list (option B of the 3.8.3 review).

## [3.8.3] - 2026-09-25

### Changed

- Design-result candidate cards are compact by default: only the template non-specificity evidence (rate / count / forward / reverse) and the key thermodynamics (per-primer Tm, hairpin and homodimer ΔG; heterodimer ΔG, Tm difference, 3′ end stability, Compl any/end) stay visible. The primer sequences and coordinates, the validation audit and the engine (BLAST/Bowtie) hit details moved behind the expand toggle, which now reads “更多详情 / More details” instead of “热力学详情”. No candidate auto-expands any more, so `primerPairNeedsAttention` and its attention-risk heuristic were removed.
- Pinned the dropdown font size in the shared `.select-control` rule. Form controls inherit `font-size` from their wrapper (the unlayered `select, input { font-size: inherit }` outranks Tailwind's layered utilities), so the genome-context “图谱窗口” dropdown inside a `text-[10px]` label rendered at 10px while the rest rendered at 16px. Every dropdown — native `select` and the searchable combobox — now measures 40px high with the same 15px font, padding, border, radius and chevron.

### Fixed

- Truncated specificity evidence now yields a verdict when it already proves non-specificity. Previously any truncated hit list forced `not_screened`, so a primer that hit the 100-site screening cap sat at “待特异性验证 / pending specificity verification” forever even though 100 binding sites plainly disprove specificity. The score is an upper bound under truncation, so: if that bound is already a hard fail the candidate is rejected with the new reason `blast_truncated_non_specific`; if the bound could still be specific, the candidate stays `not_screened` as before (truncated evidence still never passes).
- Translated the BLAST hard-fail reasons that were leaking as snake_case into the validation audit: `blast_no_valid_amplicon`, `blast_specificity_below_45` and the new `blast_truncated_non_specific`.

## [3.8.2] - 2026-09-25

### Changed

- Renamed the product to **D509引物设计平台** (D509 Primer Design Platform) across the app chrome: browser tab title, sidebar brand and footer, header title, version chips, the bundled static guide, the CLI startup banner and the OpenAPI title. Internal identifiers (package name `primer-web`, the `service: primer-web` health field, the Primer3/Bowtie/BLAST engine names) are unchanged.
- Unified every dropdown on a single visual contract. The per-call-site `density` variants (`sm` h-9, `compact` h-8) were removed from `Select`, `SearchableSelect`, the shared trigger/panel/item helpers and all call sites, so native selects, the searchable combobox and menu popovers now share one height, padding, font, border, radius, hover/focus ring and chevron. The adjacent numeric inputs on the quality-review rows were aligned to the same control height.
- The genome-context panel's gene section (“邻近基因与其他转录本”) is now expanded by default instead of collapsed, and its gene list is paged (20 per page, “加载更多基因”) so the default-open panel does not render hundreds of rows at once.

### Fixed

- Fixed the misleading specificity warning `特异性报告数量（30）与候选数量（3）不一致`. The backend screens a larger `screening_candidates` pool than the pairs it returns, so `report_count > candidate_count` is normal and no longer raises a warning. Missing evidence is now reported per candidate: only a *returned* candidate without a report produces a warning, which carries `matched_count`, `missing_count`, `extra_report_count` and the affected `unmatched_pair_ids`, and the affected candidates stay `not_screened`.

## [3.8.1] - 2026-09-25

### Added

- Added the experimental methylation primer design entry back into the sidebar, inside a collapsed "历史记录" (History) section instead of the primary navigation. The `#/methylation` hash route and the legacy `#/methylation-design` bookmark keep working, and the section auto-opens when the archived view is active.
- Added `tests/test_methylation_design.py` (22 tests): bisulfite conversion, CpG island prediction, target planning, BSP no-CpG rule, MSP M/U matching, the flagged-relaxed-fallback contract, and the API contract (experimental flag, MethPrimer citation, honest `no_primers` status). The methylation workflow previously had no backend test coverage at all.

### Fixed

- (carried from 3.8.0) Fixed typed design regions (`excluded_regions` / `target_regions`) being flattened into a form the Primer3 bindings reject, which made any excluded region abort design with an opaque "No primers found".

### Known limitations

- The experimental MSP path designs methylated and unmethylated candidates independently, so a strict M/U pair (identical CpG coordinates within the Tm limit) is not guaranteed; the API then reports `no_primers` with an explicit warning instead of inventing pairs.
- Bisulfite-converted low-complexity templates can make the underlying Primer3 search slow (a synthetic 800 bp repeat took over 100 s in one local probe). The synchronous methylation endpoint has no per-request time budget; treat very large or highly repetitive inputs with care.

## [3.8.0] - 2026-09-25

### Added

- Added `docs/repository-cleanup.md` describing the cleanup scope and the deliberately retained items.
- Added 4 MiB default chunk size for genome uploads with server-side received-byte accounting, so a browser cancel or a dropped connection cleans up staged chunks instead of leaving them behind ([验证记录](docs/optimization/2026-09-25-upload-index-readability.md)).
- Added FASTA indexing pre-staging of the BLAST database: the BLAST index is prepared once after indexing instead of on the first specificity check; the Bowtie whole-genome index remains a separate, on-demand step. Design and API automatic verification now request BLAST only by default (`bowtie_enabled` defaults to `false`; Bowtie evidence stays available as an independent, non-scoring signal).
- Added `docs/optimization/2026-09-25-workspace-revalidation.md`: the second-round plan §10 workspace revalidation — isolated-checkout and merged-worktree gates, real-engine B1/gapped benchmarks, browser acceptance, and in-process CORS/413/SSE/retention checks.

### Changed

- Specificity scoring is now driven solely by the whole-genome BLAST report. Bowtie 1 results and in-template scans remain visible as evidence but no longer lower the specificity score, the validation status, or candidate eligibility; a missing, failed, incomplete or truncated BLAST report stays `not_screened` instead of being inferred from the other engine ([2026-09-24 记录](docs/optimization/2026-09-24-blast-only-specificity-scoring.md)).
- Raised body and small-text sizes and line heights on the design, template-library, and job-history pages for readability.
- Changed the default web listen address from `0.0.0.0` to `127.0.0.1` in both the CLI `--host` flag and `Settings.web_host`. The application is local-first, single-user and unauthenticated, as documented in `README.md` and `SECURITY.md`, so the previous default exposed genome data and the API on every interface. `--host 0.0.0.0` and `PRIMER_WEB_HOST` still override it, and the Docker image keeps binding `0.0.0.0` explicitly.
- Made the design endpoint response payload proportional to the requested pair count: the bulky positional Primer3 candidate pool (`PRIMER_LEFT_n` / `PRIMER_RIGHT_n` / `PRIMER_PAIR_n`) is no longer serialised by default, while `*_NUM_RETURNED` / `*_EXPLAIN` summaries stay intact. The complete dump remains available via `include_raw_result: true`, and the structured `pairs` / `screening_candidates` payloads are unchanged.
- Memoised the per-primer and per-pair thermodynamic reports for the lifetime of a single design request. A 500-pair candidate pool resolves to a few dozen distinct primers, so hairpin / homodimer / heterodimer / end-stability results are computed once per distinct sequence instead of once per candidate pair.
- Moved the release icon sources (`primer-workbench-1024.png`, `.ico`, `.icns`) from the deleted `src-tauri/icons/` into `packaging/icons/` and repointed the portable packaging scripts.

### Fixed

- Fixed typed design regions being serialized in a form the Primer3 bindings reject. `SEQUENCE_EXCLUDED_REGION` is an appendable Boulder-IO tag, so the previously flattened `[start, length]` list was re-emitted as two single-value tags and libprimer3 refused it, which made any excluded region in the design form abort primer design and surface as an opaque "No primers found". Excluded and target regions are now sent as nested `[start, length]` pairs (single or multiple), and multiple included regions fail fast with an explicit validation error instead of an engine error. No Tm model, 3′ rule, or scoring constant was touched; see `tests/test_design_region_serialization.py`.
- Fixed the cloud-dev (`云原生开发`) preview startup probing the backend with `curl`, which the preview image does not ship (build `cnb-578-1k29q9kq8`). `python:3.14-slim` provides neither `curl` nor `wget`, so the `curl -sf /api/v1/ready` readiness loop **always** failed. The backend had already logged `Application startup complete` / `Uvicorn running on 0.0.0.0:8686`, yet the script waited out its full 120 s timeout, reported `Backend did not become ready in time`, and exited non-zero — failing `stages` and leaving the preview page unreachable. Probing now uses the virtualenv interpreter's stdlib `urllib` (no extra dependency); the loop also fails fast as soon as the backend process exits **and** no instance answers `/api/v1/health`, instead of idling until timeout. The timeout is now configurable via `PRIMER_PREVIEW_READY_TIMEOUT`.
- Made `scripts/cloud-dev-start.sh` POSIX-shell clean. Stages scripts run under `/bin/sh`, which is `dash` in the preview image, where bash-only syntax aborts immediately: `${PROXY_URI//\{\{port\}\}/$PORT}` reports `sh: 1: Bad substitution` (exit code 2) and `[[ ... ]]` reports `sh: [[: not found`. The preview URL is now assembled with `sed` and conditions use `[ ]`. Note that `dash -n` only catches syntax errors, not the runtime `Bad substitution`, so the regression test executes the URL-building snippet rather than merely parsing it.
- Reworked the cloud-dev (`云原生开发`) pipeline so the preview no longer depends on the platform-managed Python interpreter (build `cnb-hv7-1k28e092r-001`). The previous fix tried to `pip install -r requirements.txt` from the launch script, but the interpreter `options.launch` runs under is managed by **uv** and carries an `EXTERNALLY-MANAGED` marker, so every install aborted with `error: externally-managed-environment` (PEP 668) and the pipeline failed at `Prepare` with `Preview launch script execution failed` / `准备开发环境` skipped. Concretely:
  - `.cnb.yml` now declares `docker: image: python:3.14-slim` for the cloud-dev event, so the `stages` workspace (which carries `.venv`) is actually synced to the container that runs `launch`. Without an explicit `docker` block CNB only syncs the workspace for Docker jobs, which is what produced the "install in container A, start the service in container B" mismatch.
  - Dependencies are installed once, into a workspace virtualenv, by `scripts/cloud-dev-setup.sh`; `--break-system-packages` is deliberately not used.
  - `scripts/cloud-dev-env.sh` (new) resolves and repairs the interpreter: it materialises `.venv/bin/python-venv` because the platform de-references and rewrites the `python` / `python3` symlinks that `python -m venv` creates (they can also form a cycle with `python3.x -> python3`, defeating any "follow the symlinks" probe), and records the path in `.venv/cloud-dev-python`.
  - `scripts/cloud-dev-start.sh` now activates that virtualenv instead of falling back to `python3 -m uvicorn`, and `scripts/cloud-dev-launch.sh` (new) is the `options.launch` entry point.
  - `scripts/cloud-dev-diagnose.sh` (new) is wired to `failStages` so a failed `stages` prints the preview log, the interpreter/dependency status and the known causes instead of a bare exit code.
- Fixed the cloud-dev (`云原生开发`) preview failing at the `Prepare` stage with `Preview launch script execution failed` (build `cnb-74o-1k28dipun-001`). The `launch` command runs *before* `stages`, so a missing backend dependency aborted the whole pipeline and skipped `准备开发环境` entirely — the platform log only showed `/usr/local/bin/python3: No module named uvicorn`. `scripts/cloud-dev-start.sh` now self-checks `import uvicorn` before starting and installs `requirements.txt` in place when it is missing, and its failure paths print the backend log plus an actionable hint instead of a bare non-zero exit. `scripts/cloud-dev-setup.sh` now asserts `uvicorn` / `fastapi` / `pydantic` are importable after `pip install -e ".[dev]"`, and only warns when the optional frontend bundle fails.
- Declared `pyyaml` in the `[dev]` optional dependencies and in `requirements.txt`. `tests/test_packaging.py` imports `yaml` to parse `.cnb.yml` but the distribution was never declared, so the gate passed on developer machines (which happen to have it) and failed in slim images. A new regression test now ensures every third-party module imported by the test suite is provided by `[dev]` or the runtime dependencies.
- Restored the cloud-dev (`云原生开发`) only-preview pipeline in `.cnb.yml`: the `$: vscode:` event (with the mandatory `vscode` service, `onlyPreview: true` and the `scripts/cloud-dev-start.sh` launch command) had been dropped, so the button fell back to the platform default WebIDE instead of opening the workbench preview. `scripts/cloud-dev-setup.sh` and `scripts/cloud-dev-start.sh` are now actually wired up.
- Clarified that only-preview mode does not support proxying, so `scripts/cloud-dev-start.sh` no longer treats `CNB_VSCODE_PROXY_URI` as the only access address and prints a local fallback plus the platform-managed preview entry.
- Skipped redundant `ThermoAnalysis.set_thermo_args` calls in the bindings runner when the resolved conditions are identical to the previously applied set. The single-primer Tm keeps its exact nearest-neighbour window; only the internal structure search uses the bounded 30 nt window.

### Removed

- Removed the unused optional Rust acceleration layer. `primer3/_rust.py` was the only bridge and no business code ever imported it, so the acceleration never actually took effect; `src-tauri/` had no CI build task and was not a release carrier. Deleted `crates/` (`primer-core` / `primer-py`), `src-tauri/`, the root `Cargo.toml`/`Cargo.lock`, the bridge and guard scripts (`primer3/_rust.py`, `scripts/check-rust-modules.py`, `scripts/build-tauri.sh`, `scripts/generate-icns.py`), and the Rust-only docs.
- Dropped the Rust/Tauri gates and toolchain steps from `.cnb.yml` and the GitHub workflows, and removed the `rust` job from the aggregate quality gate.
- Removed the stray `generated-image.png` from the repository root (a mis-tracked, `.gitignore`d build artifact only ever copied into the portable bundle with `|| true`), along with its ignore rule and the no-op copy step in `scripts/build-portable.sh`.
- Removed the Rust / Tauri entries from `.gitignore`, `packaging/primer-backend.spec` and the packaging docs.

## [3.7.2] - 2026-09-10

### Added

- Rebuilt the genome context panel as a merged gene-structure preview: the gene range, the selected transcript, exons and exon-internal CDS/5′UTR/3′UTR segments now share one coordinate row per gene, non-overlapping genes reuse rows, and the current candidate's F/R primers and amplicon are drawn on the same axis below the structure. The duplicate secondary primer-position map was removed.
- Added an always-visible two-line candidate summary under the map. Line one carries rank, product length, F/R Tm and status; line two carries factual specificity evidence (off-target product count, single-primer extra hits, failed/unavailable engines, truncation, not-screened) and never converts missing evidence into a clean pass. Evidence details sit behind an explicit expand/collapse control that is independent from selecting the candidate.
- Added shared primer geometry (`primerViewModel.js`), gene-structure layout (`geneStructure.js`) and screening-summary (`screeningSummary.js`) modules with unit and component coverage for amplicon geometry, row packing, exon segmentation and screening states.
- Added backend coverage for annotation parsing, half-open/1-based coordinate contracts, feature-cache accounting, repeat-annotation upload and bounded chunked upload.

### Changed

- Unified every dropdown behind one visual contract: the native `Select`, the searchable reference/chromosome selector and the results export menu now share the same trigger, panel, item, hover and disabled treatment, including the theme-aware chevron.
- Candidate selection is now decided by a pure reducer: a new run initializes the first candidate explicitly, re-ranking keeps the stable `pair_id`, and a missing ID clears the selection with an explicit "candidate unavailable" notice instead of silently falling back to the first item.
- Reduced shipped JavaScript by removing unused translation entries and consolidating dropdown/class handling.

### Fixed

- Fixed non-finite view domains and Infinity/NaN SVG coordinates when a candidate has no valid endpoints, and made geometric amplicon length always equal `end - start`; a 1 bp disagreement with the reported product size is surfaced as a length conflict instead of being tolerated.
- Fixed the merged preview silently dropping transcripts, CDS or UTR records that had no parent gene record, and fixed a crash when opening the repeat track.
- Fixed feature-detail clicks bubbling to the parent blank-area handler, so opening a gene/mRNA/repeat detail no longer closes it in the same click; Esc and the close button restore focus to the originating control.
- Made repeat-track queries truly on-demand: detailed repeat data is only requested while the track or the repeat list is open, while the risk summary reports "not loaded" instead of "no repeats".
- Paginated the nearby-gene/transcript list over every transcript record in the window (20 per page) instead of silently showing only the first transcript per gene.
- Reworked the feature cache so value, generation and byte-accounting tables are invalidated together under one lock; oversized entries are returned read-through without becoming resident.
- Calibrated the annotation-performance benchmark so Python allocation peaks, process RSS, first deserialization and service cache hits are reported as separate, correctly labelled measurements, and restored a real Bowtie 1.3.1 engine gate for the B1 off-target benchmark.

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
