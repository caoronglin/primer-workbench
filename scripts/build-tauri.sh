#!/usr/bin/env bash
# Build the full Tauri desktop application.
#
# Prerequisites:
#   - Node 20+, npm
#   - Python 3.14+ with venv deps installed (pip install -e .)
#   - Rust stable (1.75+) via rustup
#   - Tauri system deps: https://tauri.app/start/prerequisites/
#
# Steps:
#   1. Build frontend (Vite -> frontend/dist)
#   2. Copy web_assets into primer3/web_assets for embedding
#   3. PyInstaller -> primer-backend sidecar binary
#   4. Copy sidecar into src-tauri/binaries/ with Tauri target triple suffix
#   5. `tauri build` -> OS-specific app bundle/installer
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

# ---- detect Tauri-style target triple -----------------------------------
OS="$(uname -s)"
ARCH="$(uname -m)"
case "$OS:$ARCH" in
  Linux:x86_64)   TRIPLE="x86_64-unknown-linux-gnu"; TOOL_PLATFORM="linux-x86_64" ;;
  Linux:aarch64|Linux:arm64) TRIPLE="aarch64-unknown-linux-gnu"; TOOL_PLATFORM="" ;;
  Darwin:x86_64)  TRIPLE="x86_64-apple-darwin"; TOOL_PLATFORM="macos-x86_64" ;;
  Darwin:arm64)  TRIPLE="aarch64-apple-darwin"; TOOL_PLATFORM="" ;;
  MINGW*:x86_64|MSYS*:x86_64|CYGWIN*:x86_64) TRIPLE="x86_64-pc-windows-msvc"; TOOL_PLATFORM="windows-x86_64" ;;
  *) echo "Unknown platform/architecture: $OS/$ARCH"; exit 1 ;;
esac
echo "==> Target triple: $TRIPLE"
if [[ -n "$TOOL_PLATFORM" ]]; then
  echo "==> Preparing bundled BLAST+ tools ($TOOL_PLATFORM)"
  python scripts/prepare_tools.py --platform "$TOOL_PLATFORM"
else
  echo "==> No native BLAST+ archive is available for $OS/$ARCH; continuing as an optional-tool Tauri build"
fi

# ---- 1. build frontend --------------------------------------------------
echo "==> Building frontend (npm run build)"
if ! (cd frontend && npm ci --no-audit --no-fund); then
  (cd frontend && npm install --no-audit --no-fund)
fi
(cd frontend && npm run build)

# ---- 2. copy web_assets -------------------------------------------------
echo "==> Syncing frontend/dist -> primer3/web_assets"
node scripts/sync-web-assets.mjs

# ---- 3. build primer-backend sidecar via PyInstaller --------------------
echo "==> Building Primer3 binaries and native extensions"
make -C primer3/src/libprimer3 clean all
python setup.py build_ext --inplace

echo "==> Building primer-backend via PyInstaller"
python -m pip install "pyinstaller==${PYINSTALLER_VERSION:-6.22.1}" --quiet
pyinstaller packaging/primer-backend.spec --clean --noconfirm

# ---- 4. install into src-tauri/binaries with triple suffix -------------
echo "==> Installing sidecar to src-tauri/binaries/"
mkdir -p src-tauri/binaries
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) EXT=".exe" ;;
  *) EXT="" ;;
esac
cp "dist/primer-backend/primer-backend${EXT}" "src-tauri/binaries/primer-backend-${TRIPLE}${EXT}"
chmod +x "src-tauri/binaries/primer-backend-${TRIPLE}${EXT}" || true

# ---- 5. Generate complete icon set and build Tauri -----------------------
echo "==> Generating Tauri icon resources"
python scripts/generate-icns.py

echo "==> Running: cargo tauri build"
TAURI_CLI_VERSION="${TAURI_CLI_VERSION:-2.11.4}"
if ! command -v cargo-tauri >/dev/null 2>&1 || ! cargo tauri --version | grep -q "${TAURI_CLI_VERSION}"; then
  cargo install tauri-cli --version "${TAURI_CLI_VERSION}" --locked
fi
cargo tauri build

echo ""
echo "==> Done. Artifacts are in src-tauri/target/release/bundle/"
