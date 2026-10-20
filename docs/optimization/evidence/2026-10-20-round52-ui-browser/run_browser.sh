#!/bin/bash
# One owned process lifetime: backend, browser, acceptance, cleanup.
set -euo pipefail
WS=/mnt/data02/T25ronglin/code/primer
EV="$WS/docs/optimization/evidence/2026-10-20-round52-ui-browser"
PY="$WS/.venv/bin/python"
AB="$WS/.tool-tmp/ab.sh"
SESSION=round52-ui
BPID=
cleanup() {
  rc=$?
  "$AB" --session "$SESSION" close > "$EV/browser-close.log" 2>&1 || true
  if [ -n "$BPID" ]; then
    kill "$BPID" 2>/dev/null || true
    wait "$BPID" 2>/dev/null || true
  fi
  printf 'acceptance_exit=%s backend_cleaned=true\n' "$rc"
}
trap cleanup EXIT
PRIMER_DATA_DIR="$WS/.tool-tmp/real-check/data" PRIMER_WEB_HOST=127.0.0.1 PRIMER_WEB_PORT=8836 \
  "$PY" -m primer3.web > "$EV/backend.log" 2>&1 &
BPID=$!
"$PY" - <<'PY'
import time, urllib.request
for _ in range(60):
    try:
        with urllib.request.urlopen('http://127.0.0.1:8836/api/v1/health', timeout=3) as r:
            if r.status == 200:
                break
    except OSError:
        time.sleep(0.5)
else:
    raise SystemExit('backend did not become healthy')
PY
"$AB" --session "$SESSION" open 'http://127.0.0.1:8836/#/primer-design' > "$EV/open.log" 2>&1
CDP_URL=$("$AB" --session "$SESSION" get cdp-url)
"$PY" "$EV/verify_ui.py" "$CDP_URL"
