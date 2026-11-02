#!/bin/bash
# run-stage3a4.sh — per-chromosome confirmation: run the coarse+refine+fine scan
# for one chromosome at a time, so every chromosome's local maximum is measured
# with the same 50 kb resolution instead of only the global coarse winner.
# One Bash call: backend on :8834, scan, kill.
set -uo pipefail
WS=/mnt/data02/T25ronglin/code/primer
E="$WS/docs/optimization/evidence/2026-10-18-keyboard-repeat-paging"
S="$E/scripts"
PY="$WS/.venv/bin/python"
PORT=8834
LOG="$E/stage3a4-run.log"
SEQIDS="${SEQIDS:-chr1 chr2 chr3 chr4 chr5 chr6 chr7 chr8 chr9 chr10}"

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

curl -s -m 180 "http://127.0.0.1:$PORT/api/v1/genomes?view=summary&limit=500" > "$E/raw/stage3a-genomes-summary.json"
GEN=$("$PY" -c "
import json
d=json.load(open('$E/raw/stage3a-genomes-summary.json'))
rows=d.get('genomes') or []
b73=[g for g in rows if 'b73' in str(g.get('name','')).lower()]
print((b73 or rows)[0].get('genome_id',''))
")
log "genome id: $GEN"
[ -n "$GEN" ] || { log "FATAL: no genome"; exit 3; }

SUMMARY="$E/raw/stage3a4-per-chromosome.json"
"$PY" -c "import json;json.dump([],open('$SUMMARY','w'))"
for s in $SEQIDS; do
  out="$E/raw/stage3a4-${s}.json"
  log "== per-chromosome scan: $s =="
  "$PY" "$S/scan-repeat-density.py" "http://127.0.0.1:$PORT/api/v1" "$GEN" "$s" "$out" 1 2>&1 | tail -3 | tee -a "$LOG"
done
log "== per-chromosome maxima =="
"$PY" "$E/scripts/summarise-per-chrom.py" "$E/raw" "$SUMMARY" 2>&1 | tee -a "$LOG"
log "== done =="
