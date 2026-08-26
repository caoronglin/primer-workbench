# Packaging / Distribution

Primer3 Workbench supports several distribution modes. All produce a self-contained
artifact that end users can run without installing Python, Node, or system deps.

## Table of packages

| Artifact | Target users | File | Produced by |
|---|---|---|---|
| **Portable folder (Linux)** | Linux x86_64 local users | `primer-workbench-linux-x86_64.tar.gz` | GitHub tag workflow / `scripts/build-portable.sh` |
| **Portable folder (macOS)** | Apple Silicon or Intel local users | `primer-workbench-macos-{arm64,x86_64}.tar.gz` | GitHub Actions / `scripts/build-portable-macos.sh` |
| **Portable folder (Windows)** | Windows x86_64 local users | `primer-workbench-windows-x86_64.zip` | GitHub Actions / `scripts/build-portable-win.bat` |
| **Tauri shell** | Not a release carrier | — | Source scaffolding; validate on target OS before publishing |
| **Docker image** | Local host or protected deployment | `primer-workbench:3.0.1` | `docker build -t primer-workbench:3.0.1 .` |

## Windows portable build

Build the Windows package **on Windows x64**, from an **x64 Native Tools Command
Prompt for Visual Studio**. The build host needs Python 3.14+, Node.js 20+,
the Visual Studio C++ workload, and GNU `make` on `PATH` (for example,
`choco install make`).

```bat
scripts\build-portable-win.bat
```

Before running the batch script locally, use an MSYS2 MINGW64 shell to build
the native Primer3 companions as `.exe` files:

```bash
make -C primer3/src/libprimer3 TESTOPTS=--windows
```

The GitHub Actions Windows job performs that MSYS2 step automatically. The
batch script then rebuilds Python C extensions as `.pyd` files, creates the
PyInstaller portable carrier, and fails rather than packaging native artifacts
left over from another platform. Its outputs are:

- `dist\portable\primer-workbench-windows-x86_64.zip`
- `dist\portable\primer-workbench-windows-x86_64.zip.sha256`

Extract the ZIP and run `primer-workbench.bat`. It starts a loopback-only server
and opens `http://127.0.0.1:8787/`; it stores data under
`%LOCALAPPDATA%\primer-workbench` unless `PRIMER_DATA_DIR` is set. The script
also performs a readiness check against `/api/v1/ready` before creating the ZIP.

## Reproducible release gate

Run the same release checks locally or in a pre-push hook with:

```bash
bash scripts/release-gate.sh
```

The command validates the canonical frontend assets, native extensions, backend
tests, wheel/sdist manifests, and release metadata before packaging.

## Quick portable build (Linux)

The official release workflow builds on Ubuntu 22.04 (glibc 2.35). The
resulting x86_64 Linux artifact is tested there; a locally built artifact may
require a newer glibc and must be tested on its intended target. The builder
reuses the tested PyInstaller version when it is already installed and runs
health, readiness, engine, and design smoke checks before archiving:

```bash
bash scripts/build-portable.sh
# builds frontend/dist, syncs it into primer3/web_assets/, then produces
# dist/portable/primer-workbench/ before it is renamed for the tarball
#   primer-workbench      — launcher (starts server + opens browser)
#   primer-backend/       — PyInstaller-built server + embedded frontend
#   README.txt            — quick start
#   icon.png
```

Test it:

```bash
# After the script creates its versioned tarball, extract it and run:
tar -xzf dist/portable/primer-workbench-linux-x86_64.tar.gz
cd primer-workbench-linux-x86_64
./primer-workbench
# opens http://127.0.0.1:<port> in your default browser
```

## macOS portable build

Build on the same macOS CPU family that will run the artifact; the native
Primer3 binaries and Python extensions are not cross-compiled. The script
creates an unsigned archive plus a SHA-256 checksum:

```bash
bash scripts/build-portable-macos.sh
# dist/portable/primer-workbench-macos-arm64.tar.gz
# or dist/portable/primer-workbench-macos-x86_64.tar.gz
```

Extract it and double-click `primer-workbench.command`, or run
`./primer-workbench` from Terminal. It opens a loopback-only server at
`http://127.0.0.1:8787/` and stores data in
`~/Library/Application Support/primer-workbench` by default. Set
`PRIMER_PORT` or `PRIMER_DATA_DIR` to override those defaults.

The archive is unsigned and not notarized. Gatekeeper may require Finder’s
right-click **Open** confirmation on first run. Only do that for artifacts
obtained from a trusted release.

## Tauri build (not a v3.0.1 release carrier)

The Tauri shell is included as source scaffolding but has not been validated as
a v3.0.1 release carrier. Build and test it on the target OS before publishing
an installer. It requires Rust 1.75+ (`rustup`), Node 20+, and Tauri OS deps:

**Ubuntu/Debian:**
```bash
sudo apt install libwebkit2gtk-4.1-dev build-essential curl wget file \
  libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev
```

**macOS:** `xcode-select --install`

**Windows:** Visual Studio Build Tools + WebView2 runtime.

```bash
bash scripts/build-tauri.sh
# produces src-tauri/target/release/bundle/ (dmg/msi/deb/AppImage/nsis)
```

## Docker

```bash
docker build -t primer-workbench:3.0.1 .
# Bind only to the local host by default; place an authenticated reverse proxy
# in front of the service before making it reachable from other machines.
docker run --rm -p 127.0.0.1:8000:8000 \
  -v "$PWD/primer-data:/data/primer-data" primer-workbench:3.0.1
# open http://localhost:8000
```

## Rust acceleration layer (optional)

The Rust hot-path library is fully optional. The Python wheel can be built with:

```bash
pip install maturin
cd crates/primer-py && maturin build --release
pip install target/wheels/primer_py-*.whl
```

When the wheel is installed, `primer3._rust._HAVE_RUST` becomes `True` and
FASTA parsing / k-mer indexing / GC sliding windows / ORF scanning
automatically use the Rust implementations (2–10× faster on long genomes).
Without the wheel, pure-Python fallbacks are used.

## Cross-compiling notes

- **Windows:** Build and validate on a Windows runner; it is not an official
  v3.0.1 release carrier.
- **macOS:** Must be built on macOS (Apple's license forbids cross-compiling).
- The bundled primer3 C binaries (`ntthal`, `oligotm`) must be compiled on the
  target platform. A `make -C primer3/src/libprimer3` step is included in all
  build scripts.

## Verifying a package

```bash
# Linux portable
tar -xzf primer-workbench-linux-x86_64.tar.gz
cd primer-workbench
./primer-backend/primer-backend --port 8787 &
sleep 2
curl -s http://127.0.0.1:8787/api/v1/health     # should print {"status":"ok",...}
curl -s http://127.0.0.1:8787/api/v1/ready      # primer3_engine: true
```
