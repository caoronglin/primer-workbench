#!/bin/bash
# Evidence run: 注释类型 (annotation-type) combobox keyboard accessibility +
# multi-round TRUSTED-interaction INP proxy, on a real B73 Chromium page.
#
# Everything (backend + browser) runs inside THIS single invocation, because each
# Bash tool call gets its own PID namespace and the agent-browser daemon does not
# survive between calls.
#
# Product code is untouched. Writes go to this evidence directory only
# (plus the pre-existing .tool-tmp/real-check/data backend data dir).
set -uo pipefail

WS=/mnt/data02/T25ronglin/code/primer
EV="$WS/docs/optimization/evidence/2026-10-18-browser-keyboard-inp"
# LOGSUBDIR lets a re-run write somewhere else: a sibling agent rewrote this
# evidence directory twice mid-run, which silently voided a whole evidence pass.
# An absolute path keeps the raw logs out of the contested tree entirely.
case "${LOGSUBDIR:-logs}" in
  /*) J="${LOGSUBDIR}" ;;
  *)  J="$EV/${LOGSUBDIR}" ;;
esac
mkdir -p "$J" "$EV/shots"
LOG="$J/flow.log"; : > "$LOG"; : > "$J/wall.jsonl"
cd "$WS" || exit 1

# Region extraction on real B73 is slow (10-15 s per features request in the
# sibling rounds); give every browser call a generous ceiling.
export AGENT_BROWSER_DEFAULT_TIMEOUT=600000

AB=".tool-tmp/ab.sh --session kb"
PORT=8824
DATA="$WS/.tool-tmp/real-check/data"
# How many trusted Tab presses the walk may spend before giving up. The first
# run stopped at 40; the context map puts every drawn feature row in the tab
# order, so the combobox sits far deeper than 40 stops.
TAB_LIMIT="${TAB_LIMIT:-40}"

say() { echo "### $* ###" >>"$LOG"; echo "### $* ###"; }

# T <tag> <cmd...> — run one command, record wall clock (ms) + exit code.
T() {
  local tag="$1"; shift
  local t0 t1 rc
  t0=$(date +%s%N)
  "$@" >"$J/$tag.out" 2>"$J/$tag.err"
  rc=$?
  t1=$(date +%s%N)
  printf '{"tag":"%s","rc":%s,"wall_ms":%s}\n' "$tag" "$rc" "$(( (t1-t0)/1000000 ))" >> "$J/wall.jsonl"
  return $rc
}

# ---------------------------------------------------------------- boot (page JS)
# Prepended to every eval: observers + helpers self-heal after any navigation.
cat > "$EV/boot.js" <<'JSBOOT'
if (typeof window.__wf !== 'function') {
  window.__wf = async (fn, ms, step = 200) => {
    const t0 = Date.now();
    for (;;) {
      let v; try { v = fn(); } catch (e) { v = null; }
      if (v) return v;
      if (Date.now() - t0 > ms) return null;
      await new Promise(r => setTimeout(r, step));
    }
  };
}
if (!window.__R) window.__R = { steps: [], errors: [], marks: [] };
if (typeof window.__M !== 'function') {
  // Phase boundaries, stamped with page-relative performance.now() so every
  // Event Timing entry can be attributed to a phase afterwards.
  window.__M = (k) => { window.__R.marks.push({ k: k, t: +performance.now().toFixed(1) }); };
}
if (!window.__P) {
  window.__P = { events: [], longtasks: [], eventsSupported: null, longtaskSupported: null };
  // Chromium Event Timing reports TRUSTED input only: events synthesized with
  // el.click() / dispatchEvent() from JS never appear here.
  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) {
        window.__P.events.push({
          name: e.name, startTime: +e.startTime.toFixed(1), duration: +e.duration.toFixed(1),
          processingStart: +e.processingStart.toFixed(1), processingEnd: +e.processingEnd.toFixed(1),
          interactionId: e.interactionId,
          target: (e.target && (e.target.id || (e.target.getAttribute && e.target.getAttribute('aria-label')) || e.target.tagName)) || null
        });
      }
    }).observe({ type: 'event', durationThreshold: 16, buffered: true });
    window.__P.eventsSupported = true;
  } catch (e) { window.__P.eventsSupported = 'ERR ' + e; }
  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) {
        window.__P.longtasks.push({
          startTime: +e.startTime.toFixed(1), duration: +e.duration.toFixed(1), name: e.name
        });
      }
    }).observe({ type: 'longtask', buffered: true });
    window.__P.longtaskSupported = true;
  } catch (e) { window.__P.longtaskSupported = 'ERR ' + e; }
}
// Tag the option row whose label matches a round key, so the following
// `ab.sh click '[role=option][data-ab-opt=...]'` is a trusted pointer click.
window.__tagOpt = (key) => {
  const opts = [...document.querySelectorAll('[role="option"]')];
  const txt = (o) => (o.innerText || '').replace(/\s+/g, ' ').trim();
  // Keys are lower-cased here because the round driver may pass "CDS"/"mRNA";
  // a missing rule silently yields found:false and voids the round.
  const rules = {
    exon: /^exon\b/i, cds: /\bcds\b/i, gene: /^gene\b/i, mrna: /^mrna\b/i,
    all: /^全部|^all\b/i
  };
  const re = rules[String(key).toLowerCase()];
  let hit = null;
  opts.forEach((o) => { const t = txt(o); if (!hit && re && re.test(t)) hit = o; });
  if (!hit && key === 'all' && opts.length) hit = opts[0];
  opts.forEach((o) => o.removeAttribute('data-ab-opt'));
  if (hit) hit.setAttribute('data-ab-opt', String(key));
  // Geometry proof: options below the listbox's scroll clip are NOT hit-testable
  // at their layout position, so a trusted click there lands on whatever is
  // painted underneath and silently only closes the menu.
  const lb = document.querySelector('[role="listbox"]');
  const lbR = lb ? lb.getBoundingClientRect() : null;
  const hitR = hit ? hit.getBoundingClientRect() : null;
  const fullyInsideListboxClip = !!(lbR && hitR)
    && hitR.top >= lbR.top - 1 && hitR.bottom <= lbR.bottom + 1
    && hitR.height > 0;
  return {
    key: key, ruleFound: !!re, found: !!hit, optionCount: opts.length,
    label: hit ? txt(hit).slice(0, 60) : null,
    fully_inside_listbox_clip: fullyInsideListboxClip,
    listbox_rect: lbR ? { top: +lbR.top.toFixed(1), bottom: +lbR.bottom.toFixed(1), height: +lbR.height.toFixed(1) } : null,
    target_rect: hitR ? { top: +hitR.top.toFixed(1), bottom: +hitR.bottom.toFixed(1), height: +hitR.height.toFixed(1) } : null,
    options: opts.map((o, i) => ({ i: i, text: txt(o).slice(0, 44), selected: o.getAttribute('aria-selected') }))
  };
};
JSBOOT

# EV <tag>  — JS on stdin; output kept at logs/<tag>.json (plus short echo).
EV() {
  local tag="$1" i rc
  for i in 1 2 3; do
    { cat "$EV/boot.js"; cat; } | T "eval-$tag" $AB eval --stdin
    rc=$?
    [ $rc -eq 0 ] && break
    if grep -qi "timed out" "$J/eval-$tag.err"; then sleep 5; continue; fi
    break
  done
  cp -f "$J/eval-$tag.out" "$J/$tag.json" 2>/dev/null
  echo "-- eval $tag rc=$rc --"; head -c 1200 "$J/$tag.json" 2>/dev/null; echo
}

# ================================================================ 1. backend
say "STEP 1 start backend on :$PORT with real B73 data ($DATA)"
if [ -d "$DATA/uploads" ] || [ -L "$DATA/uploads" ]; then
  echo "uploads -> $(readlink -f "$DATA/uploads")" | tee -a "$LOG"
else
  echo "FATAL: $DATA/uploads missing" | tee -a "$LOG"
fi
PRIMER_DATA_DIR="$DATA" PRIMER_WEB_HOST=127.0.0.1 PRIMER_WEB_PORT=$PORT \
  nohup .venv/bin/python -m primer3.web > "$J/backend.log" 2>&1 &
BPID=$!
echo "backend pid=$BPID" | tee -a "$LOG"
HEALTH=000
for i in $(seq 1 90); do
  HEALTH=$(curl -s -o "$J/health.json" -w '%{http_code}' "http://127.0.0.1:$PORT/api/v1/genomes" 2>/dev/null)
  [ "$HEALTH" = "200" ] && break
  kill -0 "$BPID" 2>/dev/null || break
  sleep 2
done
say "STEP 1 health GET /api/v1/genomes -> $HEALTH (attempt $i)"
[ "$HEALTH" = "200" ] || echo "BACKEND_NOT_HEALTHY" | tee -a "$LOG"

# ================================================================ 2. open + extract
say "STEP 2 open page (session kb)"
rm -f .tool-tmp/xdg-runtime/agent-browser/*.sock .tool-tmp/xdg-runtime/agent-browser/*.pid 2>/dev/null
$AB close --all >/dev/null 2>&1
T open $AB open "http://127.0.0.1:$PORT/#/primer-design"
T open-err sh -c "grep -v -- '--args ignored' $J/open.err | tail -5 | tee -a $LOG"

say "STEP 2z boot self-check (a boot.js syntax error would silently void every later eval)"
if command -v node >/dev/null 2>&1; then node --check "$EV/boot.js" 2>>"$J/bootcheck.err" || echo "node --check FAILED" | tee -a "$LOG"; fi
EV boot-check <<'JSEOF'
(() => ({
  boot: typeof window.__wf === 'function' && typeof window.__tagOpt === 'function' && !!window.__P,
  eventsObserver: window.__P ? window.__P.eventsSupported : null,
  longtaskObserver: window.__P ? window.__P.longtaskSupported : null,
  userAgent: navigator.userAgent
}))()
JSEOF
if ! grep -q '"boot": *true' "$J/boot-check.json" 2>/dev/null; then
  echo "FATAL: boot.js did not install; see logs/eval-boot-check.err" | tee -a "$LOG"
  tail -5 "$J/eval-boot-check.err" 2>/dev/null | tee -a "$LOG"
  $AB close --all >/dev/null 2>&1; kill "$BPID" 2>/dev/null
  exit 2
fi

say "STEP 2a one long eval: observers -> B73 template -> coordinate switch -> chr1 -> 1000000 -> synthetic 提取区域"
EV setup <<'JSEOF'
(async () => {
  const R = window.__R; const out = {};
  const mounted = await window.__wf(() => document.querySelector('[aria-label="参考模板"]'), 180000);
  out.appMounted = !!mounted;
  if (!mounted) return out;
  window.__M('setup_start');

  // --- reference template -> the B73 entry in the template catalog
  const trig = document.querySelector('[aria-label="参考模板"]');
  trig.click();
  const opts = await window.__wf(() => {
    const o = [...document.querySelectorAll('[role="option"]')];
    return o.length ? o : null;
  }, 30000);
  out.templateOptionCount = (opts || []).length;
  const labels = (opts || []).map((o) => (o.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 80));
  let hit = null;
  (opts || []).forEach((o, i) => {
    if (!hit && /b73/i.test(labels[i])) { o.click(); hit = labels[i]; }
  });
  out.templateMatched = hit;
  out.templateOptions = labels.slice(0, 24);
  window.__M('template_selected');
  await window.__wf(() => {
    const b = [...document.querySelectorAll('button')].map((x) => (x.innerText || '').trim());
    return b.some((x) => /b73/i.test(x)) ? b.filter(Boolean).slice(0, 8) : null;
  }, 240000, 400);
  document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  document.body.click();

  // --- 按染色体坐标设计 switch ON
  const sw = document.querySelector('[role="switch"][aria-label="按染色体坐标设计"]');
  out.switchFound = !!sw;
  if (sw && sw.getAttribute('aria-checked') !== 'true') sw.click();
  const ctrl = await window.__wf(() => {
    const s = document.querySelector('#coordinate-seqid');
    const p = document.querySelector('#coordinate-position');
    return (s && p) ? { seqidTag: s.tagName, posTag: p.tagName } : null;
  }, 90000);
  out.coordinateControls = ctrl;
  window.__M('coordinate_on');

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
    (so || []).forEach((o) => {
      const t = (o.innerText || '').trim();
      if (!picked && /^chr1$/i.test(t)) { o.click(); picked = t; }
    });
  }
  out.chr1Selected = picked;
  window.__M('chr1');

  // --- position 1000000 through the native value setter + input/change
  const pos = document.querySelector('#coordinate-position');
  if (pos) {
    const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
    set.call(pos, '1000000');
    pos.dispatchEvent(new Event('input', { bubbles: true }));
    pos.dispatchEvent(new Event('change', { bubbles: true }));
  }
  await new Promise((r) => setTimeout(r, 600));
  out.position = pos ? pos.value : null;

  // --- 提取区域: SYNTHETIC click on purpose (a trusted click on this button
  // crashes the renderer under host thread pressure; synthetic input never
  // shows up in Event Timing, so this step contributes long tasks only).
  const btn = await window.__wf(() => {
    const b = [...document.querySelectorAll('button')].find((x) => (x.innerText || '').trim() === '提取区域');
    return b || null;
  }, 90000);
  out.extractFound = !!btn;
  out.extractDisabled = btn ? btn.disabled : null;
  window.__M('extract_synthetic_click');
  if (btn && !btn.disabled) btn.click();
  return out;
})()
JSEOF

say "STEP 2b wait for #design-sequence>500 AND [data-feature-id]>0"
EV extract-wait <<'JSEOF'
(async () => {
  const t0 = performance.now();
  const r = await window.__wf(() => {
    const s = document.querySelector('#design-sequence');
    const f = document.querySelectorAll('[data-feature-id]').length;
    const len = s ? (s.value || '').length : 0;
    return (len > 500 && f > 0) ? { seqLen: len, features: f } : null;
  }, 600000, 500);
  const s = document.querySelector('#design-sequence');
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  const out = {
    ok: !!r, waitedMs: Math.round(performance.now() - t0),
    seqLen: s ? (s.value || '').length : 0,
    featuresNow: document.querySelectorAll('[data-feature-id]').length,
    nativeSelectPresent: !!document.querySelector('select[aria-label="注释类型"]'),
    typeComboboxPresent: !!trig,
    typeComboboxText: trig ? (trig.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 60) : null,
    typeComboboxValue: trig ? trig.getAttribute('data-select-value') : null,
    repeatSummary: (document.querySelector('[data-testid="repeat-page-summary"]') || {}).textContent || null,
    featurePageSummary: (document.querySelector('[data-testid="feature-page-summary"]') || {}).textContent || null,
    windowStat: (document.querySelector('[data-testid="context-hint"]') || {}).textContent || null
  };
  window.__R.extractOk = out.ok;
  window.__M('extract_ready');
  return out;
})()
JSEOF

say "STEP 2c scroll the 注释类型 combobox into view"
$AB scrollintoview '[role="combobox"][aria-label="注释类型"]' >"$J/scroll.out" 2>"$J/scroll.err"

# ================================================================ 3. keyboard track
say "STEP 3a reset focus to <body> and compute the theoretical tab index"
EV tab-prep <<'JSEOF'
(() => {
  const a = document.activeElement;
  if (a && a.blur) a.blur();
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  const sel = 'a[href], button:not([disabled]), input:not([disabled]):not([type=hidden]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  const all = [...document.querySelectorAll(sel)].filter((e) => {
    if (e.tabIndex < 0) return false;
    const r = e.getBoundingClientRect();
    const cs = getComputedStyle(e);
    if (cs.display === 'none' || cs.visibility === 'hidden') return false;
    return r.width > 0 || r.height > 0 || cs.display === 'contents';
  });
  const idx = all.indexOf(trig);
  return {
    activeAfterBlur: document.activeElement === document.body ? 'BODY' : (document.activeElement && document.activeElement.tagName),
    focusableCount: all.length,
    typeComboboxDomTabIndex: idx,
    eventsSoFar: window.__P.events.length,
    eventsSupported: window.__P.eventsSupported,
    longtaskSupported: window.__P.longtaskSupported
  };
})()
JSEOF

say "STEP 3b press Tab (trusted) until focus lands on the 注释类型 combobox (max ${TAB_LIMIT})"
: > "$J/tabwalk.jsonl"
REACHED=0
for n in $(seq 1 "$TAB_LIMIT"); do
  T "press-tab-$n" $AB press Tab
  # unquoted heredoc: $n expands into the returned object.
  EV "tab-$n" <<JSEOF
(() => {
  const a = document.activeElement;
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  const d = (e) => e ? {
    tag: e.tagName, id: e.id || null,
    role: e.getAttribute ? e.getAttribute('role') : null,
    ariaLabel: e.getAttribute ? (e.getAttribute('aria-label') || '').slice(0, 50) : null,
    inputType: e.getAttribute ? e.getAttribute('type') : null,
    text: (e.innerText || e.value || '').replace(/\s+/g, ' ').trim().slice(0, 40),
    isTypeCombobox: e === trig
  } : null;
  return {
    tab: $n,
    active: d(a),
    activeIsBody: a === document.body,
    ariaExpanded: trig ? trig.getAttribute('aria-expanded') : null,
    listboxOpen: !!document.querySelector('[role="listbox"]'),
    optionCount: document.querySelectorAll('[role="option"]').length,
    reached: a === trig
  };
})()
JSEOF
  cat "$J/tab-$n.json" >> "$J/tabwalk.jsonl" 2>/dev/null
  if grep -q '"reached": *true' "$J/tab-$n.json" 2>/dev/null; then
    REACHED=$n; say "STEP 3b REACHED the 注释类型 combobox after $n trusted Tab presses"; break
  fi
done
[ "$REACHED" -eq 0 ] && say "STEP 3b NOT REACHED after $TAB_LIMIT Tab presses (evidence recorded)"
printf '{"tabCount":%s,"reached":%s,"tabLimit":%s}\n' \
  "$([ "$REACHED" -gt 0 ] && echo "$REACHED" || echo "$TAB_LIMIT")" \
  "$([ "$REACHED" -gt 0 ] && echo true || echo false)" "$TAB_LIMIT" > "$J/tabresult.json"

say "STEP 3c keyboard open: trusted ArrowDown on the focused trigger"
T press-arrowdown-open $AB press ArrowDown
EV kbd-open <<'JSEOF'
(async () => {
  await new Promise((r) => setTimeout(r, 300));
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  const a = document.activeElement;
  const listbox = document.querySelector('[role="listbox"]');
  const act = trig ? trig.getAttribute('aria-activedescendant') : null;
  const actEl = act ? document.getElementById(act) : null;
  const out = {
    ariaExpanded: trig ? trig.getAttribute('aria-expanded') : null,
    listboxPresent: !!listbox,
    listboxId: listbox ? listbox.id : null,
    optionCount: document.querySelectorAll('[role="option"]').length,
    options: [...document.querySelectorAll('[role="option"]')].map((o, i) => ({
      i: i, id: o.id || null, text: (o.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 44),
      selected: o.getAttribute('aria-selected')
    })),
    triggerAriaActiveDescendant: act,
    activeElement: a ? {
      tag: a.tagName, role: a.getAttribute('role'), placeholder: a.getAttribute('placeholder'),
      ariaLabel: a.getAttribute('aria-label'), id: a.id || null,
      isTrigger: a === trig,
      inListbox: !!listbox && listbox.contains(a)
    } : null,
    activeOption: actEl ? { id: actEl.id, text: (actEl.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 44), selected: actEl.getAttribute('aria-selected') } : null
  };
  window.__M('kbd_open');
  return out;
})()
JSEOF
T shot-kbd-open $AB screenshot "$EV/shots/01-keyboard-open-combobox.png"

say "STEP 3d keyboard select: trusted Enter"
T press-enter $AB press Enter
EV kbd-enter <<'JSEOF'
(async () => {
  await new Promise((r) => setTimeout(r, 1500));
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  const a = document.activeElement;
  const out = {
    ariaExpanded: trig ? trig.getAttribute('aria-expanded') : null,
    selectedValue: trig ? trig.getAttribute('data-select-value') : null,
    triggerText: trig ? (trig.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 60) : null,
    filterChip: (document.querySelector('[data-testid="feature-type-filter-chip"]') || {}).textContent || null,
    featuresNow: document.querySelectorAll('[data-feature-id]').length,
    focusReturnedToTrigger: a === trig,
    activeElement: a ? { tag: a.tagName, role: a.getAttribute('role'), isTrigger: a === trig } : null,
    listboxOpen: !!document.querySelector('[role="listbox"]')
  };
  window.__R.kbdEnter = out;
  window.__M('kbd_enter');
  return out;
})()
JSEOF

say "STEP 3e keyboard dismiss: trusted ArrowDown (reopen) then Escape"
T press-arrowdown-2 $AB press ArrowDown
EV kbd-reopen <<'JSEOF'
(async () => {
  await new Promise((r) => setTimeout(r, 300));
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  return {
    ariaExpanded: trig ? trig.getAttribute('aria-expanded') : null,
    optionCount: document.querySelectorAll('[role="option"]').length,
    activeElementIsTrigger: document.activeElement === trig
  };
})()
JSEOF
T press-escape $AB press Escape
EV kbd-escape <<'JSEOF'
(async () => {
  await new Promise((r) => setTimeout(r, 400));
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  const a = document.activeElement;
  const out = {
    ariaExpanded: trig ? trig.getAttribute('aria-expanded') : null,
    listboxOpen: !!document.querySelector('[role="listbox"]'),
    focusReturnedToTrigger: a === trig,
    activeElement: a ? { tag: a.tagName, role: a.getAttribute('role'), isTrigger: a === trig,
      ariaLabel: a.getAttribute('aria-label') } : null,
    selectedValueKept: trig ? trig.getAttribute('data-select-value') : null,
    featuresNow: document.querySelectorAll('[data-feature-id]').length
  };
  window.__R.kbdEscape = out;
  window.__M('kbd_escape');
  return out;
})()
JSEOF
say "STEP 3 keyboard track done"

# ------------------------------------------------------- optional extra probes
# EXTRA_KEYBOARD=1: settle two questions the first pass left open
#   (a) can Enter commit a NON-default type, or only the default "全部"?
#   (b) where does focus land after Escape, and is an auto-opened ContextHelp
#       popover intercepting the same Escape?
if [ "${EXTRA_KEYBOARD:-0}" = "1" ]; then
  say "STEP 3f EXTRA: ArrowDown x2 -> Enter (commit a NON-default type)"
  # Focus is placed directly instead of repeating the 120-press walk: the walk
  # itself is already measured in STEP 3b and would double the run for nothing.
  T focus-trigger $AB focus '[role="combobox"][aria-label="注释类型"]'
  T press-arrowdown-3 $AB press ArrowDown
  EV kbd-open-2 <<'JSEOF'
(() => {
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  const search = document.activeElement;
  const act = search && search.getAttribute ? search.getAttribute('aria-activedescendant') : null;
  const actEl = act ? document.getElementById(act) : null;
  return {
    ariaExpanded: trig ? trig.getAttribute('aria-expanded') : null,
    optionCount: document.querySelectorAll('[role="option"]').length,
    focusIsSearchInput: !!search && search.tagName === 'INPUT' && search !== trig,
    searchAriaActiveDescendant: act,
    activeOption: actEl ? { id: actEl.id, text: (actEl.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 44), selected: actEl.getAttribute('aria-selected') } : null
  };
})()
JSEOF
  T press-arrowdown-4 $AB press ArrowDown
  EV kbd-open-3 <<'JSEOF'
(() => {
  const a = document.activeElement;
  const search = a && a.tagName === 'INPUT' ? a : null;
  const act = a && a.getAttribute ? a.getAttribute('aria-activedescendant') : null;
  const actEl = act ? document.getElementById(act) : null;
  return {
    searchAriaActiveDescendant: act,
    activeOption: actEl ? { id: actEl.id, text: (actEl.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 44), selected: actEl.getAttribute('aria-selected') } : null,
    // Where focus actually sits right before Enter -- if it has left the search
    // input, Enter cannot reach handleSearchKeyDown.
    activeElement: a ? { tag: a.tagName, role: a.getAttribute('role'), isSearchInput: !!search, ariaLabel: a.getAttribute('aria-label') } : null,
    listboxOpen: !!document.querySelector('[role="listbox"]'),
    optionCount: document.querySelectorAll('[role="option"]').length
  };
})()
JSEOF
  T press-enter-2 $AB press Enter
  EV kbd-enter-2 <<'JSEOF'
(async () => {
  await new Promise((r) => setTimeout(r, 2500));
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  return {
    ariaExpanded: trig ? trig.getAttribute('aria-expanded') : null,
    selectedValue: trig ? trig.getAttribute('data-select-value') : null,
    triggerText: trig ? (trig.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 60) : null,
    filterChip: (document.querySelector('[data-testid="feature-type-filter-chip"]') || {}).textContent || null,
    featuresNow: document.querySelectorAll('[data-feature-id]').length,
    focusReturnedToTrigger: document.activeElement === trig
  };
})()
JSEOF
  T shot-kbd-nondefault $AB screenshot "$EV/shots/04-keyboard-nondefault-type.png"

  say "STEP 3g-extra EXTRA: searchable path -- type 'exon' into the search box, then Enter"
  T focus-trigger-2 $AB focus '[role="combobox"][aria-label="注释类型"]'
  T press-arrowdown-7 $AB press ArrowDown
  T type-exon $AB keyboard type exon
  EV kbd-typed <<'JSEOF'
(() => {
  const a = document.activeElement;
  const opts = [...document.querySelectorAll('[role="option"]')];
  const act = a && a.getAttribute ? a.getAttribute('aria-activedescendant') : null;
  const actEl = act ? document.getElementById(act) : null;
  return {
    activeElement: a ? { tag: a.tagName, value: a.value, isSearchInput: a.tagName === 'INPUT' } : null,
    optionCount: opts.length,
    options: opts.map((o, i) => ({ i: i, text: (o.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 44) })),
    activeOption: actEl ? { id: actEl.id, text: (actEl.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 44) } : null
  };
})()
JSEOF
  T press-enter-3 $AB press Enter
  EV kbd-typed-enter <<'JSEOF'
(async () => {
  await new Promise((r) => setTimeout(r, 2500));
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  return {
    ariaExpanded: trig ? trig.getAttribute('aria-expanded') : null,
    selectedValue: trig ? trig.getAttribute('data-select-value') : null,
    triggerText: trig ? (trig.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 60) : null,
    filterChip: (document.querySelector('[data-testid="feature-type-filter-chip"]') || {}).textContent || null,
    featuresNow: document.querySelectorAll('[data-feature-id]').length,
    focusReturnedToTrigger: document.activeElement === trig
  };
})()
JSEOF

  say "STEP 3g EXTRA: record every open dialog/popover before testing Escape again"
  EV help-state <<'JSEOF'
(() => ({
  openDialogs: [...document.querySelectorAll('[role="dialog"]')].map((d) => ({
    id: d.id || null,
    ariaLabel: d.getAttribute('aria-label'),
    ariaLabelledby: d.getAttribute('aria-labelledby'),
    text: (d.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60)
  })),
  contextHelpTriggers: [...document.querySelectorAll('button[aria-expanded]')]
    .filter((b) => /^查看说明/.test(b.getAttribute('aria-label') || ''))
    .map((b) => ({ ariaLabel: b.getAttribute('aria-label'), expanded: b.getAttribute('aria-expanded') })),
  allExpandedButtons: [...document.querySelectorAll('button[aria-expanded="true"]')].map((b) =>
    (b.getAttribute('aria-label') || (b.innerText || '').trim()).slice(0, 40))
}))()
JSEOF

  say "STEP 3h EXTRA: ArrowDown + Escape with whatever popovers are open"
  T press-arrowdown-5 $AB press ArrowDown
  T press-escape-2 $AB press Escape
  EV kbd-escape-2 <<'JSEOF'
(async () => {
  await new Promise((r) => setTimeout(r, 500));
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  const a = document.activeElement;
  return {
    ariaExpanded: trig ? trig.getAttribute('aria-expanded') : null,
    listboxOpen: !!document.querySelector('[role="listbox"]'),
    focusReturnedToTrigger: a === trig,
    activeElement: a ? { tag: a.tagName, role: a.getAttribute('role'), ariaLabel: a.getAttribute('aria-label'), isTrigger: a === trig } : null,
    openDialogsAfter: [...document.querySelectorAll('[role="dialog"]')].map((d) => (d.getAttribute('aria-label') || d.id || '').slice(0, 40))
  };
})()
JSEOF

  say "STEP 3i EXTRA: close every open help dialog (trusted), then repeat ArrowDown + Escape"
  EV tag-help-close <<'JSEOF'
(() => {
  const dialogs = [...document.querySelectorAll('[role="dialog"]')];
  const btns = [];
  dialogs.forEach((d) => {
    const b = [...d.querySelectorAll('button')].find((x) => /关闭|close|×|✕/i.test(x.getAttribute('aria-label') || x.innerText || ''));
    if (b) { b.setAttribute('data-ab-helpclose', '1'); btns.push(b.getAttribute('aria-label') || (b.innerText || '').trim()); }
  });
  return { dialogs: dialogs.length, closeButtons: btns };
})()
JSEOF
  if grep -q '"closeButtons": *\[[^]]' "$J/tag-help-close.json" 2>/dev/null; then
    T close-help $AB click '[data-ab-helpclose="1"]'
  else
    echo "-- no help close button found" | tee -a "$LOG"
  fi
  T press-arrowdown-6 $AB press ArrowDown
  T press-escape-3 $AB press Escape
  EV kbd-escape-3 <<'JSEOF'
(async () => {
  await new Promise((r) => setTimeout(r, 500));
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  const a = document.activeElement;
  return {
    ariaExpanded: trig ? trig.getAttribute('aria-expanded') : null,
    listboxOpen: !!document.querySelector('[role="listbox"]'),
    focusReturnedToTrigger: a === trig,
    activeElement: a ? { tag: a.tagName, role: a.getAttribute('role'), ariaLabel: a.getAttribute('aria-label'), isTrigger: a === trig } : null,
    openDialogsAfter: [...document.querySelectorAll('[role="dialog"]')].map((d) => (d.getAttribute('aria-label') || d.id || '').slice(0, 40))
  };
})()
JSEOF
  say "STEP 3 extra keyboard probes done"
fi

# ================================================================ 4. trusted INP rounds
ROUNDS="exon CDS gene mRNA all"
i=0
for key in $ROUNDS; do
  i=$(( i + 1 ))
  say "STEP 4 round $i: TRUSTED click open -> TRUSTED click select '$key'"
  EV "round$i-start" <<'JSEOF'
(() => {
  window.__M('round_start');
  return { mark: 'round_start', eventsBefore: window.__P.events.length,
           features: document.querySelectorAll('[data-feature-id]').length };
})()
JSEOF
  # The trigger is a toggle: a stale open listbox would make the next trusted
  # click CLOSE it. Escape first, then assert aria-expanded=false.
  $AB scrollintoview '[role="combobox"][aria-label="注释类型"]' >/dev/null 2>&1
  T "round$i-ensure-closed" $AB press Escape
  EV "round$i-closed-probe" <<'JSEOF'
(() => {
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  return { ariaExpanded: trig ? trig.getAttribute('aria-expanded') : null,
           listboxOpen: !!document.querySelector('[role="listbox"]'),
           value: trig ? trig.getAttribute('data-select-value') : null };
})()
JSEOF
  T "round$i-click-open" $AB click '[role="combobox"][aria-label="注释类型"]'
  EV "round$i-tag" <<JSEOF
(() => Object.assign(window.__tagOpt('$key'), { afterOpen: {
  ariaExpanded: (document.querySelector('[role="combobox"][aria-label="注释类型"]') || {}).ariaExpanded || null,
  optionCount: document.querySelectorAll('[role="option"]').length
} }))()
JSEOF
  # Options past the listbox's scroll clip must be scrolled into view before a
  # trusted click, otherwise the click lands outside the clip and only closes
  # the menu (measured: gene/mRNA never committed without this).
  T "round$i-scroll-opt" $AB scrollintoview "[role=\"option\"][data-ab-opt=\"$key\"]"
  T "round$i-settle" $AB wait 400
  T "round$i-click-select" $AB click "[role=\"option\"][data-ab-opt=\"$key\"]"
  EV "round$i-end" <<JSEOF
(async () => {
  await new Promise((r) => setTimeout(r, 2000));
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  window.__M('round_end');
  return {
    key: '$key',
    value: trig ? trig.getAttribute('data-select-value') : null,
    triggerText: trig ? (trig.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 50) : null,
    chip: (document.querySelector('[data-testid="feature-type-filter-chip"]') || {}).textContent || null,
    features: document.querySelectorAll('[data-feature-id]').length,
    repeatFeatureNodes: document.querySelectorAll('[data-repeat-label]').length,
    focusIsTrigger: document.activeElement === trig,
    listboxOpen: !!document.querySelector('[role="listbox"]'),
    eventsAfter: window.__P.events.length
  };
})()
JSEOF
done
say "STEP 4 screenshot after the filtered round"
T shot-filtered $AB screenshot "$EV/shots/02-after-trusted-filter-rounds.png"

# ================================================================ 5. repeat track
say "STEP 5a final DOM: repeat/TE summary + type options (is repeat a TYPE?)"
# TRUSTED click to open, exactly as in the measured rounds.
$AB scrollintoview '[role="combobox"][aria-label="注释类型"]' >/dev/null 2>&1
T repeat-check-open $AB click '[role="combobox"][aria-label="注释类型"]'
EV repeat-check-open-probe <<'JSEOF'
(() => ({
  ariaExpanded: (document.querySelector('[role="combobox"][aria-label="注释类型"]') || {}).getAttribute
    ? document.querySelector('[role="combobox"][aria-label="注释类型"]').getAttribute('aria-expanded') : null,
  optionCount: document.querySelectorAll('[role="option"]').length
}))()
JSEOF
if ! grep -q '"optionCount": *[1-9]' "$J/repeat-check-open-probe.json" 2>/dev/null; then
  echo "-- probe found the listbox closed; clicking again (the toggle closed it)" | tee -a "$LOG"
  T repeat-check-open2 $AB click '[role="combobox"][aria-label="注释类型"]'
fi
EV repeat-check <<'JSEOF'
(() => {
  const txt = (sel) => { const e = document.querySelector(sel); return e ? (e.textContent || '').replace(/\s+/g, ' ').trim() : null; };
  const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  const raw = [...document.querySelectorAll('[role="option"]')];
  const options = raw.map((x, k) => ({
    i: k, text: (x.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 60),
    selected: x.getAttribute('aria-selected'), dataValue: x.getAttribute('data-value')
  }));
  const typeTexts = options.map((o) => o.text);
  return {
    repeatPageSummary: txt('[data-testid="repeat-page-summary"]'),
    repeatPagePrevPresent: !!document.querySelector('[data-testid="repeat-page-prev"]'),
    repeatPageNextPresent: !!document.querySelector('[data-testid="repeat-page-next"]'),
    repeatPagePrevDisabled: (document.querySelector('[data-testid="repeat-page-prev"]') || {}).disabled,
    repeatPageNextDisabled: (document.querySelector('[data-testid="repeat-page-next"]') || {}).disabled,
    featurePageSummary: txt('[data-testid="feature-page-summary"]'),
    featurePageSize: (document.querySelector('[data-testid="feature-page-size"]') || {}).value || null,
    repeatNodesInDom: document.querySelectorAll('[data-repeat-label]').length,
    allFeatureNodes: document.querySelectorAll('[data-feature-id]').length,
    typeOptionCount: options.length,
    typeOptions: options,
    repeatListedAsType: typeTexts.some((t) => /^(重复|repeat|TE)\b/i.test(t)),
    repeatTypeRows: typeTexts.filter((t) => /repeat/i.test(t)),
    legendText: (() => {
      const g = [...document.querySelectorAll('[role="group"]')].find((x) => /TE|重复/.test(x.textContent || ''));
      return g ? (g.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 200) : null;
    })()
  };
})()
JSEOF
T repeat-check-close $AB press Escape

say "STEP 5b widen the context window to 50 kb to see whether repeat pagination becomes reachable"
WIN='[role="combobox"][aria-label="图谱窗口"]'
T window-select-exists $AB get count "$WIN"
if grep -q '[1-9]' "$J/window-select-exists.out" 2>/dev/null; then
  $AB scrollintoview "$WIN" >/dev/null 2>&1
  T widen-click-open $AB click "$WIN"
  EV widen-tag <<'JSEOF'
(() => {
  const opts = [...document.querySelectorAll('[role="option"]')];
  const list = opts.map((o, i) => ({ i: i, text: (o.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 40) }));
  const target = opts.find((o) => /^50\s*kb/i.test((o.innerText || '').trim()));
  opts.forEach((o) => o.removeAttribute('data-ab-opt'));
  if (target) target.setAttribute('data-ab-opt', 'w50');
  const trig = document.querySelector('[role="combobox"][aria-label="图谱窗口"]');
  return {
    before: { value: trig ? trig.getAttribute('data-select-value') : null, text: trig ? (trig.innerText || '').trim().slice(0, 40) : null },
    optionCount: opts.length, options: list, target: target ? (target.innerText || '').trim().slice(0, 40) : null
  };
})()
JSEOF
  if grep -q '"target": *"50' "$J/widen-tag.json" 2>/dev/null; then
    T widen-click-50 $AB click '[role="option"][data-ab-opt="w50"]'
  else
    echo "-- no 50 kb option found; window left unchanged" | tee -a "$LOG"
    T widen-escape $AB press Escape
  fi
else
  echo '{"found":false,"reason":"no 图谱窗口 combobox in the DOM"}' > "$J/widen-tag.json"
fi
T wait-widen $AB wait 6000
EV after-widen <<'JSEOF'
(async () => {
  const r = await window.__wf(() => {
    const s = document.querySelector('[data-testid="repeat-page-summary"]');
    return s ? (s.textContent || '').replace(/\s+/g, ' ').trim() : null;
  }, 90000, 700);
  const txt = (sel) => { const e = document.querySelector(sel); return e ? (e.textContent || '').replace(/\s+/g, ' ').trim() : null; };
  const nxt = document.querySelector('[data-testid="repeat-page-next"]');
  return {
    repeatPageSummary: txt('[data-testid="repeat-page-summary"]'),
    repeatPageNextDisabled: nxt ? nxt.disabled : null,
    repeatNodesInDom: document.querySelectorAll('[data-repeat-label]').length,
    allFeatureNodes: document.querySelectorAll('[data-feature-id]').length,
    featurePageSummary: txt('[data-testid="feature-page-summary"]')
  };
})()
JSEOF

say "STEP 5c repeat pagination probe (only if repeat page count > 1)"
if grep -q '"repeatPageNextDisabled": *false' "$J/after-widen.json" 2>/dev/null || grep -q '"repeatPageNextDisabled":false' "$J/after-widen.json" 2>/dev/null; then
  T repeat-next-1 $AB click '[data-testid="repeat-page-next"]'
  T wait-repeat-next $AB wait 6000
  EV repeat-page2 <<'JSEOF'
(() => {
  const e = document.querySelector('[data-testid="repeat-page-summary"]');
  return {
    repeatPageSummary: e ? (e.textContent || '').replace(/\s+/g, ' ').trim() : null,
    repeatNodesInDom: document.querySelectorAll('[data-repeat-label]').length
  };
})()
JSEOF
else
  echo '{"pagination":"not_reachable_in_this_window","reason":"repeat page count <= 1"}' > "$J/repeat-page2.json"
fi
T shot-repeat $AB screenshot "$EV/shots/03-repeat-track.png"

# ================================================================ 6. final dump
say "STEP 6 page errors / console (are the keyboard rejections app errors?)"
T page-errors $AB errors
T page-console $AB console

say "STEP 6 final performance + state dump"
EV final <<'JSEOF'
(() => {
  const P = window.__P;
  return {
    marks: window.__R.marks,
    events: P.events,
    longtasks: P.longtasks,
    eventsSupported: P.eventsSupported,
    longtaskSupported: P.longtaskSupported,
    extract: window.__R.extractOk,
    kbdEnter: window.__R.kbdEnter,
    kbdEscape: window.__R.kbdEscape,
    featureNodes: document.querySelectorAll('[data-feature-id]').length,
    repeatNodes: document.querySelectorAll('[data-repeat-label]').length,
    url: location.href
  };
})()
JSEOF

say "STEP 6b environment fingerprints"
{
  echo "{\"git_head\":\"$(git rev-parse HEAD)\",\"git_dirty_files\":$(git status --porcelain | wc -l)}"
  echo ",\"chrome\":\"$($AB eval '(() => navigator.userAgent)()' 2>/dev/null | tr -d '\n' | head -c 400)\""
  echo ",\"backend_health\":\"$HEALTH\",\"backend_pid\":\"$BPID\",\"port\":\"$PORT\""
  echo ",\"host_kernel\":\"$(uname -sr)\""
  echo ",\"cpu_model\":\"$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2- | sed 's/^ *//')\""
  echo ",\"python\":\"$(.venv/bin/python -V 2>&1)\""
  echo ",\"started_at\":\"$(date -Is)\"}"
} > "$J/env.json"

# ================================================================ teardown
say "STEP 7 analyze"
.venv/bin/python "$EV/analyze.py" >> "$LOG" 2>&1
say "STEP 8 close browser + stop backend"
$AB close --all >/dev/null 2>&1
kill "$BPID" 2>/dev/null
sleep 2
kill -9 "$BPID" 2>/dev/null
say "DONE — see $EV/README.md and $EV/result.json"
