#!/usr/bin/env bash
# Build a self-contained portable folder that runs on Linux x86_64 without
# installation. Produces dist/portable/primer-workbench/ which can be tarred
# up and copied to a compatible Linux machine. Official CI artifacts are built
# on Ubuntu 22.04 (glibc 2.35); locally built artifacts inherit the build host's
# glibc requirement.
#
# Usage: bash scripts/build-portable.sh [--with-browser]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PYTHON_BIN="${PYTHON_BIN:-python3}"
PYINSTALLER_VERSION="${PYINSTALLER_VERSION:-6.22.1}"

# Keep npm's cache inside the checkout when the user-level cache is read-only
# (for example in a sandboxed build); `.npm-cache/` is ignored by Git.
export npm_config_cache="${npm_config_cache:-${NPM_CONFIG_CACHE:-$ROOT/.npm-cache}}"

# The portable launcher opens a browser itself when a graphical session exists.
# Keep the old flag harmless for callers while avoiding a second browser launch.
if [[ "${1:-}" == "--with-browser" ]]; then
  echo "Note: the portable launcher opens the browser automatically; --with-browser is unnecessary."
elif [[ -n "${1:-}" ]]; then
  echo "Usage: $0 [--with-browser]" >&2
  exit 2
fi

# ---- 1. Prepare bundled third-party tools ------------------------------
echo "==> [1/8] Preparing bundled BLAST+ tools"
"$PYTHON_BIN" scripts/prepare_tools.py --platform linux-x86_64

# ---- 2. Build frontend -------------------------------------------------
echo "==> [2/8] Building frontend"
(cd frontend && npm ci --no-audit --no-fund && npm run build) 2>&1 | tail -8
node scripts/sync-web-assets.mjs

# ---- 3. Build Primer3 binaries and C extensions from source ------------
echo "==> [3/8] Building Primer3 binaries and C extensions"
make -C primer3/src/libprimer3 clean all
rm -f primer3/*.so
"$PYTHON_BIN" setup.py build_ext --inplace

# ---- 4. Install pyinstaller if needed ----------------------------------
echo "==> [4/8] Ensuring PyInstaller"
if ! PYINSTALLER_VERSION="$PYINSTALLER_VERSION" "$PYTHON_BIN" -c 'import importlib.metadata as m, os; assert m.version("pyinstaller") == os.environ["PYINSTALLER_VERSION"]' 2>/dev/null; then
  echo "    Installing PyInstaller $PYINSTALLER_VERSION"
  "$PYTHON_BIN" -m pip install "pyinstaller==$PYINSTALLER_VERSION" --quiet --disable-pip-version-check 2>&1 | tail -2
else
  echo "    Reusing PyInstaller $PYINSTALLER_VERSION"
fi

# ---- 5. PyInstaller build ----------------------------------------------
echo "==> [5/8] PyInstaller build"
rm -rf build/primer-backend dist/primer-backend
export PATH="$HOME/.local/bin:$PATH"
"$PYTHON_BIN" -m PyInstaller packaging/primer-backend.spec --noconfirm 2>&1 | tail -5

# ---- 6. Assemble portable folder ---------------------------------------
echo "==> [6/8] Assembling portable folder"
PORT="$ROOT/dist/portable/primer-workbench"
rm -rf "$PORT"
mkdir -p "$PORT"
cp -r dist/primer-backend "$PORT/primer-backend"
if ! find "$PORT/primer-backend" -type f -name "*linux*.gz" -print -quit | grep -q .; then
  echo "ERROR: portable carrier does not contain the Linux BLAST+ archive" >&2
  exit 1
fi

# Copy launcher
cp packaging/portable/run-portable.sh "$PORT/primer-workbench"
chmod +x "$PORT/primer-workbench"
cp packaging/portable/run-portable.bat "$PORT/run-portable.bat"

# Copy icons
cp src-tauri/icons/icon.png "$PORT/icon.png"
for sz in 16 32 48 64 128 256 512; do
  d="$PORT/icons/hicolor/${sz}x${sz}/apps"
  mkdir -p "$d"
  cp packaging/icons/hicolor/${sz}x${sz}/apps/primer-workbench.png "$d/primer-workbench.png"
done

# Copy generated screenshot/splash
cp generated-image.png "$PORT/generated-image.png" 2>/dev/null || true

# README
cat > "$PORT/README.txt" << 'EOF'
Primer3 Workbench — Portable Edition
====================================

This folder is self-contained. You do NOT need to install Python, Node,
or any other dependencies. Simply run the launcher script:

  Linux:   ./primer-workbench
           (or double-click primer-workbench from your file manager)

  Windows: double-click run-portable.bat (after building on Windows per
           packaging/README.md)

A browser tab will open automatically at http://127.0.0.1:8787/.
Close the terminal/command window to stop the server.

Data is stored in $HOME/.local/share/primer-workbench/ (or %LOCALAPPDATA%\primer-workbench\
on Windows); set PRIMER_DATA_DIR to override.

Command-line options for the binary:
  ./primer-backend/primer-backend --help
  ./primer-backend/primer-backend --port 9000 --open-browser
EOF

# Quick smoke test (release gate)
echo "==> [7/8] Smoke test"
rm -rf /tmp/primer-portable-smoke && mkdir -p /tmp/primer-portable-smoke
cleanup() {
  if [[ -n "${PID:-}" ]]; then
    kill "$PID" 2>/dev/null || true
    wait "$PID" 2>/dev/null || true
    PID=""
  fi
}
trap cleanup EXIT
PRIMER_DATA_DIR=/tmp/primer-portable-smoke \
  "$PORT/primer-backend/primer-backend" --port 18792 --no-browser &
PID=$!
SMOKE_OK=0
for _ in $(seq 1 30); do
  if curl -sf http://127.0.0.1:18792/api/v1/ready >/dev/null 2>&1; then
    echo "    readiness OK: $(curl -s http://127.0.0.1:18792/api/v1/ready)"
    curl -fsS http://127.0.0.1:18792/api/v1/health | grep -q '"status":"ok"'
    curl -fsS http://127.0.0.1:18792/api/v1/engine | grep -q '"version"'
    curl -fsS -X POST http://127.0.0.1:18792/api/v1/design \
      -H 'content-type: application/json' \
      --data '{"sequence":"ATGCGTACGATCGATCGTAGCGTACGTAGCTAGCGATCGTAGCTAGCTACGATCGATCGTAGCTAGCATCGATCGTAGCTAGC","num_return":1}' \
      | grep -q '"pairs"'
    SMOKE_OK=1
    break
  fi
  sleep 1
done
cleanup
trap - EXIT
if [[ "$SMOKE_OK" -ne 1 ]]; then
  echo "ERROR: portable backend failed readiness smoke test" >&2
  exit 1
fi

# ---- 8. Tarball --------------------------------------------------------
echo ""
echo "==> [8/8] Creating tarball"
cd dist/portable
# Rename with version/arch
FINAL="primer-workbench-linux-x86_64"
rm -rf "$FINAL"
mv primer-workbench "$FINAL"
tar -czf "$FINAL.tar.gz" "$FINAL"
sha256sum "$FINAL.tar.gz" > "$FINAL.tar.gz.sha256"
ls -lh "$FINAL.tar.gz" "$FINAL.tar.gz.sha256"
echo ""
echo "==> Done. Artifact: dist/portable/$FINAL.tar.gz"
echo "    Checksum: dist/portable/$FINAL.tar.gz.sha256"
echo "    Extract and run with: tar -xzf $FINAL.tar.gz && cd $FINAL && ./primer-workbench"
