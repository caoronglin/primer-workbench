#!/bin/bash
# run-stage3a.sh — find the densest 50 kb repeat/TE window in the real B73 data.
# ONE Bash call: the backend does not survive across calls, so it is started,
# probed and killed here. No browser involved.
#
#   bash docs/optimization/evidence/2026-10-18-keyboard-repeat-paging/scripts/run-stage3a.sh
#
# Read-only: it only starts an isolated backend on :8834 against the same
# .tool-tmp/real-check data dir the browser stages use.
set -uo pipefail

WS=/mnt/data02/T25ronglin/code/primer
E="$WS/docs/optimization/evidence/2026-10-18-keyboard-repeat-paging"
S="$E/scripts"
PY="$WS/.venv/bin/python"
PORT=8834
LOG="$E/stage3a-run.log"
OUT="$E/raw/stage3a-window-scan.json"

log() { printf '[%s] %s\n' "$(date +%T)" "$*" | tee -a "$LOG"; }

cleanup() { [ -n "${BKPID:-}" ] && kill "$BKPID" >>"$LOG" 2>&1; log "backend stopped"; }
trap cleanup EXIT

log "== start backend on :$PORT =="
PRIMER_DATA_DIR="$WS/.tool-tmp/real-check/data" "$PY" -m primer3.web --port "$PORT" --no-browser > "$S/backend-8834.log" 2>&1 &
BKPID=$!
ready=0
for i in $(seq 1 40); do
  code=$(curl -s -m 5 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/api/v1/health")
  if [ "$code" = "200" ]; then ready=1; log "health 200 after ${i}s"; break; fi
  sleep 1
done
[ "$ready" = 1 ] || { log "FATAL: backend never healthy"; tail -20 "$S/backend-8834.log"; exit 2; }

log "== discover the genome =="
GEN=$(curl -s -m 180 "http://127.0.0.1:$PORT/api/v1/genomes?view=summary&limit=500" | "$PY" -c "
import json,sys
d=json.load(sys.stdin)
rows=d.get('genomes') or []
b73=[g for g in rows if 'b73' in str(g.get('name','')).lower()]
pick=(b73 or rows)
print(pick[0].get('genome_id','') if pick else '')
")
log "genome id: $GEN"
if [ -z "$GEN" ]; then log "FATAL: no genome"; exit 3; fi
curl -s -m 120 "http://127.0.0.1:$PORT/api/v1/genomes?view=summary&limit=500" > "$E/raw/stage3a-genomes-summary.json"

log "== scan 50 kb windows for the densest repeat window =="
"$PY" "$S/scan-repeat-density.py" "http://127.0.0.1:$PORT/api/v1" "$GEN" chr1 "$OUT" 2>&1 | tee -a "$LOG"

log "== best window =="
"$PY" -c "
import json,sys
d=json.load(open('$OUT'))
print(json.dumps(d.get('best_window'), ensure_ascii=False, indent=2))
print(json.dumps(d.get('pages_needed_for_two_pages'), ensure_ascii=False, indent=2))
print('requests:', len(d.get('requests') or []))
"
log "== done =="
