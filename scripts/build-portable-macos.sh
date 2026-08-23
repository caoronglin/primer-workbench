#!/bin/bash
# Build a macOS portable .tar.gz bundle for the current host architecture.
# Run this on a macOS machine with Xcode CLT, Python 3.10+, and Node 20+ installed.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

ARCH="$(uname -m)"
case "$ARCH" in
  arm64|aarch64) TRIPLE="macos-arm64" ;;
  x86_64)        TRIPLE="macos-x86_64" ;;
  *) echo "Unknown architecture: $ARCH"; exit 1 ;;
esac

echo "==> [1/4] Building frontend"
(cd frontend && npm run build) 2>&1 | tail -5
node scripts/sync-web-assets.mjs

echo "==> [2/4] Ensuring PyInstaller"
python3 -m pip install "pyinstaller==${PYINSTALLER_VERSION:-6.22.1}" --quiet --disable-pip-version-check

echo "==> [3/4] Build Primer3 binaries and native extensions from source"
# Always compile extensions with this interpreter; never reuse stale ABI files.
find primer3 -maxdepth 1 -name '*.so' -delete
make -C primer3/src/libprimer3 clean all
python3 setup.py build_ext --inplace
rm -rf build/primer-backend dist/primer-backend
pyinstaller packaging/primer-backend.spec --noconfirm 2>&1 | tail -5

echo "==> [4/4] Assembling portable folder"
PORT="dist/portable/primer-workbench"
rm -rf "$PORT"
mkdir -p "$PORT"
cp -r dist/primer-backend "$PORT/primer-backend"

cat > "$PORT/primer-workbench.command" << 'EOSCRIPT'
#!/bin/bash
# Double-clickable launcher for macOS
cd "$(dirname "$0")"
export PRIMER_DATA_DIR="${PRIMER_DATA_DIR:-$HOME/Library/Application Support/primer-workbench}"
mkdir -p "$PRIMER_DATA_DIR"
PORT="${PRIMER_PORT:-8787}"
(sleep 2; open "http://127.0.0.1:$PORT/") &
exec "$(dirname "$0")/primer-backend/primer-backend" --no-browser --port "$PORT" --host 127.0.0.1
EOSCRIPT
chmod +x "$PORT/primer-workbench.command"

cp packaging/portable/run-portable.sh "$PORT/primer-workbench"
chmod +x "$PORT/primer-workbench"
cp src-tauri/icons/icon.png "$PORT/icon.png"
cp src-tauri/icons/icon.icns "$PORT/icon.icns" 2>/dev/null || true

cat > "$PORT/README.txt" << 'EOF'
Primer3 Workbench — macOS Portable Edition
=========================================

To run: double-click primer-workbench.command, or open Terminal and run:
    ./primer-workbench

A browser tab will open at http://127.0.0.1:8787/.
Close the terminal window to stop the server.

On first run you may need to right-click primer-workbench.command → Open
to bypass Gatekeeper.
EOF

cd dist/portable
FINAL="primer-workbench-$TRIPLE"
rm -rf "$FINAL"
mv primer-workbench "$FINAL"
tar -czf "$FINAL.tar.gz" "$FINAL"
echo ""
echo "Done: dist/portable/$FINAL.tar.gz"
