// stage1.js — Escape focus reproduction on the searchable 注释类型 combobox.
//
// WHAT IS MEASURED (first hand, in the page):
//   * a trusted keydown(Escape) probe (document, CAPTURE phase) samples the DOM
//     before the app's own handler runs and again after it settles
//     (microtask / rAF / setTimeout 0 / setTimeout 120);
//   * every sample records a fully decodable path of document.activeElement
//     (tagName / id / role / aria-label / class fragment / text), the trigger's
//     aria-expanded + disabled, and whether a [role=listbox] is still open.
//
// TRIAL SEQUENCES (all keys/clicks are TRUSTED, issued by the shell through the
// marker relay — a synthetic .click() on a <label>-embedded trigger opens and
// immediately closes the popover, so it cannot be used here):
//   A: open -> select an option (menu closes by itself) -> Escape
//   B: open -> Escape                      (listbox IS open when Escape lands)
//   C: open -> Escape -> immediately re-open -> Escape   (race probe)
//   D: open -> ArrowDown -> Escape                      (race probe)
//
// Group A is split: trials 1-12 re-select the value that is already active
// (no refetch), trials 13-24 switch to a different feature type (a refetch +
// re-render happens between the select and the Escape).
(() => {
  const W = window.__D;
  if (!W) return "no-bootstrap";
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const TYPE_SEL = '[role="combobox"][aria-label="注释类型"]';
  const N_A = 24, N_B = 24, N_C = 8, N_D = 8;

  // ---------------------------------------------------------------- helpers
  const trig = () => document.querySelector(TYPE_SEL);
  const listboxState = () => {
    const lb = document.querySelector('[role="listbox"]');
    return {
      listboxPresent: !!lb,
      optionCount: lb ? lb.querySelectorAll('[role="option"]').length : 0,
    };
  };
  const triggerState = () => {
    const t = trig();
    if (!t) return { present: false };
    return {
      present: true,
      ariaExpanded: t.getAttribute("aria-expanded"),
      disabled: t.disabled === true,
      dataSelectValue: t.getAttribute("data-select-value"),
      text: (t.textContent || "").trim().slice(0, 40),
    };
  };
  const activeState = () => {
    const a = document.activeElement;
    const t = trig();
    return {
      described: W.describe(a),
      isTriggerNode: t !== null && a === t,
      matchesTypeTrigger: !!(a && a.matches && a.matches(TYPE_SEL)),
      isBody: a === document.body,
      isSearchInput: !!(a && a.tagName === "INPUT" && a.type === "search"),
      classFragment: ((a && a.getAttribute && a.getAttribute("class")) || "").split(/\s+/).slice(0, 4).join("."),
    };
  };
  const fullSample = (tag) => ({
    tag,
    atMs: W.now(),
    active: activeState(),
    trigger: triggerState(),
    listbox: listboxState(),
    scrollY: window.scrollY,
    focusPathLen: W.focusPath.length,
    keyLogLen: W.keyLog.length,
  });

  // ------------------------------- trusted-Escape probe (from bootstrap.js)
  // bootstrap.js already records every TRUSTED keydown (Escape included) into
  // W.keyProbes with before/after samples; stage1 only reads them back.
  W.trial = null;
  const escapeProbes = () => W.keyProbes.filter((p) => p.key === "Escape");

  // --------------------------------------------------- marker conveniences
  // W.trustedClick (bootstrap.js) scrolls the element into view, hit-tests the
  // click point, retries, and records the geometry of every attempt.
  const clickMarked = (elOrSel, effectFn, labelTxt, timeoutMs) =>
    W.trustedClick(elOrSel, effectFn, labelTxt, { attempts: 3, timeoutMs: timeoutMs || 20000 });
  const pressKeys = (keys, label) => {
    const id = W.need("keys", { keys, effect: label || "" });
    W.clearNeed(id, "dispatched");
    return id;
  };
  const openMenu = (label) =>
    clickMarked(trig(), () => trig() && trig().getAttribute("aria-expanded") === "true", label + ":open");
  const pressEscapeAndWait = async (label) => {
    const n = escapeProbes().length;
    pressKeys(["Escape"], label + ":Escape");
    try {
      await W.waitFor(() => escapeProbes().length > n, 25000, "escape probe for " + label);
    } catch (e) {
      return { ok: false, error: String(e && e.message) };
    }
    return { ok: true, entry: escapeProbes()[escapeProbes().length - 1] };
  };
  const opts0 = () => Array.from(document.querySelectorAll('[role="option"]'));

  // ------------------------------------------------------------------ run
  (async () => {
    const out = {
      stage: "stage1",
      title: "Escape focus reproduction on the searchable 注释类型 combobox",
      startedAt: new Date().toISOString(),
      selector: TYPE_SEL,
      plan: { A: N_A, B: N_B, C: N_C, D: N_D },
      pageUrl: location.href,
      optionLabels: null,
      trials: [],
      preflight: null,
      finishedAt: null,
    };
    const last = (t) => (t.escapeProbe && t.escapeProbe.after && t.escapeProbe.after.settle2
      ? t.escapeProbe.after.settle2.active
      : null);
    const rec = (seq, i, extra, esc) => {
      out.trials.push(Object.assign(
        {
          seq,
          trial: i + 1,
          trialKey: seq + (i + 1),
          afterOpen: null,
          afterSelect: null,
          escapeProbe: esc && esc.entry ? esc.entry : (esc ? { error: esc.error } : null),
        },
        extra || {}
      ));
      W.post("stage1-trial", out.trials[out.trials.length - 1]);
    };

    const trigger = await W.waitFor(() => trig(), 90000, TYPE_SEL);
    await sleep(400);
    out.preflight = {
      triggerText: (trigger.textContent || "").trim(),
      triggerDisabled: trigger.disabled === true,
      featureChip: (() => {
        const n = document.querySelector('[data-testid="feature-type-filter-chip"]');
        return n ? n.textContent.trim() : null;
      })(),
      activeElement: activeState(),
    };

    // Open once to learn the option labels (also proves the trigger is usable).
    await openMenu("preflight");
    out.preflight.optionCount = opts0().length;
    out.optionLabels = opts0().map((o) => (o.textContent || "").trim());
    out.preflight.searchable = out.preflight.optionCount > 5;
    out.preflight.searchInputAfterOpen = activeState();
    await pressEscapeAndWait("preflight");
    out.preflight.afterEscape = activeState();

    // ---- sequence A: open -> select an option -> Escape (menu already closed)
    for (let i = 0; i < N_A; i++) {
      W.trial = { seq: "A", trial: i + 1, note: "open -> select option -> Escape" };
      const openRes = await openMenu("A" + (i + 1));
      const afterOpen = fullSample("after-open-A" + (i + 1));
      const options = opts0();
      const optIdx = i < 12 ? 0 : 1; // first 12 keep the current value, next 12 change it
      const label = options.length ? (options[optIdx].textContent || "").trim() : null;
      let selRes = { ok: false, error: "no options" };
      if (options.length) {
        selRes = await clickMarked(
          options[optIdx],
          () => trig() && trig().getAttribute("aria-expanded") === "false",
          "A" + (i + 1) + ":select",
          30000
        );
      }
      // let a value change settle (a refetch re-renders the panel) before Escape
      await sleep(i < 12 ? 500 : 3000);
      const esc = await pressEscapeAndWait("A" + (i + 1));
      rec("A", i, {
        openOk: openRes.ok,
        selectOk: selRes.ok,
        selectLabel: label,
        selectIndex: optIdx,
        changesValue: i >= 12,
        afterOpen,
        afterSelect: fullSample("after-select-A" + (i + 1)),
      }, esc);
    }

    // ---- sequence B: open -> Escape (the listbox IS open)
    for (let i = 0; i < N_B; i++) {
      W.trial = { seq: "B", trial: i + 1, note: "open -> Escape (listbox open)" };
      const openRes = await openMenu("B" + (i + 1));
      await sleep(300);
      const esc = await pressEscapeAndWait("B" + (i + 1));
      rec("B", i, { openOk: openRes.ok, afterOpen: fullSample("after-open-B" + (i + 1)), afterSelect: null }, esc);
    }

    // ---- sequence C: open -> Escape -> immediately re-open -> Escape
    for (let i = 0; i < N_C; i++) {
      W.trial = { seq: "C", trial: i + 1, note: "open -> Escape -> re-open -> Escape" };
      const open1 = await openMenu("C" + (i + 1) + "a");
      const esc1 = await pressEscapeAndWait("C" + (i + 1) + "a");
      const open2 = await clickMarked(
        trig(),
        () => trig() && trig().getAttribute("aria-expanded") === "true",
        "C" + (i + 1) + "b:reopen",
        20000
      );
      const esc2 = await pressEscapeAndWait("C" + (i + 1) + "b");
      rec("C", i, {
        openOk: open1.ok, reopenOk: open2.ok,
        afterOpen: fullSample("C" + (i + 1) + "-after-open1"),
        afterSelect: null,
        escapeProbe1: esc1.entry || (esc1.error ? { error: esc1.error } : null),
        escapeProbe2: esc2.entry || (esc2.error ? { error: esc2.error } : null),
      }, esc2);
    }

    // ---- sequence D: open -> ArrowDown -> Escape
    for (let i = 0; i < N_D; i++) {
      W.trial = { seq: "D", trial: i + 1, note: "open -> ArrowDown -> Escape" };
      const openRes = await openMenu("D" + (i + 1));
      await sleep(250);
      const beforeArrow = fullSample("D" + (i + 1) + "-before-arrow");
      pressKeys(["ArrowDown"], "D" + (i + 1) + ":ArrowDown");
      await sleep(400);
      const afterArrow = fullSample("D" + (i + 1) + "-after-arrow");
      const esc = await pressEscapeAndWait("D" + (i + 1));
      rec("D", i, {
        openOk: openRes.ok,
        afterOpen: beforeArrow,
        afterArrowDown: afterArrow,
        afterSelect: null,
      }, esc);
    }

    W.trial = null;
    out.finishedAt = new Date().toISOString();
    // Classify every Escape probe of the run by where focus ended up. The
    // classification is derived from the raw samples, not hard-coded per trial.
    const classify = (s) => {
      if (!s) return null;
      const a = s.active || {};
      return {
        tag: a.tag, id: a.id, role: a.role, ariaLabel: a.ariaLabel, type: a.type,
        testid: a.testid, classFragment: a.classFragment, text: a.text,
        isBody: s.activeIsBody === true,
        isSearchInput: a.tag === "INPUT" && a.type === "search",
        onTypeTrigger: a.role === "combobox" && a.ariaLabel === "注释类型",
        listboxPresent: s.listboxPresent === true,
        comboboxes: s.comboboxes || null,
        scrollY: s.scrollY,
      };
    };
    out.escapeClassified = W.keyProbes
      .filter((p) => p.key === "Escape")
      .map((p) => ({
        probeId: p.probeId,
        trial: p.trial,
        before: classify(p.before),
        microtask: classify(p.after && p.after.microtask),
        raf: classify(p.after && p.after.raf),
        settle0: classify(p.after && p.after.settle0),
        settle2: classify(p.after && p.after.settle2),
      }));
    out.summary = {};
    for (const seq of ["A", "B", "C", "D"]) {
      const rows = out.trials.filter((t) => t.seq === seq);
      const got = rows.map((t) => {
        const c = out.escapeClassified.find(
          (e) => e.trial && e.trial.seq === seq && e.trial.trial === t.trial &&
            (!t.escapeProbe || e.probeId === t.escapeProbe.probeId)
        );
        return c ? c.settle2 : null;
      }).filter(Boolean);
      out.summary[seq] = {
        trials: rows.length,
        classified: got.length,
        onTrigger: got.filter((a) => a.onTypeTrigger).length,
        onBody: got.filter((a) => a.isBody).length,
        onSearchInput: got.filter((a) => a.isSearchInput).length,
        other: got.filter((a) => !a.onTypeTrigger && !a.isBody && !a.isSearchInput).length,
        listboxStillOpen: got.filter((a) => a.listboxPresent).length,
      };
    }
    // Every sample of the whole run, dumped separately so the analysis can be
    // re-derived from raw data instead of the summary.
    W.post("final-stage1", out);
    W.post("final-stage1-probes", { probes: W.keyProbes });
    W.post("final-done", { stage: "stage1", trials: out.trials.length });
    return out;
  })().catch((e) => {
    W.fail("fatal", e);
    W.post("final-done", { stage: "stage1", fatal: String(e && e.message) });
  });

  return "stage1-started";
})()
