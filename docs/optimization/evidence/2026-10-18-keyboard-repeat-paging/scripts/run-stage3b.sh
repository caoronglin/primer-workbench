#!/bin/bash
# run-stage3b.sh — TE / repeat track paging in the UI, on the densest 50 kb
# window found by the stage3a scans (chr1:137,250,000, 305 repeat features).
#
# ONE Bash call per the agent-browser runbook: backend + collector + browser +
# the whole paging walk live in this invocation.
#
#   bash docs/optimization/evidence/2026-10-18-keyboard-repeat-paging/scripts/run-stage3b.sh
#
# Read-only with respect to the product.
set -uo pipefail

WS=/mnt/data02/T25ronglin/code/primer
E="$WS/docs/optimization/evidence/2026-10-18-keyboard-repeat-paging"
S="$E/scripts"
AB="$WS/.tool-tmp/ab.sh"
PY="$WS/.venv/bin/python"
EV="$S/events.ndjson"
LOG="$E/stage3b-run.log"
SHOTS="$E/screenshots"
RAW="$E/raw"
PORT=8833
COLPORT=8893
SESSION=kbd3
POSITION="${POSITION:-137250000}"
WINDOW_SIZE="${WINDOW_SIZE:-50 kb}"
export AGENT_BROWSER_DEFAULT_TIMEOUT=600000

mkdir -p "$SHOTS" "$RAW" "$S/partials"
rm -f "$WS/.tool-tmp/kbd-rep-marker-state.json"
: > "$EV"
: > "$LOG"

log() { printf '[%s] %s\n' "$(date +%T)" "$*" | tee -a "$LOG"; }
ab() { "$AB" --session "$SESSION" "$@" 2>&1 | tee -a "$LOG"; }
absilent() { "$AB" --session "$SESSION" "$@" >>"$LOG" 2>&1; }
abraw() { "$AB" --session "$SESSION" "$@" 2>>"$LOG"; }

cleanup() {
  absilent close >>"$LOG" 2>&1
  [ -n "${BKPID:-}" ] && kill "$BKPID" >>"$LOG" 2>&1
  [ -n "${COLPID:-}" ] && kill "$COLPID" >>"$LOG" 2>&1
  log "cleanup done"
}
trap cleanup EXIT

log "== start evidence collector on :$COLPORT =="
"$PY" "$S/collector.py" "$COLPORT" > "$S/collector-8893.log" 2>&1 &
COLPID=$!
sleep 2

log "== start backend on :$PORT =="
PRIMER_DATA_DIR="$WS/.tool-tmp/real-check/data" "$PY" -m primer3.web --port "$PORT" --no-browser > "$S/backend-8833-stage3b.log" 2>&1 &
BKPID=$!
ready=0
for i in $(seq 1 40); do
  code=$(curl -s -m 5 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/api/v1/health")
  if [ "$code" = "200" ]; then ready=1; log "health 200 after ${i}s"; break; fi
  sleep 1
done
[ "$ready" = 1 ] || { log "FATAL: backend never healthy"; tail -20 "$S/backend-8833-stage3b.log"; exit 2; }

log "== open the design page =="
absilent close
sleep 2
pageready=0
for i in 1 2 3; do
  absilent open "http://127.0.0.1:$PORT/#/primer-design"
  absilent wait '[aria-label="参考模板"]'
  href=$(ab eval 'location.href' | tail -1)
  case "$href" in
    *":$PORT"*) pageready=1; log "page ready (attempt $i): $href"; break;;
    *) log "attempt $i not ready: $href"; sleep 5;;
  esac
done
[ "$pageready" = 1 ] || { log "FATAL: page never ready"; exit 3; }

log "== bootstrap instrumentation =="
"$AB" --session "$SESSION" eval --stdin < "$S/bootstrap.js" >>"$LOG" 2>&1
sleep 1

log "== install setup + stage3 drivers =="
"$AB" --session "$SESSION" eval --stdin < "$S/setup-page.js" >>"$LOG" 2>&1
"$AB" --session "$SESSION" eval --stdin < "$S/stage3.js" >>"$LOG" 2>&1
log "setup opts: position=$POSITION windowSize=$WINDOW_SIZE"
abraw eval "window.__D.setup({position: \"$POSITION\", windowSize: \"$WINDOW_SIZE\"}); \"setup-started\""
sleep 1

log "== marker loop (setup + stage3) =="
deadline=$(( $(date +%s) + 2400 ))
marks=0
ticks=0
while :; do
  if grep -q '"kind": "final-done".*"stage": "stage3"' "$EV"; then log "== stage3 finished =="; break; fi
  if grep -q '"kind": "final-done".*"stage": "setup"' "$EV" && ! grep -q 'stage3-started' "$LOG"; then
    log "== setup finished, starting the stage3 driver =="
    abraw eval 'window.__D.trial = null; "ready"'
    abraw eval 'window.__D.runStage3(); "stage3-started"'
    log 'stage3-started' >> "$LOG"
    continue
  fi
  if [ "$(date +%s)" -gt "$deadline" ]; then log "== TIMEOUT =="; break; fi
  m=$("$PY" "$S/marker.py" next)
  read -r op id arg <<<"$m"
  case "$op" in
    NONE)
      ticks=$((ticks+1))
      if [ $((ticks % 30)) -eq 0 ]; then log "idle; needs=$(grep -c '"kind": "need"' "$EV" 2>/dev/null) events=$(wc -l < "$EV")"; fi
      sleep 2;;
    click)
      log "trusted CLICK #$id $arg"
      absilent click "$arg"
      "$PY" "$S/marker.py" mark "$id"
      marks=$((marks+1))
      ;;
    keys)
      log "trusted KEYS #$id: $arg"
      for k in $arg; do absilent press "$k"; sleep 0.35; done
      "$PY" "$S/marker.py" mark "$id"
      marks=$((marks+1))
      ;;
    shot)
      log "screenshot $arg"
      absilent screenshot --full "$SHOTS/$arg.png"
      "$PY" "$S/marker.py" mark "$id"
      marks=$((marks+1))
      ;;
    *)
      log "unknown marker op: $m"
      sleep 1
      ;;
  esac
done
log "markers handled: $marks"

log "== raw dumps =="
abraw eval 'JSON.stringify(window.__D ? window.__D.result : null)' > "$RAW/stage3-result.json"
abraw eval 'JSON.stringify(window.__D ? window.__D.focusPath : null)' > "$RAW/stage3-focus-path.json"
abraw eval 'JSON.stringify(window.__D ? window.__D.errors : null)' > "$RAW/stage3-errors.json"
abraw eval 'JSON.stringify(window.__D ? window.__D.apiEntries() : null)' > "$RAW/stage3-api-entries.json"
abraw eval 'JSON.stringify(window.__D ? window.__D.snapshot("end") : null)' > "$RAW/stage3-final-dom.json"

log "== screenshots =="
absilent screenshot --full "$SHOTS/stage3-final.png"

if [ -d "$S/partials" ]; then cp -f "$S/partials"/final-stage3.json "$RAW/" 2>/dev/null; fi
log "events.ndjson lines: $(wc -l < "$EV")"
cp -f "$EV" "$E/events-stage3.ndjson"
log "== done =="
