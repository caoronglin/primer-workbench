#!/bin/bash
# Run Primer3 Workbench from the portable bundle (no installation required).
# Just untar the primer-workbench-linux-x86_64.tar.gz and run this script.
# (Or double-click it from your file manager.)
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
export PRIMER_DATA_DIR="${PRIMER_DATA_DIR:-$HOME/.local/share/primer-workbench}"
mkdir -p "$PRIMER_DATA_DIR"

PORT="${PRIMER_PORT:-8787}"
URL="http://127.0.0.1:$PORT/"
echo "Primer3 Workbench"
echo "  URL:            $URL"
echo "  Data directory: $PRIMER_DATA_DIR"
echo "  Close this terminal window to stop the server."
echo "  (Set PRIMER_PORT=9000 to use a different port)"
echo ""

# Launch browser if we have a display (not over SSH)
if [ -z "${SSH_CONNECTION:-}" ] && [ -n "${DISPLAY:-}" ]; then
  (sleep 2; xdg-open "$URL" >/dev/null 2>&1 || true) &
fi

exec "$HERE/primer-backend/primer-backend" --no-browser --port "$PORT" --host 127.0.0.1
