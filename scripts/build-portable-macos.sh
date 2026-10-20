#!/usr/bin/env bash
# Build a macOS portable .tar.gz bundle for the current host architecture.
# Run this on macOS with Xcode Command Line Tools, Python 3.14+, Node 22+, and
# pnpm installed (`corepack enable` provisions the version pinned in
# frontend/package.json). The result is native to the machine that builds it:
# this script does not cross-compile between Intel and Apple Silicon.
#
# Usage: bash scripts/build-portable-macos.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

ARCH="$(uname -m)"
case "$ARCH" in
  x86_64) TRIPLE="macos-x86_64" ;;
  arm64|aarch64)
    echo "ERROR: native macOS arm64 release is unavailable because NCBI BLAST+ 2.17.0+ ships an x86_64 archive only." >&2
    echo "       Run this script under an x86_64/Rosetta Python to build macos-x86_64." >&2
    exit 1
    ;;
  *) echo "ERROR: unsupported macOS architecture: $ARCH" >&2; exit 1 ;;
esac

# Use the interpreter that invokes this script throughout, so native extensions
# and PyInstaller's embedded Python always have the same ABI.
PYTHON="${PYTHON:-python3}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
  echo "ERROR: Python interpreter not found: $PYTHON" >&2
  exit 1
fi
for command in pnpm node make; do
  if ! command -v "$command" >/dev/null 2>&1; then
    echo "ERROR: required command not found: $command" >&2
    echo "       pnpm is the only supported package manager; run 'corepack enable' first." >&2
    exit 1
  fi
done

if [[ -n "${1:-}" ]]; then
  echo "Usage: $0" >&2
  exit 2
fi

# pnpm is the only supported package manager (frontend/package.json pins
# `packageManager`). The shared helper keeps pnpm's store and runtime locks
# inside the checkout when the user-level directories are read-only.
# shellcheck source=scripts/pnpm-env.sh
. "$ROOT/scripts/pnpm-env.sh"
primer_pnpm_env "$ROOT"

printf '==> [1/8] Preparing bundled BLAST+ tools (%s)\n' "$TRIPLE"
"$PYTHON" scripts/prepare_tools.py --platform "$TRIPLE"

printf '==> [2/8] Building frontend (%s)\n' "$TRIPLE"
(cd frontend && pnpm install --frozen-lockfile && pnpm run build)
node scripts/sync-web-assets.mjs

printf '==> [3/8] Installing PyInstaller\n'
"$PYTHON" -m pip install "pyinstaller==${PYINSTALLER_VERSION:-6.22.3}" \
  --quiet --disable-pip-version-check

printf '==> [4/8] Building Primer3 binaries and native extensions\n'
# Always build fresh for the selected interpreter and architecture. Reusing a
# previously built .so can silently produce a broken universal/mismatched ABI.
find primer3 -maxdepth 1 -name '*.so' -delete
make -C primer3/src/libprimer3 clean all
"$PYTHON" setup.py build_ext --inplace

printf '==> [5/8] Building PyInstaller backend\n'
rm -rf build/primer-backend dist/primer-backend
"$PYTHON" -m PyInstaller packaging/primer-backend.spec --clean --noconfirm

printf '==> [6/8] Assembling portable folder\n'
PORT="$ROOT/dist/portable/primer-workbench"
rm -rf "$PORT"
mkdir -p "$PORT"
cp -R dist/primer-backend "$PORT/primer-backend"
if ! find "$PORT/primer-backend" -type f -name "*macosx*.gz" -print -quit | grep -q .; then
  echo "ERROR: portable carrier does not contain the macOS BLAST+ archive" >&2
  exit 1
fi

cat > "$PORT/primer-workbench.command" <<'EOSCRIPT'
#!/usr/bin/env bash
# Double-clickable launcher for macOS. Gatekeeper may require right-click → Open
# for an unsigned archive downloaded outside the App Store.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
export PRIMER_DATA_DIR="${PRIMER_DATA_DIR:-$HOME/Library/Application Support/primer-workbench}"
mkdir -p "$PRIMER_DATA_DIR"
PORT="${PRIMER_PORT:-8787}"
URL="http://127.0.0.1:$PORT/"
echo "Primer3 Workbench"
echo "  URL:            $URL"
echo "  Data directory: $PRIMER_DATA_DIR"
echo "  Close this Terminal window to stop the server."
(sleep 2; open "$URL" >/dev/null 2>&1 || true) &
exec "$HERE/primer-backend/primer-backend" --no-browser --port "$PORT" --host 127.0.0.1
EOSCRIPT
chmod +x "$PORT/primer-workbench.command"

# Terminal launcher with the same macOS data location as the double-clickable
# launcher. Keep it bundle-local rather than reusing the Linux launcher.
cat > "$PORT/primer-workbench" <<'EOSCRIPT'
#!/usr/bin/env bash
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
export PRIMER_DATA_DIR="${PRIMER_DATA_DIR:-$HOME/Library/Application Support/primer-workbench}"
mkdir -p "$PRIMER_DATA_DIR"
PORT="${PRIMER_PORT:-8787}"
URL="http://127.0.0.1:$PORT/"
echo "Primer3 Workbench"
echo "  URL:            $URL"
echo "  Data directory: $PRIMER_DATA_DIR"
echo "  Close this Terminal window to stop the server."
(sleep 2; open "$URL" >/dev/null 2>&1 || true) &
exec "$HERE/primer-backend/primer-backend" --no-browser --port "$PORT" --host 127.0.0.1
EOSCRIPT
chmod +x "$PORT/primer-workbench"

cp packaging/icons/primer-workbench-1024.png "$PORT/icon.png"
[[ -f packaging/icons/primer-workbench.icns ]] && cp packaging/icons/primer-workbench.icns "$PORT/icon.icns"

cat > "$PORT/README.txt" <<EOF
Primer3 Workbench — macOS Portable Edition ($TRIPLE)
=====================================================

No Python, Node, or installation is needed after extraction.

1. Double-click primer-workbench.command, or in Terminal run:
       ./primer-workbench
2. Your browser opens to http://127.0.0.1:8787/.
3. Close the Terminal window (or press Ctrl-C) to stop the local server.

Data is stored in:
    ~/Library/Application Support/primer-workbench
Set PRIMER_DATA_DIR to use another location, and PRIMER_PORT (for example 9000)
to use another loopback port.

This unsigned portable archive may prompt Gatekeeper on first launch. In Finder,
right-click primer-workbench.command, choose Open, then confirm Open. Do not
remove quarantine or bypass Gatekeeper for archives from an untrusted source.

This artifact is $TRIPLE only and contains the official Intel BLAST+ build. Apple Silicon users should run it through Rosetta, or wait for a native arm64 BLAST package.
EOF

printf '==> [7/8] Smoke-testing portable backend\n'
SMOKE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/primer-portable-smoke.XXXXXX")"
PID=""
cleanup() {
  [[ -n "$PID" ]] && kill "$PID" 2>/dev/null || true
  [[ -n "$PID" ]] && wait "$PID" 2>/dev/null || true
  rm -rf "$SMOKE_DIR"
}
trap cleanup EXIT INT TERM
PRIMER_DATA_DIR="$SMOKE_DIR" \
  "$PORT/primer-backend/primer-backend" --port 18792 --no-browser --host 127.0.0.1 &
PID=$!
SMOKE_OK=0
for _ in $(seq 1 30); do
  if curl --fail --silent --show-error http://127.0.0.1:18792/api/v1/ready >/dev/null 2>&1; then
    SMOKE_OK=1
    break
  fi
  sleep 1
done
if [[ "$SMOKE_OK" -ne 1 ]]; then
  echo "ERROR: portable backend failed readiness smoke test" >&2
  exit 1
fi
cleanup
PID=""
trap - EXIT INT TERM

printf '==> [8/8] Creating tarball\n'
cd "$ROOT/dist/portable"
FINAL="primer-workbench-$TRIPLE"
rm -rf "$FINAL" "$FINAL.tar.gz" "$FINAL.tar.gz.sha256"
mv primer-workbench "$FINAL"
tar -czf "$FINAL.tar.gz" "$FINAL"
shasum -a 256 "$FINAL.tar.gz" > "$FINAL.tar.gz.sha256"
printf '\nDone: dist/portable/%s.tar.gz\nChecksum: dist/portable/%s.tar.gz.sha256\n' "$FINAL" "$FINAL"
