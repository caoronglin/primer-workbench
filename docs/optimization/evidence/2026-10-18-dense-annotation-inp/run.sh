#!/bin/bash
# Single-lifetime browser run for the dense-annotation / INP verification.
#
# Runbook constraints (docs/operations/development.md, "agent-browser 浏览器验证
# runbook") and why this file exists as one script:
#   * every Bash call is its own PID namespace, so the agent-browser daemon does
#     not survive between calls -> the whole interaction flow (open, bootstrap,
#     driver, every trusted click/keypress, screenshots, close) must run inside
#     ONE invocation of this script;
#   * this host intermittently returns EAGAIN from fork()/pthread_create(), which
#     amplifies with many short evals -> few long evals (the page flow runs as a
#     floating promise and reports through the local collector);
#   * custom combobox triggers live inside a <label>: a synthetic .click() opens
#     and immediately closes the popover, so those are TRUSTED clicks driven
#     from here through the page's marker protocol (marker.py);
#   * "提取区域" is clicked synthetically on purpose (see driver.js) — phase 10b
#     re-tests a trusted click of it at the very END, after every artefact has
#     been POSTed, and records whether the renderer survived.
set -uo pipefail

WS=/mnt/data02/T25ronglin/code/primer
AB="$WS/.tool-tmp/ab.sh"
E="$WS/docs/optimization/evidence/2026-10-18-dense-annotation-inp"
PY="$WS/.venv/bin/python"
EV="$E/events.ndjson"
LOG="$E/browser-session.log"
SHOTS="$E/screenshots"
RAW="$E/raw"
PORT=8824
SESSION=denseann
export AGENT_BROWSER_DEFAULT_TIMEOUT=600000

mkdir -p "$SHOTS" "$RAW"
rm -f /tmp/dense-ab-marker-state.json
: > "$EV"
: > "$LOG"

log() { printf '[%s] %s\n' "$(date +%T)" "$*" | tee -a "$LOG"; }
# `ab` echoes the CLI output (the readiness check parses it), `absilent` only
# appends to the session log.
ab() { "$AB" --session "$SESSION" "$@" 2>&1 | tee -a "$LOG"; }
absilent() { "$AB" --session "$SESSION" "$@" >>"$LOG" 2>&1; }
# stdout goes to the caller's redirection, stderr still reaches the log
abraw() { "$AB" --session "$SESSION" "$@" 2>>"$LOG"; }
# everything (stdout + stderr) to the caller's redirection
abfile() { "$AB" --session "$SESSION" "$@" 2>&1; }

# --- open the page -----------------------------------------------------------
log "== close any stale browser (session only: another agent may share the daemon) =="
absilent close
sleep 3

log "== open http://127.0.0.1:${PORT}/#/primer-design =="
ready=0
for i in 1 2 3 4 5 6; do
  absilent open "http://127.0.0.1:${PORT}/#/primer-design"
  absilent wait '[aria-label="参考模板"]'
  href=$(ab eval 'location.href' | tail -1)
  case "$href" in
    *":${PORT}"*) ready=1; log "page ready (attempt $i): $href"; break;;
    *) log "attempt $i not ready: $href"; sleep 5;;
  esac
done
[ "$ready" = 1 ] || { log "FATAL: page never became ready"; absilent close; exit 2; }

# --- instrumentation FIRST, interactions after ------------------------------
log "== bootstrap (PerformanceObserver event+longtask, a11y recorder, markers) =="
"$AB" --session "$SESSION" eval --stdin < "$E/bootstrap.js" >>"$LOG" 2>&1
sleep 1
log "bootstrap said: $(ab eval 'JSON.stringify(window.__D ? {perfOk: window.__D.perfOk, phase: window.__D.phase} : null)' | tail -1)"

log "== driver =="
"$AB" --session "$SESSION" eval --stdin < "$E/driver.js" >>"$LOG" 2>&1

# --- marker loop: perform exactly what the page asks for --------------------
deadline=$(( $(date +%s) + 2400 ))
marks=0
while :; do
  if grep -q '"kind": "final-done"' "$EV"; then log "== driver finished =="; break; fi
  if [ "$(date +%s)" -gt "$deadline" ]; then log "== TIMEOUT waiting for final-done =="; break; fi
  m=$("$PY" "$E/marker.py" next)
  read -r op id arg <<<"$m"
  case "$op" in
    NONE)
      sleep 1
      ;;
    click)
      log "trusted CLICK #$id $arg"
      absilent click "$arg"
      "$PY" "$E/marker.py" mark "$id"
      marks=$((marks+1))
      ;;
    keys)
      log "trusted KEYS #$id: $arg"
      for k in $arg; do absilent press "$k"; sleep 0.4; done
      "$PY" "$E/marker.py" mark "$id"
      marks=$((marks+1))
      ;;
    tabUntil)
      log "trusted TAB WALK #$id up to $arg presses"
      n=0
      while [ "$n" -lt "$arg" ]; do
        absilent press Tab
        n=$((n+1))
        st=$("$PY" "$E/marker.py" focus "$id")
        if [ "$st" != "wait" ]; then log "tabUntil #$id resolved after $n Tab presses: $st"; break; fi
      done
      "$PY" "$E/marker.py" mark "$id"
      marks=$((marks+1))
      ;;
    shot)
      log "screenshot $arg"
      absilent screenshot --full "$SHOTS/$arg.png"
      "$PY" "$E/marker.py" mark "$id"
      marks=$((marks+1))
      ;;
    *)
      log "unknown marker op: $m"
      sleep 1
      ;;
  esac
done
log "markers handled: $marks"

# --- raw dumps (first-hand, not the summary) --------------------------------
log "== raw dumps =="
abraw eval 'JSON.stringify(window.__D.events)' > "$RAW/event-timing-entries.json"
abraw eval 'JSON.stringify(window.__D.longtasks)' > "$RAW/longtask-entries.json"
abraw eval 'JSON.stringify(window.__D.keyLog)' > "$RAW/keyboard-events.json"
abraw eval 'JSON.stringify(window.__D.focusPath)' > "$RAW/focus-path.json"
abraw eval 'JSON.stringify(window.__D.synthetic)' > "$RAW/synthetic-dispatches.json"
abraw eval 'JSON.stringify(window.__D.snapshot ? window.__D.snapshot("end-of-run") : null)' > "$RAW/final-dom-snapshot.json"
absilent screenshot --full "$SHOTS/final-state.png"
log "final snapshot: $(head -c 400 "$RAW/final-dom-snapshot.json")"

# --- phase 10b: is a TRUSTED 提取区域 click survivable on this host? ---------
# Everything is already on disk, so this probe can only add information.
log "== phase 10b: trusted 提取区域 probe (risk: kills the renderer) =="
{
  echo "=== probe start $(date -Is) ==="
  abfile eval "(()=>{const b=Array.from(document.querySelectorAll('button,[role=button]')).find(n=>(n.textContent||'').indexOf('提取区域')>=0);if(!b)return 'button-not-found';b.setAttribute('data-ab-probe','extract');return 'marked:'+b.textContent.trim()})()"
  echo "--- trusted click on 提取区域 ---"
  abfile click '[data-ab-probe="extract"]'
  sleep 10
  echo "--- liveness probe ---"
  abfile eval 'JSON.stringify({href:location.href,title:document.title,features:document.querySelectorAll("[data-feature-id]").length,seqLen:((document.querySelector("#design-sequence")||{}).value||"").length})'
  echo "=== probe end $(date -Is) ==="
} > "$RAW/trusted-extract-probe.txt" 2>&1
log "probe tail: $(tail -6 "$RAW/trusted-extract-probe.txt" | tr '\n' ' ')"

log "== close (this session only) =="
absilent close
log "== done =="
