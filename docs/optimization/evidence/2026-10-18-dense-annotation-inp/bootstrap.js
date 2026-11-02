// bootstrap.js — installed by the FIRST eval after the app page is ready, i.e.
// before any user interaction. It only adds instrumentation: two
// PerformanceObservers, a focus/key recorder, and the marker plumbing that lets
// the page ask the shell (running in the same Bash call) for a TRUSTED click.
//
// Why markers instead of clicking in-page: the SearchableSelect triggers
// (`button[role=combobox]`) sit inside a <label>. A synthetic .click() bubbles
// to the label and the popover opens and immediately closes again, so only a
// real CDP click (ab.sh click / ab.sh press) exercises those paths. The page
// therefore POSTs {kind:"need", op:"click"|"keys", ...} to the local collector
// and the shell performs the trusted input, then the page waits for the DOM
// effect. Option rows (`button[role=option]`) are NOT inside a label, so both
// trusted and synthetic clicks work there; this run uses trusted clicks for the
// measured filter rounds.
(() => {
  const W = (window.__D = {
    installedAt: Date.now(),
    installedAtIso: new Date().toISOString(),
    url: location.href,
    phase: "bootstrap",
    log: [],
    errors: [],
    events: [], // Event Timing entries (buffered, durationThreshold 16ms)
    longtasks: [],
    focusPath: [], // every focusin, in order
    keyLog: [], // every keydown/keyup we saw
    pending: null, // the marker currently awaiting a trusted input
    needSeq: 0,
    synthetic: [], // synthetic dispatches we performed ourselves (labelled)
    perfOk: { event: false, longtask: false },
  });
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  W.now = () => Date.now() - W.installedAt;

  // Crash-proof sink: the renderer can be killed at any moment on this host and
  // the page cannot write to disk, so every step is POSTed to the collector.
  W.post = (kind, body) => {
    try {
      fetch("http://127.0.0.1:8899/", {
        method: "POST",
        mode: "no-cors",
        keepalive: true,
        headers: { "content-type": "text/plain;charset=UTF-8" },
        body: JSON.stringify(Object.assign({ kind: kind, atMs: W.now(), at: new Date().toISOString(), url: location.href, phase: W.phase }, body)),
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

  // ---- a11y recorder: what focus does, key by key ----
  const describe = (el) => {
    if (!el || el === document) return { tag: "document", text: null };
    if (el === document.body) return { tag: "body", text: null };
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

  // ---- marker plumbing ----------------------------------------------------
  // The page cannot press a real key or dispatch a real mouse click on a label
  // -embedded trigger, so it asks the shell for one.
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

  // Ask the shell for a trusted click, then wait for the DOM effect.
  W.trustedClick = async (selector, effectFn, effectLabel, timeoutMs) => {
    selector = W.markTarget(selector);
    const before = W.pending ? W.pending.id : 0;
    const id = W.need("click", { selector: selector, effect: effectLabel });
    const out = await W.waitFor(effectFn, timeoutMs || 90000, "effect of trusted click on " + selector);
    W.clearNeed(id, "observed");
    return { selector: selector, needId: id, effect: out };
  };
  W.trustedKeys = async (keys, timeoutMs) => {
    const id = W.need("keys", { keys: keys });
    W.clearNeed(id, "dispatched");
    return id;
  };

  // Give the element a stable, unique attribute so the shell can click exactly
  // the option we mean (n-th row) even when several popovers exist.
  W.markTarget = (elOrSel) => {
    const el = typeof elOrSel === "string" ? document.querySelector(elOrSel) : elOrSel;
    if (!el) throw new Error("markTarget: not found: " + elOrSel);
    const token = "ab" + Math.random().toString(36).slice(2, 9);
    el.setAttribute("data-ab-target", token);
    return '[data-ab-target="' + token + '"]';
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
