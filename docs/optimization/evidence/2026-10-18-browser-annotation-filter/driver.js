// Read-only, NON-BLOCKING driver for the annotation-type-filter verification.
//   .tool-tmp/ab.sh --session <s> eval "$(<driver.js)"   -> returns "started"
//   .tool-tmp/ab.sh --session <s> eval 'JSON.stringify(window.__V,null,1)' -> poll
// The flow runs as a floating promise inside the page so no single CDP
// Runtime.evaluate has to outlive the CLI's internal timeout.
//
// DOM facts this depends on (verified in frontend/src, not guessed):
//   - `[aria-label="参考模板"]` and `#coordinate-seqid` are SearchableSelect
//     triggers: <button role="combobox">, NOT <select>. Opening the menu adds a
//     search <input type="search"> plus button[role="option"] rows whose text is
//     the option label.
//   - The coordinate toggle is a Radix Switch: [role="switch"][aria-label="坐标设计"].
//   - The type filter IS a native <select aria-label="注释类型"> whose first
//     option is 全部 (value="") followed by "<type> (<count>)".
//
// This host intermittently cannot fork(), which kills the Chrome renderer, so
// state is mirrored into localStorage after every step.
(() => {
  const V = (window.__V = { done: false, phase: "starting", t0: Date.now(), log: [], errors: [], result: null, notes: [] });
  const P = (window.__verify = { eventTiming: [], longTasks: [] });
  const LS = "__primer_verify_2026_10_18";
  const now = () => Date.now() - V.t0;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  // Crash-proof telemetry: this host's fork() exhaustion kills the Chrome
  // renderer within ~30s, and the page has no way to write to disk. Each step
  // is POSTed to a local collector (no-cors "simple request", response ignored).
  const report = (kind, body) => {
    try {
      fetch("http://127.0.0.1:8899/", {
        method: "POST", mode: "no-cors", keepalive: true,
        headers: { "content-type": "text/plain;charset=UTF-8" },
        body: JSON.stringify(Object.assign({ kind: kind, atMs: now(), at: new Date().toISOString(), url: location.href }, body))
      }).catch(() => {});
    } catch (e) {}
  };
  const persist = () => { try { localStorage.setItem(LS, JSON.stringify({ log: V.log, errors: V.errors, notes: V.notes, phase: V.phase, done: V.done, at: new Date().toISOString() })); } catch (e) {} };
  const step = (k, d) => { V.log.push({ atMs: now(), step: k, detail: d === undefined ? null : d }); V.phase = k; persist(); report("step", { step: k, detail: d === undefined ? null : d }); };
  const fail = (k, e) => { V.errors.push({ atMs: now(), where: k, message: (e && e.message) ? e.message : String(e) }); step(k + ":FAILED", (e && e.message) || String(e)); };

  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) P.eventTiming.push({
        name: e.name, duration: Math.round(e.duration * 100) / 100, startTime: Math.round(e.startTime),
        interactionId: e.interactionId || 0, processingStart: Math.round(e.processingStart),
        processingEnd: Math.round(e.processingEnd), isTrusted: e.isTrusted === true });
    }).observe({ type: "event", durationThreshold: 16, buffered: true });
    step("perf.eventObserver", "installed");
  } catch (e) { fail("perf.eventObserver", e); }
  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) P.longTasks.push({
        duration: Math.round(e.duration * 100) / 100, startTime: Math.round(e.startTime),
        attribution: (e.attribution || []).map((a) => ({ name: a.name, containerType: a.containerType })) });
    }).observe({ type: "longtask", buffered: true });
    step("perf.longTaskObserver", "installed");
  } catch (e) { fail("perf.longTaskObserver", e); }

  const waitFor = async (fn, ms, label) => {
    const end = Date.now() + ms; let last = null;
    while (Date.now() < end) {
      try { last = fn(); if (last) return last; } catch (e) { last = "threw:" + e.message; }
      await sleep(200);
    }
    throw new Error("timeout(" + ms + "ms) waiting for " + label + " last=" + JSON.stringify(last));
  };
  const setNative = (el, v) => {
    const p = el instanceof HTMLSelectElement ? HTMLSelectElement.prototype
      : el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const d = Object.getOwnPropertyDescriptor(p, "value");
    if (d && d.set) d.set.call(el, v); else el.value = v;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  };
  // SearchableSelect: <button role=combobox> -> popover with button[role=option]
  // rows whose text is the option label. The trigger click is issued as a
  // TRUSTED CDP click by the CLI (`ab.sh click <sel>`): the trigger is nested in
  // a <label>, so a synthetic .click() bubbles to the label and the menu opens
  // and immediately closes again. The driver therefore announces the selector,
  // waits for the menu to actually open, and then picks the option itself.
  const waitExternalOpen = async (triggerSel, timeoutMs) => {
    step("needTrustedClick", { selector: triggerSel, via: "ab.sh click" });
    const menu = await waitFor(() => {
      const t = document.querySelector(triggerSel);
      const lb = document.querySelector('[role="listbox"]');
      return lb && lb.querySelectorAll('[role="option"]').length ? lb : null;
    }, timeoutMs, "popover open for " + triggerSel);
    return menu;
  };
  const pickOption = async (needle, exact, triggerSel) => {
    const opt = await waitFor(() => Array.from(document.querySelectorAll('[role="option"]')).find((o) => {
      const t = (o.textContent || "").trim();
      return exact ? t === needle : t.toLowerCase().indexOf(needle.toLowerCase()) >= 0;
    }) || null, 20000, "option " + needle);
    const text = opt.textContent.trim();
    opt.click();
    await sleep(600);
    return { text: text, triggerTextAfter: triggerSel ? ((document.querySelector(triggerSel) || {}).textContent || "").trim() : null };
  };
  const pickExternal = async (triggerSel, needle, exact) => {
    const shown = ((document.querySelector(triggerSel) || {}).textContent || "").trim();
    if (exact && shown === needle) return { via: "already-selected", text: shown };
    await waitExternalOpen(triggerSel, 90000);
    return pickOption(needle, exact, triggerSel);
  };
  const snapshot = (tag) => {
    const q = (s) => { try { return document.querySelectorAll(s).length; } catch (e) { return -1; } };
    const summary = document.querySelector('[data-testid="feature-page-summary"]');
    const chip = document.querySelector('[data-testid="feature-type-filter-chip"]');
    const seq = document.querySelector("#design-sequence");
    const ff = document.querySelector("[data-feature-id]");
    return {
      tag: tag, atMs: now(), dataFeatureId: q("[data-feature-id]"), svgFeatureNodes: q("svg [data-feature-id]"),
      featureTestIds: Array.from(document.querySelectorAll('[data-testid*="feature"]')).map((n) => n.getAttribute("data-testid")).filter((v, i, a) => a.indexOf(v) === i),
      pageSummary: summary ? summary.textContent.trim() : null,
      filterChipText: chip ? chip.textContent.trim() : null,
      designSequenceLength: seq ? ((seq.value !== undefined ? seq.value : seq.textContent) || "").length : -1,
      firstFeatureHtml: ff ? ff.outerHTML.slice(0, 300) : null
    };
  };

  (async () => {
    const R = { startedAt: new Date().toISOString(), url: location.href, title: document.title, steps: [], errors: [] };
    R.steps = V.log;

    // 1. reference template (SearchableSelect; trigger click comes from the CLI)
    try {
      R.template = await pickExternal('[aria-label="参考模板"]', "mazie_b73", false);
      step("template.selected", R.template);
      await sleep(2500);
    } catch (e) {
      fail("template", e);
      step("template.diagnostics", { n: document.querySelectorAll('[aria-label="参考模板"]').length, combos: Array.from(document.querySelectorAll('[role="combobox"]')).map((e) => e.getAttribute("aria-label") || e.id) });
    }

    // 2. coordinate design switch (Radix Switch, aria-label 坐标设计)
    try {
      const sw = await waitFor(() => document.querySelector('[role="switch"][aria-label="坐标设计"]') || document.querySelector('[role="switch"]') || null, 30000, "[role=switch]");
      step("switches.present", Array.from(document.querySelectorAll('[role="switch"]')).map((s) => ({ aria: s.getAttribute("aria-label"), checked: s.getAttribute("aria-checked") })));
      if (sw.getAttribute("aria-checked") !== "true") sw.click();
      await sleep(1200);
      R.coordinateSwitch = { checked: (document.querySelector('[role="switch"][aria-label="坐标设计"]') || sw).getAttribute("aria-checked"), aria: sw.getAttribute("aria-label"), state: sw.getAttribute("data-state") };
      step("coordinateSwitch", R.coordinateSwitch);
      if (R.coordinateSwitch.checked !== "true") fail("coordinateSwitch", new Error("switch did not turn on: " + JSON.stringify(R.coordinateSwitch)));
    } catch (e) { fail("coordinateSwitch", e); }

    // 3. chromosome + position
    try {
      await waitFor(() => { const e = document.querySelector("#coordinate-seqid"); return e && !e.disabled ? e : null; }, 30000, "#coordinate-seqid enabled");
      R.coordinateSeqid = await pickExternal("#coordinate-seqid", "chr1", true);
      step("coordinateSeqid.selected", R.coordinateSeqid);
      const pos = await waitFor(() => document.querySelector("#coordinate-position"), 20000, "#coordinate-position");
      setNative(pos, "100000");
      await sleep(600);
      R.coordinatePosition = { tag: pos.tagName.toLowerCase(), value: pos.value };
      step("coordinatePosition", R.coordinatePosition);
      const up = document.querySelector("#design-coordinate-upstream"), down = document.querySelector("#design-coordinate-downstream");
      R.coordinateWindow = { upstream: up ? up.value : null, downstream: down ? down.value : null };
      step("coordinateWindow", R.coordinateWindow);
    } catch (e) {
      step("coordinateInputs.diagnostics", {
        coordIds: Array.from(document.querySelectorAll("[id]")).map((n) => n.id).filter((x) => /coord/i.test(x)),
        combos: Array.from(document.querySelectorAll('[role="combobox"]')).map((e) => ({ id: e.id, aria: e.getAttribute("aria-label"), disabled: e.disabled, text: e.textContent.trim().slice(0, 40) }))
      });
      fail("coordinateInputs", e);
    }

    // 4. 提取区域
    try {
      const btn = await waitFor(() => Array.from(document.querySelectorAll("button, [role='button']")).find((n) => (n.textContent || "").indexOf("提取区域") >= 0 && !n.disabled) || null, 30000, "提取区域 button");
      const t = performance.now();
      step("extractRegion.clicked", { text: btn.textContent.trim().slice(0, 60) });
      btn.click();
      const seq = await waitFor(() => {
        const s = document.querySelector("#design-sequence");
        if (!s) return null;
        const len = (s.value !== undefined ? (s.value || "") : (s.textContent || "")).length;
        return len > 500 ? s : null;
      }, 150000, "#design-sequence length>500");
      R.sequenceReadyMs = Math.round(performance.now() - t);
      R.sequenceLength = (seq.value || seq.textContent || "").length;
      step("extractRegion.sequenceReady", { length: R.sequenceLength, ms: R.sequenceReadyMs });
      await waitFor(() => document.querySelectorAll("[data-feature-id]").length > 0 || document.querySelector('[data-testid="feature-page-summary"]') !== null, 90000, "features rendered");
      await sleep(1500);
      step("extractRegion.featuresRendered", snapshot("after-extract"));
    } catch (e) { fail("extractRegion", e); }
    R.snapshotAfterExtract = snapshot("after-extract");

    // 5. annotation type filter (native <select>)
    try {
      const sel = await waitFor(() => document.querySelector('select[aria-label="注释类型"]'), 30000, 'select[aria-label="注释类型"]');
      const options = Array.from(sel.options).map((o, i) => ({ index: i, value: o.value, text: o.textContent, disabled: o.disabled }));
      step("filter.options", options);
      const before = snapshot("before-filter");
      const target = options.find((o) => o.value !== "" && !o.disabled);
      if (!target) throw new Error("no non-empty option; options=" + JSON.stringify(options));
      const t = performance.now();
      setNative(sel, target.value);
      step("filter.selected", { value: target.value, text: target.text });
      await sleep(2000);
      await waitFor(() => document.querySelector('[data-testid="feature-type-filter-chip"]') !== null, 8000, "filter chip").catch(() => {});
      const after = snapshot("after-filter");
      R.filter = {
        found: true, selectedValue: target.value, selectedText: target.text, options: options,
        featureCountBefore: before.dataFeatureId, featureCountAfter: after.dataFeatureId,
        pageSummaryBefore: before.pageSummary, pageSummaryAfter: after.pageSummary,
        chipText: after.filterChipText, dispatchAndSettleMs: Math.round(performance.now() - t),
        before: before, after: after
      };
      step("filter.applied", { before: before.dataFeatureId, after: after.dataFeatureId, summary: after.pageSummary, ms: R.filter.dispatchAndSettleMs });
    } catch (e) {
      fail("annotationTypeFilter", e);
      R.filter = { found: false, error: (e && e.message) || String(e), snapshot: snapshot("filter-failed") };
    }

    // 6. timings
    try {
      const res = performance.getEntriesByType("resource").filter((r) => r.name.indexOf("/api/") >= 0)
        .map((r) => ({ name: r.name.replace(location.origin, ""), durationMs: Math.round(r.duration * 100) / 100, startMs: Math.round(r.startTime), transferSize: r.transferSize, responseStatus: r.responseStatus !== undefined ? r.responseStatus : null, initiatorType: r.initiatorType }));
      const d = res.map((r) => r.durationMs).sort((a, b) => a - b);
      R.api = { count: res.length, entries: res, summary: d.length ? { min: d[0], median: d[Math.floor(d.length / 2)], p95: d[Math.min(d.length - 1, Math.floor(d.length * 0.95))], max: d[d.length - 1], over200ms: d.filter((x) => x > 200).length } : null };
      step("api.timings", R.api.summary);
    } catch (e) { fail("apiTimings", e); }

    try {
      const nav = performance.getEntriesByType("navigation")[0];
      R.navigation = nav ? { domContentLoaded: Math.round(nav.domContentLoadedEventEnd), load: Math.round(nav.loadEventEnd), type: nav.type } : null;
      R.paint = performance.getEntriesByType("paint").map((p) => ({ name: p.name, atMs: Math.round(p.startTime) }));
    } catch (e) { fail("navigationTiming", e); }

    const evs = P.eventTiming.slice();
    const trusted = evs.filter((e) => e.isTrusted);
    const byInp = evs.filter((e) => e.interactionId > 0);
    const lt = P.longTasks.slice().sort((a, b) => b.duration - a.duration);
    R.performance = {
      eventTimingTotal: evs.length, eventTimingTrusted: trusted.length, eventTimingWithInteractionId: byInp.length,
      inpObtained: byInp.length > 0,
      inpNote: byInp.length > 0
        ? "interactionId present; max interaction latency " + Math.max.apply(null, byInp.map((e) => e.duration)) + "ms"
        : "INP 未取得，仅有长任务代理（无可信交互事件；DOM 合成事件不计入 Event Timing）",
      topEventTiming: evs.slice().sort((a, b) => b.duration - a.duration).slice(0, 15),
      longTaskCount: lt.length, longTaskOver50ms: lt.filter((t) => t.duration >= 50).length,
      longTaskMaxMs: lt.length ? lt[0].duration : 0,
      longTaskTotalMs: Math.round(lt.reduce((s, t) => s + t.duration, 0)),
      longTasksTop: lt.slice(0, 15)
    };
    step("performance.summary", { longTasks: lt.length, over50: R.performance.longTaskOver50ms, trustedEvents: trusted.length, eventEntries: evs.length });

    R.finishedAt = new Date().toISOString();
    R.totalMs = now();
    R.errors = V.errors;
    V.result = JSON.stringify(R);
    V.done = true; V.phase = "done";
    persist();
    report("final", R);
    await sleep(600);
  })().catch((e) => { fail("fatal", e); V.result = JSON.stringify({ fatal: e.message, log: V.log, errors: V.errors }); V.done = true; V.phase = "done"; persist(); report("final", { fatal: e.message, log: V.log, errors: V.errors }); });

  return "started";
})()
