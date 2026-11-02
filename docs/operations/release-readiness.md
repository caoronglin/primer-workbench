# Release readiness — current main (2026-10-09 audit)

## Scope

The current release pipeline supports local, single-user use through the
Python CLI, a loopback-bound Docker Compose service, and platform-native
portable artifacts built by GitHub Actions for Linux x86_64, Windows x86_64,
macOS x86_64. It does not claim support for public,
multi-tenant, clinical, or diagnostic deployment.

> The currently configured portable workflow uses the cross-platform matrix and publishes Linux, Windows, and
> macOS artifacts only after every native matrix job and checksum succeeds.

## Required release gate

Run the following from a clean checkout before creating a release tag:

```bash
python -m pip install --upgrade "setuptools>=84.0.0" "wheel>=0.48.0"
python scripts/prepare_tools.py
python -m pip install -e ".[dev]"
python -m pytest tests/ -q
(cd frontend && pnpm install --frozen-lockfile && pnpm run lint && pnpm run test:run --pool=threads --maxWorkers=1 && pnpm run build)
node scripts/sync-web-assets.mjs
python -m build
python scripts/verify-wheel.py "$(find dist -maxdepth 1 -name '*.whl' -print -quit)"
python scripts/verify-sdist.py "$(find dist -maxdepth 1 -name '*.tar.gz' -print -quit)"
```

For portable releases, run the platform-native script on its target host:

```bash
bash scripts/build-portable.sh          # Linux x86_64
bash scripts/build-portable-macos.sh    # macOS x86_64 (or Intel/Rosetta Python)
scripts\build-portable-win.bat          # Windows x86_64
```

The Linux workflow targets Ubuntu 22.04. A locally built binary inherits the
OS/architecture and libc requirement of its build host; do not claim broader
compatibility without testing that target.

## CI/CD flow

- **Pull request to `main`**: `Quality baseline` runs backend, frontend,
  and wheel/sdist gates, then reports the stable **PR quality gate** check.
- **Push to `main` after merge**: the same quality checks run, followed by a
  three-platform `Portable packages` build verification. Pushes to `main` do not
  retain long-lived candidate artifacts.
- **Push a `v*` tag**: the verification gate and all three portable jobs must
  pass; a draft release is created first, each platform uploads its archive and
  SHA-256 file directly, and the final job verifies all six assets before
  publishing the GitHub Release.
- **Manual dispatch**: use **Portable packages** from the Actions tab to build
  a selected ref. It uploads optional candidate artifacts but never mutates a
  GitHub Release.

See [CI/CD operations](ci-cd.md) for runner, artifact, and release details.

## Publish checklist

1. Ensure `main` is clean and all release inputs are committed.
2. Run the release gate above and retain its logs.
3. Create an annotated `vX.Y.Z` tag matching `pyproject.toml` from a reviewed main commit.
4. Push `main` and the tag. The tag workflow builds, smoke-tests, checksums,
   and attaches Linux, Windows, and macOS portable artifacts to the GitHub
   Release.
5. Record the artifact SHA-256 from the release assets.

## Operations

- Compose defaults to a loopback-only host mapping. Keep it that way unless an
  authenticated TLS reverse proxy is in place.
- Back up the Docker volume or `PRIMER_DATA_DIR` before upgrades. There is no
  automatic migration/rollback facility in the current implementation.
- `/api/v1/health` is liveness; `/api/v1/ready` is the container readiness
  probe. Monitor both plus process/container restart counts in the surrounding
  platform.


> Version note (2026-10-09): this branch proposes `3.9.0`. The last verified public binaries before this request were `v3.8.3`; `v3.9.0` becomes published only if the annotated tag release pipeline finishes with all six assets and a non-draft GitHub Release.

New tag safeguard: the release workflow refuses a tag that differs from `pyproject.toml`, is not annotated, points outside of `main`, or no longer matches the triggering commit. A complete tag release also requires the same Ruff/version/B1/pytest/frontend asset gates used by PRs. See [CI/CD operations](ci-cd.md).


## One-time main-branch release intent

When an explicit version upgrade is reviewed, commit `.github/release-intent.json` as `{"version": "3.9.0"}` along with all synchronized version sources. The portable workflow runs after merge to main and checks versions, science benchmarks, frontend, Docker and native package matrix before publishing. It rejects a stale main head; the release-write job creates an **annotated** tag only when the matching tag is absent, and the release remains draft until all Linux/Windows/macOS archives and SHA-256 files exist. The same intent cannot publish twice: future main builds skip tag creation when that tag already exists. Do not declare publication before verifying the GitHub Release page is public with all six assets.
