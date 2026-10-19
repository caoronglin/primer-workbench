#!/bin/bash
# run-stage2.sh — ONE Bash call, per the agent-browser runbook
# (docs/operations/development.md): the daemon does not survive across calls, so
# the backend, the crash-proof collector, the browser session and the whole
# Escape reproduction run inside this single invocation.
#
#   bash docs/optimization/evidence/2026-10-18-keyboard-repeat-paging/scripts/run-stage2.sh
#
# Read-only with respect to the product: it only starts an isolated backend on
# :8833 against .tool-tmp/real-check/data and drives the existing UI.
set -uo pipefail

WS=/mnt/data02/T25ronglin/code/primer
E="$WS/docs/optimization/evidence/2026-10-18-keyboard-repeat-paging"
S="$E/scripts"
AB="$WS/.tool-tmp/ab.sh"
PY="$WS/.venv/bin/python"
EV="$S/events.ndjson"
LOG="$E/stage2-run.log"
SHOTS="$E/screenshots"
RAW="$E/raw"
PORT=8833
COLPORT=8893
SESSION=kbd3
export AGENT_BROWSER_DEFAULT_TIMEOUT=600000

mkdir -p "$SHOTS" "$RAW" "$S/partials"
rm -f /mnt/data02/T25ronglin/code/primer/.tool-tmp/kbd-rep-marker-state.json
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

# --- collector ---------------------------------------------------------------
log "== start evidence collector on :$COLPORT =="
"$PY" "$S/collector.py" "$COLPORT" > "$S/collector.log" 2>&1 &
COLPID=$!
sleep 2
log "collector: $(head -2 "$S/collector.log")"

# --- backend -----------------------------------------------------------------
log "== start backend on :$PORT (PRIMER_DATA_DIR=.tool-tmp/real-check/data) =="
PRIMER_DATA_DIR="$WS/.tool-tmp/real-check/data" "$PY" -m primer3.web --port "$PORT" --no-browser > "$S/backend-8833.log" 2>&1 &
BKPID=$!
ready=0
for i in $(seq 1 40); do
  code=$(curl -s -m 5 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/api/v1/health")
  if [ "$code" = "200" ]; then ready=1; log "health 200 after ${i}s"; break; fi
  sleep 1
done
[ "$ready" = 1 ] || { log "FATAL: backend never healthy"; tail -20 "$S/backend-8833.log"; exit 2; }

# --- browser -----------------------------------------------------------------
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
log "bootstrap: $(ab eval 'JSON.stringify(window.__D ? {perfOk: window.__D.perfOk} : null)' | tail -1)"

log "== install + start page setup (template, chr1, position, extract) =="
"$AB" --session "$SESSION" eval --stdin < "$S/setup-page.js" >>"$LOG" 2>&1
abraw eval 'window.__D.setup({position: "1000000"}); "setup-started"'
sleep 1

# --- marker loop: everything the page asks for is a TRUSTED input ------------
log "== marker loop (setup + stage2) =="
deadline=$(( $(date +%s) + 3000 ))
marks=0
ticks=0
while :; do
  if grep -q '"kind": "final-done".*"stage": "stage2"' "$EV"; then log "== stage2 finished =="; break; fi
  if grep -q '"kind": "final-done".*"stage": "setup"' "$EV" && ! grep -q 'stage2-started' "$LOG"; then
    log "== setup finished, starting stage2 driver =="
    abraw eval "window.__D.trial = null; window.__D.skipWalks = ${SKIP_WALKS:-false}; \"ready\""
    abraw eval --stdin < "$S/stage2.js"
    log 'stage2-started' >> "$LOG"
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

# --- raw dumps ---------------------------------------------------------------
log "== raw dumps =="
abraw eval 'JSON.stringify(window.__D ? window.__D.result : null)' > "$RAW/stage2-result.json"
abraw eval 'JSON.stringify(window.__D.keyProbes)' > "$RAW/stage2-keyprobes.json"
abraw eval 'JSON.stringify(window.__D.focusPath)' > "$RAW/stage2-focus-path.json"
abraw eval 'JSON.stringify(window.__D.keyLog)' > "$RAW/stage2-keylog.json"
abraw eval 'JSON.stringify(window.__D.log)' > "$RAW/stage2-steps.json"
abraw eval 'JSON.stringify(window.__D.errors)' > "$RAW/stage2-errors.json"
abraw eval 'JSON.stringify(window.__D.apiEntries())' > "$RAW/stage2-api-entries.json"
absilent screenshot --full "$SHOTS/stage2-end-state.png"

if [ -d "$S/partials" ]; then cp -f "$S/partials"/*.json "$RAW/" 2>/dev/null; fi
log "raw/: $(ls -1 "$RAW" | tr '\n' ' ')"
log "events.ndjson lines: $(wc -l < "$EV")"
cp -f "$EV" "$E/events-stage2.ndjson"
log "stage2 run note: SKIP_WALKS=${SKIP_WALKS:-false}"
log "== done =="
