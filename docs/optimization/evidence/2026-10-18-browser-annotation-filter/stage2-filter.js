// Stage 2: measure the annotation-type filter itself.
//
// CORRECTION to the original runbook: `select[aria-label="注释类型"]` does not
// exist in this UI. frontend/src/components/ui/select.jsx renders every
// dropdown through SearchableSelect, so the type filter is
//   <button id=... role="combobox" aria-label="注释类型">
// and its choices are `button[role="option"]` rows, not <option> elements.
// Selecting one needs a TRUSTED click on the trigger (nested in a <label>, a
// synthetic .click() bubbles to the label and closes the menu again); the
// option click itself works fine synthetically.
//
// Same crash-proof reporting as driver.js: every step is POSTed to the
// collector on 127.0.0.1:8899, because this host's renderer dies without it.
(() => {
  const V = (window.__V2 = { done: false, phase: "starting", t0: Date.now(), log: [], errors: [], result: null });
  const now = () => Date.now() - V.t0;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const report = (kind, body) => {
    try {
      fetch("http://127.0.0.1:8899/", {
        method: "POST", mode: "no-cors", keepalive: true,
        headers: { "content-type": "text/plain;charset=UTF-8" },
        body: JSON.stringify(Object.assign({ kind: kind, atMs: now(), at: new Date().toISOString(), url: location.href }, body))
      }).catch(() => {});
    } catch (e) {}
  };
  const step = (k, d) => { V.log.push({ atMs: now(), step: k, detail: d === undefined ? null : d }); V.phase = k; report("step2", { step: k, detail: d === undefined ? null : d }); };
  const fail = (k, e) => { V.errors.push({ atMs: now(), where: k, message: (e && e.message) ? e.message : String(e) }); step(k + ":FAILED", (e && e.message) || String(e)); };
  const waitFor = async (fn, ms, label) => {
    const end = Date.now() + ms; let last = null;
    while (Date.now() < end) {
      try { last = fn(); if (last) return last; } catch (e) { last = "threw:" + e.message; }
      await sleep(200);
    }
    throw new Error("timeout(" + ms + "ms) waiting for " + label + " last=" + JSON.stringify(last));
  };
  const snapshot = (tag) => {
    const q = (s) => { try { return document.querySelectorAll(s).length; } catch (e) { return -1; } };
    const summary = document.querySelector('[data-testid="feature-page-summary"]');
    const chip = document.querySelector('[data-testid="feature-type-filter-chip"]');
    const unavailable = document.querySelector('[data-testid="feature-type-unavailable"]');
    const seq = document.querySelector("#design-sequence");
    const ff = document.querySelector("[data-feature-id]");
    return {
      tag: tag, atMs: now(),
      dataFeatureId: q("[data-feature-id]"), svgFeatureNodes: q("svg [data-feature-id]"),
      pageSummary: summary ? summary.textContent.trim() : null,
      filterChipText: chip ? chip.textContent.trim() : null,
      typeUnavailableChip: unavailable ? unavailable.getAttribute("aria-label") : null,
      designSequenceLength: seq ? ((seq.value !== undefined ? seq.value : seq.textContent) || "").length : -1,
      firstFeatureHtml: ff ? ff.outerHTML.slice(0, 260) : null
    };
  };

  (async () => {
    const R = { startedAt: new Date().toISOString(), url: location.href, steps: [] };
    R.steps = V.log;
    // Everything already observed in stage 1, re-read for the record.
    R.baseline = {
      hasNativeSelect: !!document.querySelector('select[aria-label="注释类型"]'),
      filterCandidates: Array.from(document.querySelectorAll('[aria-label="注释类型"]')).map((e) => ({ tag: e.tagName, role: e.getAttribute("role"), id: e.id, expanded: e.getAttribute("aria-expanded") })),
      allSelects: Array.from(document.querySelectorAll("select")).map((s) => ({ id: s.id, aria: s.getAttribute("aria-label") })),
      featureTestIds: Array.from(document.querySelectorAll('[data-testid*="feature"]')).map((n) => n.getAttribute("data-testid")).filter((v, i, a) => a.indexOf(v) === i)
    };
    step("stage2.baseline", R.baseline);

    try {
      const trigger = await waitFor(() => document.querySelector('[role="combobox"][aria-label="注释类型"]'), 30000, '[role=combobox][aria-label="注释类型"]');
      R.filterTrigger = { tag: trigger.tagName, role: trigger.getAttribute("role"), expanded: trigger.getAttribute("aria-expanded"), text: trigger.textContent.trim(), dataSelectValue: trigger.getAttribute("data-select-value") };
      step("filter.triggerFound", R.filterTrigger);
      R.before = snapshot("before-filter");
      step("filter.before", R.before);

      step("needTrustedClick", { selector: '[role="combobox"][aria-label="注释类型"]', via: "ab.sh click" });
      await waitFor(() => { const lb = document.querySelector('[role="listbox"]'); return lb && lb.querySelectorAll('[role="option"]').length ? lb : null; }, 90000, "type menu open");

      const options = Array.from(document.querySelectorAll('[role="option"]')).map((o, i) => ({ index: i, text: o.textContent.trim(), selected: o.getAttribute("aria-selected") }));
      R.filterOptions = options;
      step("filter.options", options);
      const searchField = !!document.querySelector('input[type="search"]');
      R.filterHasSearchField = searchField;

      const target = options.find((o, i) => i > 0 && !/^全部$/.test(o.text));
      if (!target) throw new Error("no non-empty option beyond 全部; options=" + JSON.stringify(options));
      const t = performance.now();
      const optEl = Array.from(document.querySelectorAll('[role="option"]')).find((o) => o.textContent.trim() === target.text);
      optEl.click();
      step("filter.selected", { text: target.text });
      await sleep(2500);
      await waitFor(() => document.querySelector('[data-testid="feature-type-filter-chip"]') !== null, 10000, "filter chip").catch(() => {});
      R.after = snapshot("after-filter");
      R.filter = {
        found: true,
        options: options,
        selectedText: target.text,
        featureCountBefore: R.before.dataFeatureId,
        featureCountAfter: R.after.dataFeatureId,
        pageSummaryBefore: R.before.pageSummary,
        pageSummaryAfter: R.after.pageSummary,
        chipText: R.after.filterChipText,
        triggerTextAfter: ((document.querySelector('[role="combobox"][aria-label="注释类型"]') || {}).textContent || "").trim(),
        dispatchAndSettleMs: Math.round(performance.now() - t)
      };
      step("filter.applied", R.filter);
    } catch (e) { fail("annotationTypeFilter", e); R.filter = { found: false, error: (e && e.message) || String(e), snapshot: snapshot("filter-failed") }; }

    // timings still live on the same document
    try {
      const res = performance.getEntriesByType("resource").filter((r) => r.name.indexOf("/api/") >= 0)
        .map((r) => ({ name: r.name.replace(location.origin, ""), durationMs: Math.round(r.duration * 100) / 100, startMs: Math.round(r.startTime), transferSize: r.transferSize, responseStatus: r.responseStatus !== undefined ? r.responseStatus : null, initiatorType: r.initiatorType }));
      const d = res.map((r) => r.durationMs).sort((a, b) => a - b);
      R.api = { count: res.length, entries: res, summary: d.length ? { min: d[0], median: d[Math.floor(d.length / 2)], p95: d[Math.min(d.length - 1, Math.floor(d.length * 0.95))], max: d[d.length - 1], over200ms: d.filter((x) => x > 200).length, over1000ms: d.filter((x) => x > 1000).length } : null };
      step("api.timings", R.api.summary);
    } catch (e) { fail("apiTimings", e); }
    try {
      const nav = performance.getEntriesByType("navigation")[0];
      R.navigation = nav ? { domContentLoaded: Math.round(nav.domContentLoadedEventEnd), load: Math.round(nav.loadEventEnd), type: nav.type } : null;
      R.paint = performance.getEntriesByType("paint").map((p) => ({ name: p.name, atMs: Math.round(p.startTime) }));
      const v = window.__verify || { eventTiming: [], longTasks: [] };
      const evs = v.eventTiming.slice();
      const byInp = evs.filter((e) => e.interactionId > 0);
      const lt = v.longTasks.slice().sort((a, b) => b.duration - a.duration);
      R.performance = {
        eventTimingTotal: evs.length,
        eventTimingTrusted: evs.filter((e) => e.isTrusted).length,
        eventTimingWithInteractionId: byInp.length,
        inpObtained: byInp.length > 0,
        inpNote: byInp.length > 0 ? "interactionId present; max interaction latency " + Math.max.apply(null, byInp.map((e) => e.duration)) + "ms"
          : "INP 未取得，仅有长任务代理（交互由 CDP/CDS 派发的合成事件驱动，DOM 合成事件不计入 Event Timing；本轮 event 条目均为 untrusted 且 interactionId=0）",
        topEventTiming: evs.slice().sort((a, b) => b.duration - a.duration).slice(0, 15),
        longTaskCount: lt.length, longTaskOver50ms: lt.filter((t) => t.duration >= 50).length,
        longTaskMaxMs: lt.length ? lt[0].duration : 0,
        longTaskTotalMs: Math.round(lt.reduce((s, t) => s + t.duration, 0)),
        longTasksTop: lt.slice(0, 15)
      };
      step("performance.summary", R.performance);
    } catch (e) { fail("performanceSummary", e); }

    R.finishedAt = new Date().toISOString();
    R.totalMs = now();
    R.errors = V.errors;
    V.result = JSON.stringify(R);
    V.done = true; V.phase = "done";
    report("final2", R);
  })().catch((e) => { fail("fatal", e); report("final2", { fatal: e.message, log: V.log, errors: V.errors }); V.done = true; });

  return "started2";
})()
