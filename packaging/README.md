# Packaging / Distribution

Primer3 Workbench supports several distribution modes. The three portable carriers
are self-contained and do not require end users to install Python or Node; Docker
contains its runtime dependencies, while the Tauri source scaffold still follows
target-OS packaging requirements.

## Table of packages

| Artifact | Target users | File | Produced by |
|---|---|---|---|
| **Portable folder (Linux)** | Linux x86_64 local users | `primer-workbench-linux-x86_64.tar.gz` | GitHub tag workflow / `scripts/build-portable.sh` |
| **Portable folder (macOS)** | Intel local users | `primer-workbench-macos-x86_64.tar.gz` | GitHub Actions / `scripts/build-portable-macos.sh` |
| **Portable folder (Windows)** | Windows x86_64 local users | `primer-workbench-windows-x86_64.zip` | GitHub Actions / `scripts/build-portable-win.bat` |
| **Tauri shell** | Not a release carrier | — | Source scaffolding; validate on target OS before publishing |
| **Docker image** | Local host or protected deployment | `primer-workbench:3.4.9` | `docker build -t primer-workbench:3.4.9 .` |

## Third-party tool staging

All external command-line assets use the project-local `bin/` tree:

- `bin/blast/` contains the host-platform NCBI BLAST+ archive.
- `bin/bowtie/`, `bin/samtools/`, and `bin/seqkit/` are optional executable
  locations for local or CI-staged tools.
- Large payloads are ignored by Git. `scripts/prepare_tools.py` validates an
  existing archive or downloads the official NCBI archive for Linux x86_64,
  Windows x86_64, or macOS x86_64.

Run this before invoking PyInstaller directly:

```bash
python scripts/prepare_tools.py --platform linux-x86_64
# macOS: macos-x86_64; Windows: windows-x86_64
```

The macOS arm64 combination is deliberately not cross-built.
The current official NCBI BLAST+ macOS archive is x86_64-only; Apple Silicon
users should use the Intel/Rosetta carrier until a native arm64 BLAST build is
adopted.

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

The GitHub Actions Windows job performs that MSYS2 step automatically. It also
prepares the Windows BLAST+ archive under `bin/blast/`. The batch script then
rebuilds Python C extensions as `.pyd` files, creates the PyInstaller portable
carrier, and fails rather than packaging native artifacts left over from
another platform. Its outputs are:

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

The official release workflow builds on Ubuntu 22.04 (glibc 2.35), Windows
x86_64, and macOS Intel in parallel. The resulting Linux x86_64 artifact is
tested there; a locally built artifact may require a newer glibc and must be
tested on its intended target. Each builder caches and prepares its BLAST+
archive, reuses the pinned PyInstaller version when installed, and runs health,
readiness, engine, and design smoke checks before archiving:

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

Build on an Intel macOS host, or invoke the script under an x86_64/Rosetta
Python on Apple Silicon; the native Primer3 binaries, Python extensions, and
BLAST+ payload are not cross-compiled. The script creates an unsigned archive
plus a SHA-256 checksum:

```bash
bash scripts/build-portable-macos.sh
# dist/portable/primer-workbench-macos-x86_64.tar.gz
```

Extract it and double-click `primer-workbench.command`, or run
`./primer-workbench` from Terminal. It opens a loopback-only server at
`http://127.0.0.1:8787/` and stores data in
`~/Library/Application Support/primer-workbench` by default. Set
`PRIMER_PORT` or `PRIMER_DATA_DIR` to override those defaults.

The archive is unsigned and not notarized. Gatekeeper may require Finder’s
right-click **Open** confirmation on first run. Only do that for artifacts
obtained from a trusted release.

## Tauri build (not a v3.4.9 release carrier)

The Tauri shell is included as source scaffolding but has not been validated as
a v3.4.9 release carrier. Build and test it on the target OS before publishing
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
docker build -t primer-workbench:3.4.9 .
# Bind only to the local host by default; place an authenticated reverse proxy
# in front of the service before making it reachable from other machines.
docker run --rm -p 127.0.0.1:8000:8000 \
  -v "$PWD/primer-data:/data/primer-data" primer-workbench:3.4.9
# open http://localhost:8000
```

The Docker builder downloads BLAST+ for `linux/amd64` and exposes the mature
`bowtie`/`samtools` packages through `/app/bin/`. Other Docker architectures can
still build and run the web application, but BLAST remains unavailable until an
architecture-compatible archive is staged.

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

- **Windows:** Build and validate on a Windows runner; the GitHub Actions x86_64
  carrier is an official release target.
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
