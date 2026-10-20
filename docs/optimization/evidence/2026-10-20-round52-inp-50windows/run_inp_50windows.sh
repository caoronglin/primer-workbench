#!/bin/bash
# 2026-10-20 INP evidence run with >= 50 interactions AND >= 50 windows.
#
# Why this run exists: the 2026-10-18 lab run produced 106 trusted
# interactions but only 9 interaction windows, so its nearest-rank P98 landed
# on the maximum and `constitutes_inp` was false. A P98 over 9 windows is
# "the worst interaction of this run", not a tail percentile.
# CORRECTION after the run: >=50 windows is a CUSTOM gate, not an INP rule. This run
# spreads trusted interactions over >= 50 windows on purpose: one interaction
# block per window, with a deliberate 5 s idle gap between blocks (the 4 s
# grouping rule needs more than 4 s of quiet time to open a new window).
#
# Why a single invocation: every Bash tool call gets its own PID namespace and
# the agent-browser daemon does not survive between calls, so the backend, the
# page, the interactions and the teardown all have to live inside this script.
#
# Product code is untouched. Writes go to this evidence directory only, plus the
# pre-existing .tool-tmp/real-check/data backend data directory.
#
# Stages (each one persists its own JSON before the next one starts):
#   stage1  CDP channel proven with one Runtime.evaluate
#   stage2  backend + page ready on real B73 data, region extracted
#   stage3  >= 50 windows of trusted interactions, no throttling
#   stage4  the same shape with real CDP CPU + network throttling
#   stage5  web-vitals-flavoured aggregation -> result.json
set -uo pipefail

WS=/mnt/data02/T25ronglin/code/primer
EV="$WS/docs/optimization/evidence/2026-10-20-round52-inp-50windows"
RAW="$EV/raw"
SHOTS="$EV/shots"
PY="$WS/.venv/bin/python"
PORT=8834
DATA="$WS/.tool-tmp/real-check/data"
SESSION=inp50
AB="$WS/.tool-tmp/ab.sh --session $SESSION"
export AGENT_BROWSER_DEFAULT_TIMEOUT=600000
export PATH=/mnt/data02/T25ronglin/.miniforge3/envs/opencode/bin:$PATH

mkdir -p "$RAW" "$SHOTS"
LOG="$RAW/run.log"; : > "$LOG"
BPID=""
say() { echo "### $* ###" | tee -a "$LOG"; }

cleanup() {
  say "cleanup: closing browser session $SESSION and stopping the backend"
  # Only this session is closed; a sibling agent's browser must survive.
  $AB close >/dev/null 2>&1
  if [ -n "$BPID" ] && kill -0 "$BPID" 2>/dev/null; then
    kill "$BPID" 2>/dev/null
    for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$BPID" 2>/dev/null || break; sleep 0.5; done
    kill -9 "$BPID" 2>/dev/null
  fi
  say "cleanup done"
}
trap cleanup EXIT

cd "$WS" || exit 1

# ------------------------------------------------------------------ stage 0
say "STAGE 0 environment fingerprint"
{
  printf '{\n'
  printf '  "generated_at": "%s",\n' "$(date -Is)"
  printf '  "head_commit": "%s",\n' "$(git rev-parse HEAD)"
  printf '  "head_subject": "%s",\n' "$(git log -1 --pretty=%s)"
  printf '  "host": "%s",\n' "$(uname -n)"
  printf '  "kernel": "%s",\n' "$(uname -sr)"
  printf '  "cpu_model": "%s",\n' "$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2- | sed 's/^ //')"
  printf '  "cpu_count": %s,\n' "$(nproc)"
  printf '  "mem_total_kB": %s,\n' "$(awk '/MemTotal/{print $2}' /proc/meminfo)"
  printf '  "python": "%s",\n' "$($PY -V 2>&1 | awk '{print $2}')"
  printf '  "websockets": "%s",\n' "$($PY -c 'import websockets;print(websockets.__version__)')"
  printf '  "chrome_binary": "%s",\n' "/mnt/data02/T25ronglin/.agent-browser/browsers/chrome-154.0.8037.92/chrome"
  printf '  "data_dir": "%s",\n' "$DATA"
  printf '  "data_dir_resolved": "%s",\n' "$(readlink -f "$DATA")"
  printf '  "backend_port": %s,\n' "$PORT"
  printf '  "web_assets_newest_mtime": "%s"\n' "$(find "$WS/primer3/web_assets" -type f -printf '%T@\n' 2>/dev/null | sort -n | tail -1)"
  printf '}\n'
} > "$RAW/env.json"
UPLOADS=$(readlink -f "$WS/primer-data/uploads")
{
  printf '{\n'
  printf '  "uploads": "%s",\n' "$UPLOADS"
  printf '  "file_count": %s,\n' "$(find "$UPLOADS" -type f | wc -l)"
  printf '  "total_bytes": %s,\n' "$(du -sb "$UPLOADS" | cut -f1)"
  printf '  "path_size_sha256": "%s"\n' "$(cd "$UPLOADS" && find . -type f -printf '%p:%s\n' | sort | sha256sum | cut -d' ' -f1)"
  printf '}\n'
} > "$RAW/dataset.json"
head -c 600 "$RAW/env.json" | tee -a "$LOG"; echo
cat "$RAW/dataset.json" | tee -a "$LOG"

# ------------------------------------------------------------------ stage 1
say "STAGE 1 backend on 127.0.0.1:$PORT (real data $DATA)"
if [ ! -d "$DATA/uploads" ] && [ ! -L "$DATA/uploads" ]; then
  say "FATAL: $DATA/uploads missing"; exit 2
fi
PRIMER_DATA_DIR="$DATA" PRIMER_WEB_HOST=127.0.0.1 PRIMER_WEB_PORT=$PORT \
  nohup $PY -m primer3.web > "$RAW/backend.log" 2>&1 &
BPID=$!
say "backend pid=$BPID"
HEALTH=000
for i in $(seq 1 90); do
  HEALTH=$(curl -s -o "$RAW/health.json" -w '%{http_code}' "http://127.0.0.1:$PORT/api/v1/health" 2>/dev/null)
  [ "$HEALTH" = "200" ] && break
  kill -0 "$BPID" 2>/dev/null || break
  sleep 2
done
say "GET /api/v1/health -> $HEALTH (attempt $i)"
if [ "$HEALTH" != "200" ]; then
  say "FATAL: backend not healthy; see raw/backend.log"
  tail -30 "$RAW/backend.log" | tee -a "$LOG"
  exit 3
fi
cat "$RAW/health.json" | tee -a "$LOG"; echo

say "STAGE 1 open the page"
rm -f "$WS/.tool-tmp/xdg-runtime/agent-browser/$SESSION".* 2>/dev/null
$AB open "http://127.0.0.1:$PORT/#/primer-design" > "$RAW/open.out" 2> "$RAW/open.err"
say "open rc=$?"
tail -3 "$RAW/open.err" | grep -v -- '--args ignored' | tee -a "$LOG" || true

say "STAGE 1 get cdp-url"
CDP_RAW=$($AB get cdp-url 2>&1)
printf '%s\n' "$CDP_RAW" > "$RAW/cdp-url.txt"
CDP_URL=$(printf '%s' "$CDP_RAW" | grep -o 'ws://[^[:space:]"]*' | head -1)
say "cdp url = ${CDP_URL:0:60}..."
if [ -z "${CDP_URL:-}" ]; then
  say "FATAL: no cdp-url"; printf '%s\n' "$CDP_RAW" | tee -a "$LOG"; exit 4
fi

say "STAGE 1 prove the CDP channel with one Runtime.evaluate"
CDP_URL="$CDP_URL" PREFER="127.0.0.1:$PORT" EV="$EV" OUT="$RAW/stage1-cdp-check.json" $PY - <<'PYEOF' 2>&1 | tee -a "$LOG"
import asyncio, json, os, sys, time
sys.path.insert(0, os.environ["EV"])
from cdp_client import CDP, CDPError, open_page_session, parse_cdp_url

async def main():
    browser_ws = parse_cdp_url(os.environ["CDP_URL"])
    out = {
        "stage": "stage1-cdp-check",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "browser_endpoint": browser_ws,
    }

    # 1. what the raw browser endpoint can and cannot do.  This is the failure
    #    that cost attempt 1: browser-level domains answer, page-level ones do
    #    not, and the error is only visible if you ask for them.
    try:
        async with CDP(browser_ws) as raw:
            ver = await raw.send("Browser.getVersion")
            out["browser_endpoint_Browser_getVersion"] = {
                "ok": True, "product": ver.get("product"),
                "protocolVersion": ver.get("protocolVersion")}
            try:
                await raw.evaluate("1+1")
                out["browser_endpoint_Runtime_evaluate"] = {"ok": True,
                    "why_it_matters": "unexpected: page domains answered on the browser endpoint"}
            except Exception as exc:
                out["browser_endpoint_Runtime_evaluate"] = {
                    "ok": False, "error": f"{type(exc).__name__}: {exc}"}
    except Exception as exc:
        out["browser_endpoint_error"] = f"{type(exc).__name__}: {exc}"

    # 2. the connection the run actually uses.
    try:
        cdp, where = await open_page_session(browser_ws, prefer=os.environ["PREFER"])
        async with cdp:
            out["page_target"] = where
            out["Page_enable_ok"] = True
            val = await cdp.evaluate(
                "JSON.stringify({sum:1+1,url:location.href,title:document.title,"
                "features:document.querySelectorAll('[data-feature-id]').length,"
                "ts:Math.round(performance.now())})")
            out["runtime_evaluate"] = {"ok": True, "value": json.loads(val) if val else None}
            out["ok"] = True
    except Exception as exc:
        out["ok"] = False
        out["error"] = f"{type(exc).__name__}: {exc}"

    with open(os.environ["OUT"], "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out.get("ok") else 1

raise SystemExit(asyncio.run(main()))
PYEOF
if ! grep -q '"ok": *true' "$RAW/stage1-cdp-check.json" 2>/dev/null; then
  say "FATAL: stage1 could not open a page CDP session; see raw/stage1-cdp-check.json"
  exit 5
fi

# ------------------------------------------------------------------ stage 2
# EV <tag>  — JS on stdin, booted with boot.js first.  The `;` matters: boot.js
# ends in a bare `})()` and the next statement starts with `(`.
EV() {
  local tag="$1"
  { cat "$EV/boot.js"; echo ";"; cat; } | $AB eval --stdin > "$RAW/eval-$tag.out" 2> "$RAW/eval-$tag.err"
  local rc=$?
  cp -f "$RAW/eval-$tag.out" "$RAW/$tag.json" 2>/dev/null
  echo "-- eval $tag rc=$rc --" | tee -a "$LOG"
  head -c 1400 "$RAW/$tag.json" 2>/dev/null | tee -a "$LOG"; echo
  grep -v -- '--args ignored' "$RAW/eval-$tag.err" | tail -4 | tee -a "$LOG" || true
  return $rc
}

say "STAGE 2 one eval: boot -> B73 template -> coordinate switch -> chr1 -> 1000000 -> synthetic 提取区域 -> wait"
EV stage2 <<'JSEOF'
(async () => {
  const out = { stage: 'stage2-setup', t0: Math.round(performance.now()) };
  const mounted = await window.__wf(() => document.querySelector('[aria-label="参考模板"]'), 180000);
  out.appMounted = !!mounted;
  if (!mounted) return out;

  // --- reference template -> the B73 entry of the template catalog
  const trig = document.querySelector('[aria-label="参考模板"]');
  trig.click();
  const opts = await window.__wf(() => {
    const o = [...document.querySelectorAll('[role="option"]')];
    return o.length ? o : null;
  }, 30000);
  out.templateOptionCount = (opts || []).length;
  const labels = (opts || []).map((o) => (o.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 80));
  let hit = null;
  (opts || []).forEach((o, i) => { if (!hit && /b73/i.test(labels[i])) { o.click(); hit = labels[i]; } });
  out.templateMatched = hit;
  out.templateOptions = labels.slice(0, 24);
  await window.__wf(() => {
    const b = [...document.querySelectorAll('button')].map((x) => (x.innerText || '').trim());
    return b.some((x) => /b73/i.test(x)) ? b.filter(Boolean).slice(0, 8) : null;
  }, 240000, 400);
  document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  document.body.click();

  // --- 按染色体坐标设计 -> ON
  const sw = document.querySelector('[role="switch"][aria-label="按染色体坐标设计"]');
  out.switchFound = !!sw;
  if (sw && sw.getAttribute('aria-checked') !== 'true') sw.click();
  out.coordinateControls = await window.__wf(() => {
    const s = document.querySelector('#coordinate-seqid');
    const p = document.querySelector('#coordinate-position');
    return (s && p) ? { seqidTag: s.tagName, posTag: p.tagName } : null;
  }, 90000);

  // --- chr1
  const seq = document.querySelector('#coordinate-seqid');
  let picked = null;
  if (seq) {
    seq.click();
    let so = await window.__wf(() => {
      const o = [...document.querySelectorAll('[role="option"]')];
      return o.length ? o : null;
    }, 20000);
    if (!so && seq.tagName === 'INPUT') {
      const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
      set.call(seq, 'chr1'); seq.dispatchEvent(new Event('input', { bubbles: true }));
      so = await window.__wf(() => {
        const o = [...document.querySelectorAll('[role="option"]')];
        return o.length ? o : null;
      }, 20000);
    }
    out.seqidOptionCount = (so || []).length;
    (so || []).forEach((o) => { const t = (o.innerText || '').trim(); if (!picked && /^chr1$/i.test(t)) { o.click(); picked = t; } });
  }
  out.chr1Selected = picked;

  // --- #coordinate-position = 1000000 through the native setter + input/change
  const pos = document.querySelector('#coordinate-position');
  if (pos) {
    const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
    set.call(pos, '1000000');
    pos.dispatchEvent(new Event('input', { bubbles: true }));
    pos.dispatchEvent(new Event('change', { bubbles: true }));
  }
  await new Promise((r) => setTimeout(r, 800));
  out.position = pos ? pos.value : null;

  // --- 提取区域: SYNTHETIC click ON PURPOSE.  A trusted click on this button
  // crashes the renderer under host thread pressure, and synthetic input
  // never reaches Event Timing, so this step can contribute a long task but
  // can never be mistaken for an interaction.
  const btn = await window.__wf(() =>
    [...document.querySelectorAll('button')].find((x) => (x.innerText || '').trim() === '提取区域') || null, 90000);
  out.extractFound = !!btn;
  out.extractDisabled = btn ? btn.disabled : null;
  if (btn && !btn.disabled) btn.click();

  // --- wait for the extraction to land
  const t0 = performance.now();
  const ready = await window.__wf(() => {
    const s = document.querySelector('#design-sequence');
    const f = document.querySelectorAll('[data-feature-id]').length;
    const len = s ? (s.value || '').length : 0;
    return (len > 500 && f > 0) ? { seqLen: len, features: f } : null;
  }, 600000, 500);
  const s = document.querySelector('#design-sequence');
  const trig2 = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  out.ok = !!ready;
  out.extractWaitMs = Math.round(performance.now() - t0);
  out.seqLen = s ? (s.value || '').length : 0;
  out.features = document.querySelectorAll('[data-feature-id]').length;
  out.typeComboboxPresent = !!trig2;
  out.typeComboboxValue = trig2 ? trig2.getAttribute('data-select-value') : null;
  out.nativeSelectPresent = !!document.querySelector('select[aria-label="注释类型"]');
  out.featurePageSummary = (document.querySelector('[data-testid="feature-page-summary"]') || {}).textContent || null;
  out.repeatSummary = (document.querySelector('[data-testid="repeat-page-summary"]') || {}).textContent || null;
  out.t1 = Math.round(performance.now());
  return out;
})()
JSEOF

if ! grep -q '"ok": *true' "$RAW/stage2.json" 2>/dev/null; then
  say "STAGE 2 FAILED: extraction never completed; raw/stage2.json kept"
  exit 6
fi
say "STAGE 2 ready"

# ------------------------------------------------------------------ stage 3
say "STAGE 3 normal scenario, spread over >= 50 interaction windows (no throttling)"
# --block-size 1 puts ONE round in each interaction window and --block-gap-s 5
# leaves more than the 4 s of quiet time the grouping rule needs to open the
# next one. 70 rounds therefore give ~70 windows and ~130 trusted clicks.
$PY "$EV/lab_inp.py" --cdp-url "$CDP_URL" --scenario normal-50-windows \
  --out "$RAW/stage3-entries.json" --rounds-out "$RAW/stage3-rounds.jsonl" \
  --filter-rounds 55 --select-rounds 10 --help-rounds 0 --zoom-rounds 5 \
  --block-size 1 --block-gap-s 5 \
  --shot-open-listbox "$SHOTS/annotation-type-listbox.png" \
  --shot "$SHOTS/normal-end.png" > "$RAW/stage3-summary.json" 2> "$RAW/stage3.err"
say "stage3 rc=$?"
cat "$RAW/stage3-summary.json" | tee -a "$LOG"; echo
tail -5 "$RAW/stage3.err" | tee -a "$LOG"

# ------------------------------------------------------------------ stage 4
say "STAGE 4a throttle probe: identical short round sequence, no throttling"
$PY "$EV/lab_inp.py" --cdp-url "$CDP_URL" --scenario throttle-probe-normal \
  --out "$RAW/stage4a-probe-normal.json" --rounds-out "$RAW/stage4a-rounds.jsonl" \
  --filter-rounds 4 --select-rounds 0 --help-rounds 0 --zoom-rounds 0 \
  --block-size 4 --block-gap-s 0 > "$RAW/stage4a-summary.json" 2> "$RAW/stage4a.err"
say "stage4a rc=$?"
cat "$RAW/stage4a-summary.json" | tee -a "$LOG"; echo

say "STAGE 4b throttle probe: the SAME round sequence with CPU 4x + RTT 50ms / 10 Mbps"
$PY "$EV/lab_inp.py" --cdp-url "$CDP_URL" --scenario throttle-probe-throttled \
  --out "$RAW/stage4b-probe-throttled.json" --rounds-out "$RAW/stage4b-rounds.jsonl" \
  --filter-rounds 4 --select-rounds 0 --help-rounds 0 --zoom-rounds 0 \
  --block-size 4 --block-gap-s 0 \
  --cpu-rate 4 --latency-ms 50 --mbps 10 > "$RAW/stage4b-summary.json" 2> "$RAW/stage4b.err"
say "stage4b rc=$?"
cat "$RAW/stage4b-summary.json" | tee -a "$LOG"; echo
tail -5 "$RAW/stage4b.err" | tee -a "$LOG"

say "STAGE 4c throttled scenario, same >= 50 window shape (throttling is still applied)"
$PY "$EV/lab_inp.py" --cdp-url "$CDP_URL" --scenario throttled-50-windows \
  --out "$RAW/stage4-entries.json" --rounds-out "$RAW/stage4-rounds.jsonl" \
  --filter-rounds 55 --select-rounds 10 --help-rounds 0 --zoom-rounds 5 \
  --block-size 1 --block-gap-s 5 \
  --cpu-rate 4 --latency-ms 50 --mbps 10 \
  --shot "$SHOTS/throttled-end.png" > "$RAW/stage4-summary.json" 2> "$RAW/stage4.err"
say "stage4 rc=$?"
cat "$RAW/stage4-summary.json" | tee -a "$LOG"; echo
tail -5 "$RAW/stage4.err" | tee -a "$LOG"

# ------------------------------------------------------------------ stage 5
say "STAGE 5 aggregate (web-vitals flavour) -> result.json"
ENTRY_ARGS=()
for f in "$RAW/stage3-entries.json" "$RAW/stage4-entries.json" \
         "$RAW/stage4a-probe-normal.json" "$RAW/stage4b-probe-throttled.json"; do
  if [ -s "$f" ]; then ENTRY_ARGS+=(--entries "$f"); else say "missing payload: $f"; fi
done
if [ ${#ENTRY_ARGS[@]} -eq 0 ]; then
  say "FATAL: no lab_inp payload to aggregate"
else
  $PY "$EV/analyze_inp.py" "${ENTRY_ARGS[@]}" \
    --env "$RAW/env.json" --out "$EV/result.json" 2>&1 | tee -a "$LOG"
fi

say "RUN COMPLETE"
ls -la "$RAW" | tee -a "$LOG"
exit 0
