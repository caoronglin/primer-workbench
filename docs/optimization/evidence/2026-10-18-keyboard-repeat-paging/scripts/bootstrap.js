// bootstrap.js — installed by the FIRST eval after the app page is ready, i.e.
// before any user interaction. Instrumentation only: PerformanceObservers, a
// focus/key recorder, the crash-proof collector sink, the marker relay that lets
// the page ask the shell (same Bash call) for a TRUSTED input, and a generic
// TRUSTED-key probe used by stage1 (Escape) and stage2 (Home/End/PageUp/
// PageDown/Tab/Shift+Tab).
//
// The probe is the core of stage1/stage2: the page cannot press a real key, so
// the shell does it; the probe then samples the DOM at four points around the
// app's own handler — capture phase (before), microtask, rAF and setTimeout 0 /
// 150 (after the handler and React's flush) — recording a fully decodable path
// of document.activeElement every time.
(() => {
  const W = (window.__D = {
    installedAt: Date.now(),
    installedAtIso: new Date().toISOString(),
    url: location.href,
    phase: "bootstrap",
    log: [],
    errors: [],
    events: [], // Event Timing entries (durationThreshold 16ms)
    longtasks: [],
    focusPath: [], // every focusin, in order
    keyLog: [], // every keydown/keyup we saw
    keyProbes: [], // per-TRUSTED-keydown before/after samples
    trial: null, // { seq, trial } set by the stage drivers
    pending: null,
    needSeq: 0,
    synthetic: [],
    perfOk: { event: false, longtask: false },
  });
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  W.now = () => Date.now() - W.installedAt;

  // Crash-proof sink: the renderer can be killed at any moment on this host and
  // the page cannot write to disk, so every step is POSTed to the collector.
  //
  // keepalive fetches are capped at 64 KiB by Chromium and a request over the
  // cap is dropped SILENTLY, which is how the 20:45 stage-2 summary vanished
  // (the per-key probes were fine, the 100 kB final object was not). Payloads
  // below the cap keep keepalive (they survive a renderer death); larger ones
  // go as a plain fetch, and every stage also parks its result on W.result so
  // the shell can dump it with `ab eval` regardless.
  W.post = (kind, body) => {
    try {
      const payload = JSON.stringify(Object.assign({ kind: kind, atMs: W.now(), at: new Date().toISOString(), url: location.href, phase: W.phase }, body));
      fetch("http://127.0.0.1:8893/", {
        method: "POST",
        mode: "no-cors",
        keepalive: payload.length < 60000,
        headers: { "content-type": "text/plain;charset=UTF-8" },
        body: payload,
      }).catch(() => {});
    } catch (e) {}
  };
  W.step = (step, detail) => {
    W.log.push({ atMs: W.now(), step: step, detail: detail === undefined ? null : detail });
    W.phase = step;
    W.post("step", { step: step, detail: detail === undefined ? null : detail });
  };
  W.fail = (where, e) => {
    W.errors.push({ atMs: W.now(), where: where, message: (e && e.message) || String(e) });
    W.step(where + ":FAILED", (e && e.message) || String(e));
  };

  // ---- performance observers, installed as early as the CLI can reach ----
  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) {
        W.events.push({
          name: e.name,
          duration: Math.round(e.duration * 100) / 100,
          startTime: Math.round(e.startTime),
          interactionId: e.interactionId || 0,
          processingStart: Math.round(e.processingStart),
          processingEnd: Math.round(e.processingEnd),
          processingDuration: Math.round((e.processingEnd - e.processingStart) * 100) / 100,
          presentationDelay: Math.round((e.startTime + e.duration - e.processingEnd) * 100) / 100,
          isTrusted: e.isTrusted === true,
        });
      }
    }).observe({ type: "event", durationThreshold: 16, buffered: true });
    W.perfOk.event = true;
  } catch (e) {
    W.fail("perf.eventObserver", e);
  }
  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) {
        W.longtasks.push({
          duration: Math.round(e.duration * 100) / 100,
          startTime: Math.round(e.startTime),
          attribution: (e.attribution || []).map((a) => ({ name: a.name, containerType: a.containerType })),
        });
      }
    }).observe({ type: "longtask", buffered: true });
    W.perfOk.longtask = true;
  } catch (e) {
    W.fail("perf.longTaskObserver", e);
  }

  // ---- focus / element description ---------------------------------------
  const describe = (el) => {
    if (!el || el === document) return { tag: "document", text: null };
    if (el === document.body) return { tag: "body", text: null };
    const cls = (el.getAttribute("class") || "").split(/\s+/).filter(Boolean);
    return {
      tag: el.tagName,
      id: el.id || null,
      role: el.getAttribute("role") || null,
      ariaLabel: el.getAttribute("aria-label") || null,
      ariaExpanded: el.getAttribute("aria-expanded") || null,
      ariaChecked: el.getAttribute("aria-checked") || null,
      ariaSelected: el.getAttribute("aria-selected") || null,
      ariaActivedescendant: el.getAttribute("aria-activedescendant") || null,
      testid: el.getAttribute("data-testid") || null,
      type: el.getAttribute("type") || null,
      disabled: el.disabled === true,
      selectionStart: typeof el.selectionStart === "number" ? el.selectionStart : null,
      selectionEnd: typeof el.selectionEnd === "number" ? el.selectionEnd : null,
      classFragment: cls.slice(0, 4).join("."),
      text: (el.textContent || "").trim().slice(0, 40),
    };
  };
  W.describe = describe;
  document.addEventListener(
    "focusin",
    (e) => {
      W.focusPath.push({ atMs: W.now(), type: "focusin", target: describe(e.target) });
      W.post("focusin", { target: describe(e.target) });
    },
    true
  );
  document.addEventListener(
    "keydown",
    (e) => {
      W.keyLog.push({ atMs: W.now(), type: "keydown", key: e.key, isTrusted: e.isTrusted, target: describe(e.target) });
    },
    true
  );
  document.addEventListener(
    "keyup",
    (e) => {
      W.keyLog.push({ atMs: W.now(), type: "keyup", key: e.key, isTrusted: e.isTrusted, target: describe(e.target) });
    },
    true
  );

  // ---- generic TRUSTED-key probe (stage1 Escape, stage2 Home/End/Tab) -----
  W.keyProbes = [];
  const sampleState = (tag) => {
    const a = document.activeElement;
    const listbox = document.querySelector('[role="listbox"]');
    return {
      tag,
      atMs: W.now(),
      active: describe(a),
      activeIsBody: a === document.body,
      activeTag: a ? a.tagName : null,
      scrollY: window.scrollY,
      scrollX: window.scrollX,
      listboxPresent: !!listbox,
      optionCount: listbox ? listbox.querySelectorAll('[role="option"]').length : 0,
      // every combobox trigger on the page, with the two attributes the
      // stage-1/stage-2 questions are about
      comboboxes: Array.from(document.querySelectorAll('[role="combobox"]')).map((n) => ({
        ariaLabel: n.getAttribute("aria-label"),
        testid: n.getAttribute("data-testid"),
        id: n.id || null,
        expanded: n.getAttribute("aria-expanded"),
        disabled: n.disabled === true,
        activeDescendant: n.getAttribute("aria-activedescendant"),
        value: n.getAttribute("data-select-value"),
        text: (n.textContent || "").trim().slice(0, 30),
      })),
      repeatFeatureCount: document.querySelectorAll("[data-repeat-label]").length,
      focusPathLen: W.focusPath.length,
      keyLogLen: W.keyLog.length,
    };
  };
  W.sampleState = sampleState;
  const PROBED_KEYS = ["Escape", "Home", "End", "PageUp", "PageDown", "ArrowDown", "ArrowUp", "Enter", " ", "Tab"];
  document.addEventListener(
    "keydown",
    (e) => {
      if (e.isTrusted !== true) return;
      if (PROBED_KEYS.indexOf(e.key) < 0) return;
      const id = W.keyProbes.length + 1;
      const entry = {
        probeId: id,
        trial: W.trial,
        iso: new Date().toISOString(),
        key: e.key,
        code: e.code,
        shiftKey: e.shiftKey === true,
        ctrlKey: e.ctrlKey === true,
        altKey: e.altKey === true,
        metaKey: e.metaKey === true,
        repeat: e.repeat === true,
        target: describe(e.target),
        defaultPreventedAtCapture: e.defaultPrevented === true,
        before: sampleState("capture"),
        after: null,
      };
      const settle = (when) => {
        entry.after = entry.after || {};
        entry.after[when] = sampleState(when);
        if (when === "settle2") {
          W.keyProbes.push(entry);
          W.post("keyProbe", entry);
        }
      };
      Promise.resolve().then(() => settle("microtask"));
      try { requestAnimationFrame(() => settle("raf")); } catch (err) { /* ignore */ }
      setTimeout(() => settle("settle0"), 0);
      setTimeout(() => settle("settle2"), 150);
    },
    true
  );

  // ---- marker plumbing ----------------------------------------------------
  W.need = (op, payload) => {
    W.needSeq += 1;
    const id = W.needSeq;
    W.pending = { id: id, op: op, payload: payload, atMs: W.now() };
    W.post("need", Object.assign({ needId: id, op: op }, payload));
    return id;
  };
  W.clearNeed = (id, note) => {
    if (W.pending && W.pending.id === id) W.pending = null;
    W.post("need-cleared", { needId: id, note: note || null });
  };

  W.waitFor = async (fn, ms, label) => {
    const end = Date.now() + ms;
    let last = null;
    while (Date.now() < end) {
      try {
        last = fn();
        if (last) return last;
      } catch (e) {
        last = "threw:" + e.message;
      }
      await sleep(150);
    }
    throw new Error("timeout(" + ms + "ms) waiting for " + label + " last=" + JSON.stringify(last));
  };

  W.setNative = (el, v) => {
    const p = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const d = Object.getOwnPropertyDescriptor(p, "value");
    if (d && d.set) d.set.call(el, v);
    else el.value = v;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  };

  W.markTarget = (elOrSel) => {
    const el = typeof elOrSel === "string" ? document.querySelector(elOrSel) : elOrSel;
    if (!el) throw new Error("markTarget: not found: " + elOrSel);
    const token = "ab" + Math.random().toString(36).slice(2, 9);
    el.setAttribute("data-ab-target", token);
    return '[data-ab-target="' + token + '"]';
  };

  // Where would a CDP click actually land? Recorded with every click request so
  // a swallowed click can be told apart from a click that hit the wrong element.
  W.probePoint = (el) => {
    const r = el.getBoundingClientRect();
    const cx = Math.round(r.left + r.width / 2);
    const cy = Math.round(r.top + r.height / 2);
    const inViewport = cx >= 0 && cy >= 0 && cx <= window.innerWidth && cy <= window.innerHeight;
    const hit = inViewport ? document.elementFromPoint(cx, cy) : null;
    return {
      rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) },
      center: { x: cx, y: cy },
      inViewport: inViewport,
      viewport: { w: window.innerWidth, h: window.innerHeight },
      hitIsSelf: !!(hit && (hit === el || el.contains(hit))),
      hitDesc: hit ? describe(hit) : null,
      disabled: el.disabled === true,
    };
  };

  // Trusted click with a hit-test pre-flight, scroll-into-view, and retries.
  // The 2026-10-19 20:30 run lost a whole setup to one swallowed click, so both
  // the geometry and every attempt are recorded in the evidence.
  W.trustedClick = async (elOrSel, effectFn, label, opts) => {
    const o = Object.assign({ attempts: 3, timeoutMs: 15000 }, opts || {});
    const attempts = [];
    for (let a = 1; a <= o.attempts; a++) {
      const el = typeof elOrSel === "string" ? document.querySelector(elOrSel) : elOrSel;
      if (!el) {
        attempts.push({ attempt: a, ok: false, error: "element not found: " + elOrSel });
        if (a === o.attempts) return { ok: false, attempts: attempts, error: "element not found: " + elOrSel };
        await sleep(1000);
        continue;
      }
      try { el.scrollIntoView({ block: "center", inline: "nearest" }); } catch (e) { /* ignore */ }
      await sleep(350);
      const geo = W.probePoint(el);
      const sel = W.markTarget(el);
      const id = W.need("click", {
        selector: sel, effect: label, attempt: a,
        rect: geo.rect, center: geo.center, hitIsSelf: geo.hitIsSelf,
        hitDesc: geo.hitDesc, disabled: geo.disabled, scrollY: window.scrollY,
      });
      let ok = false, error = null;
      try {
        await W.waitFor(effectFn, o.timeoutMs, "effect of trusted click " + label + " (attempt " + a + ")");
        ok = true;
      } catch (e) {
        error = String(e && e.message);
      }
      W.clearNeed(id, ok ? "observed" : "timeout: " + error);
      attempts.push({ attempt: a, selector: sel, geo: geo, ok: ok, error: error });
      if (ok) return { ok: true, selector: sel, needId: id, attempts: attempts };
      await sleep(800);
    }
    return { ok: false, attempts: attempts, error: "no effect after " + o.attempts + " attempts" };
  };

  W.snapshot = (tag) => {
    const q = (s) => {
      try {
        return document.querySelectorAll(s).length;
      } catch (e) {
        return -1;
      }
    };
    const txt = (sel) => {
      const n = document.querySelector(sel);
      return n ? n.textContent.trim() : null;
    };
    const seq = document.querySelector("#design-sequence");
    const typeTrigger = document.querySelector('[role="combobox"][aria-label="注释类型"]');
    return {
      tag: tag,
      atMs: W.now(),
      designSequenceLength: seq ? ((seq.value !== undefined ? seq.value : seq.textContent) || "").length : -1,
      dataFeatureIdTotal: q("[data-feature-id]"),
      dataFeatureIdRepeatTrack: q("[data-feature-id][data-repeat-label]"),
      dataFeatureIdReferenceTrack: q("[data-feature-id]:not([data-repeat-label])"),
      featurePageSummary: txt('[data-testid="feature-page-summary"]'),
      repeatPageSummary: txt('[data-testid="repeat-page-summary"]'),
      repeatPagePrev: q('[data-testid="repeat-page-prev"]'),
      repeatPageNext: q('[data-testid="repeat-page-next"]'),
      featurePagePrev: q('[aria-label="上一页注释"]'),
      featurePageNext: q('[aria-label="下一页注释"]'),
      filterChip: txt('[data-testid="feature-type-filter-chip"]'),
      typeTriggerText: typeTrigger ? typeTrigger.textContent.trim() : null,
      typeTriggerExpanded: typeTrigger ? typeTrigger.getAttribute("aria-expanded") : null,
      pageSizeValue: (() => {
        const n = document.querySelector('[data-testid="feature-page-size"]');
        return n ? n.textContent.trim() : null;
      })(),
      windowSelectText: (() => {
        const n = document.querySelector('[role="combobox"][aria-label="图谱窗口"]');
        return n ? n.textContent.trim() : null;
      })(),
      activeElement: describe(document.activeElement),
    };
  };

  W.apiEntries = () => {
    try {
      return performance
        .getEntriesByType("resource")
        .filter((r) => r.name.indexOf("/api/") >= 0)
        .map((r) => ({
          name: r.name.replace(location.origin, ""),
          durationMs: Math.round(r.duration * 100) / 100,
          startMs: Math.round(r.startTime),
          transferSize: r.transferSize,
          responseStatus: r.responseStatus !== undefined ? r.responseStatus : null,
        }));
    } catch (e) {
      return { error: e.message };
    }
  };

  W.step("bootstrap", { perfOk: W.perfOk, url: location.href, title: document.title });
  return JSON.stringify({ ok: true, perfOk: W.perfOk });
})()
