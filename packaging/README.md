# Packaging / Distribution

Primer3 Workbench supports several distribution modes. All produce a self-contained
artifact that end users can run without installing Python, Node, or system deps.

## Table of packages

| Artifact | Target users | File | Produced by |
|---|---|---|---|
| **Portable folder (Linux)** | Linux x86_64 local users | `primer-workbench-linux-x86_64.tar.gz` | GitHub tag workflow / `scripts/build-portable.sh` |
| **Portable Windows/macOS / Tauri** | Not shipped in v2.0.0 | — | Source scaffolding only; validate on the target OS before claiming support |
| **Docker image** | Local host or protected deployment | `primer-workbench:2.0.0` | `docker build -t primer-workbench:2.0.0 .` |

## Quick portable build (Linux)

The official release workflow builds on Ubuntu 22.04 (glibc 2.35). The
resulting x86_64 Linux artifact is tested there; a locally built artifact may
require a newer glibc and must be tested on its intended target:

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

## Tauri build (not a v2.0.0 release carrier)

The Tauri shell is included as source scaffolding but has not been validated as
a v2.0.0 release carrier. Build and test it on the target OS before publishing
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
docker build -t primer-workbench:2.0.0 .
# Bind only to the local host by default; place an authenticated reverse proxy
# in front of the service before making it reachable from other machines.
docker run --rm -p 127.0.0.1:8000:8000 \
  -v "$PWD/primer-data:/data/primer-data" primer-workbench:2.0.0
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
  v2.0.0 release carrier.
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
