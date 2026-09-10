# Packaging and Deployment

## Reproducible release gate

Run the consolidated gate before committing a version tag. It reuses the local
frontend install when available, verifies synced assets, builds native Primer3
extensions, runs backend/frontend checks, and validates wheel/sdist contents.

```bash
bash scripts/release-gate.sh
```

## Production Build

```bash
# 1. Build the canonical frontend bundle
(cd frontend && npm ci && npm run build)
node scripts/sync-web-assets.mjs

# 2. Build the companion Primer3 binaries and native extensions for this interpreter
make -C primer3/src/libprimer3 clean all
pip install .
python setup.py build_ext --inplace

# 3. Run (use loopback unless an authenticated reverse proxy is configured)
primer --host 127.0.0.1 --port 8000 --no-browser
```

## Desktop Application (PyInstaller)

```bash
# Prepare the Python build backend and pinned release tool
pip install --upgrade "setuptools>=84.0.0" "wheel>=0.48.0"
pip install "pyinstaller==6.22.1"
python scripts/prepare_tools.py

# Build Primer3 command-line binaries and native extensions from source
make -C primer3/src/libprimer3 clean all
python setup.py build_ext --inplace

# Build from the current backend spec
pyinstaller packaging/primer-backend.spec --clean --noconfirm
```

The release artifact is `dist/primer-backend/primer-backend`; run
`dist/primer-backend/primer-backend --help` as a smoke check before packaging.
The current spec intentionally fails if the companion Primer3 binaries have not
been built from source first.

Use the platform-native convenience script from the repository root:

```bash
bash scripts/build-portable.sh          # Linux x86_64
bash scripts/build-portable-macos.sh    # macOS x86_64 (or Intel/Rosetta Python)
scripts\build-portable-win.bat          # Windows x86_64; see packaging/README.md
```

Each script rebuilds native artifacts for its host, readiness-smokes the
portable backend, and writes a SHA-256 checksum beside the archive. The Windows
flow builds Primer3 command binaries under MSYS2 before invoking the batch
script with the MSVC Python toolchain.

> Run `npm ci`, `npm run lint`, and `npm run test:run` in a normal Node 20
> environment before publishing a frontend-containing artifact.

Or directly:
```bash
pyinstaller packaging/primer-backend.spec
```

The spec file (`packaging/primer-backend.spec`) includes:
- `primer3/web/` package (all submodules)
- `primer3/web_assets/` (built frontend)
- `primer3/src/libprimer3/primer3_config/` (thermodynamic parameters)
- `primer3_core` and companion binaries
- Cython extensions
- host-platform BLAST+ archive and optional staged tools under `bin/`
- Excludes pytest, tests, docs, node_modules, .slim, .agents

The current PyInstaller output is the `dist/primer-backend/` directory and
its `primer-backend` executable. `packaging/primer-backend.spec` is the sole
supported PyInstaller spec for this release.

## Wheel and source distribution gate

Use a clean build and verify both release carriers:

```bash
rm -rf build dist
python -m build
python scripts/verify-wheel.py "$(ls dist/*.whl)"
python scripts/verify-sdist.py "$(ls dist/*.tar.gz)"
```

The verifiers check the canonical hashed frontend bundle, native extensions,
license metadata, generated C sources, and exclusion of stale/compiled backup
files.

## Tauri desktop shell

Tauri is an HTTP-only shell: it starts the bundled FastAPI sidecar and injects
its loopback base URL; it does not expose a second Rust computation API. Run:

```bash
./scripts/build-tauri.sh
```

The Linux build additionally requires the system WebKit/GTK/D-Bus development
packages documented by [Tauri](https://v2.tauri.app/start/prerequisites/),
including `pkg-config`, `libdbus-1-dev`, GTK/WebKit development headers, and
`librsvg2-dev`. This environment does not provide those system libraries, so a
Linux Tauri bundle is intentionally **not claimed as verified here**.

## Docker

```bash
# Build image
docker build -t primer-workbench:3.7.2 .

# Run with docker compose
docker compose up -d

# Access at http://localhost:8000
```

The Dockerfile uses three stages:
1. **node-builder**: Builds frontend assets
2. **python-builder**: Prepares the Linux BLAST+ archive, installs Python deps, compiles C extensions, and builds libprimer3 from source
3. **runtime**: Minimal Python image with non-root user, mounted volume for data; exposes BLAST, Bowtie, and samtools through `/app/bin/`

## Docker Compose

```yaml
services:
  primer-web:
    build: .
    image: primer-workbench:3.7.2
    ports:
      - "127.0.0.1:8000:8000"
    volumes:
      - primer-data:/data/primer-data
    environment:
      - PRIMER_DATA_DIR=/data/primer-data
      - PRIMER_OPEN_BROWSER=false
    restart: unless-stopped
volumes:
  primer-data:
```

## CI/CD portable packages

`Quality baseline` is the PR and `main` quality gate. After a merge to `main`,
`Portable packages` builds Linux x86_64, Windows x86_64, and macOS x86_64
candidates as downloadable Actions artifacts. Each job caches/prepares its NCBI
BLAST+ archive. A `v*` tag runs the same matrix and publishes all three archives
plus their SHA-256 files in a single GitHub Release job. Manual dispatch uploads artifacts only; it never
mutates a Release. See [CI/CD operations](ci-cd.md).

## Version Information

- Version defined in `pyproject.toml` and `primer3/web/app.py`
- Exposed via `/api/v1/engine` endpoint
- Included in OpenAPI spec `info.version`

## Local-only security boundary

The supplied Compose file is deliberately published only on `127.0.0.1`. This
application does not include accounts, authorization, or rate limiting. Do not
expose it publicly without an authenticated TLS reverse proxy and platform
request limits. See `SECURITY.md` and `release-readiness.md`.
