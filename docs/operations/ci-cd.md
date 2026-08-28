# CI/CD operations

## Workflow boundaries

| Event | Workflow | Required outcome | Published result |
|---|---|---|---|
| Pull request targeting `main` | `Quality baseline` | `backend`, `frontend`, `rust`, `wheel`, and aggregate `PR quality gate` pass | None |
| Push to `main` after merge | `Quality baseline` + `Portable packages` | Quality gate and three native portable builds pass | Build verification only; no long-lived candidate artifacts |
| Push tag matching `v*` | `Portable packages` | Verification gate and all native BLAST-supported packages pass | One GitHub Release with all archives and `.sha256` files |
| Manual dispatch | `Portable packages` | Verification gate and selected-ref packages pass | Downloadable Actions artifacts only; no Release mutation |

## Portable package matrix

| Artifact | Runner | Build entry point |
|---|---|---|
| `primer-workbench-linux-x86_64.tar.gz` | `ubuntu-22.04` | `scripts/build-portable.sh` |
| `primer-workbench-windows-x86_64.zip` | `windows-2022` | MSYS2 builds Primer3 `.exe` companions; `scripts/build-portable-win.bat` builds MSVC `.pyd` modules and PyInstaller carrier |
| `primer-workbench-macos-x86_64.tar.gz` | `macos-15-intel` | `scripts/build-portable-macos.sh` (prepares `bin/blast/`) |

Each carrier first validates or downloads its host-platform BLAST+ archive into `bin/blast/`, is built on its target platform, readiness-smoked through
`/api/v1/ready`, and accompanied by a SHA-256 file. Tag jobs upload their two
verified files directly to the draft GitHub Release; the final release job checks
for all six assets before publishing. Manual dispatches retain the optional
Actions-artifact upload path for candidate inspection.

## Maintainer controls

- Keep **PR quality gate** as the stable branch-protection check for `main`.
- Do not grant write permissions to PR workflows. The package release job alone
  receives `contents: write`, and only for a `push` of a `v*` tag.
- Use an annotated semantic-version tag only after candidate artifacts and PR
  checks have passed.
- Treat generated workflow artifacts as candidates; distribute only artifacts
  attached to the matching GitHub Release with its checksum file.
