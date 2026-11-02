// driver.js — the whole read-only verification flow, as a floating promise so no
// single CDP Runtime.evaluate has to outlive the CLI's internal timeout.
//
// Phases
//   1  reference template mazie_b73_v5_gnome   (trusted click on the trigger,
//                                                 synthetic click on the option:
//                                                 setup only, not measured)
//   2  coordinate switch on
//   3  chr1 + position 1000000
//   4  提取区域  — SYNTHETIC click on purpose (see note below), excluded from INP
//   5  dense-site measurements at the default 10 kb context window
//   6  annotation-type filter, 3 measured rounds of TRUSTED clicks (trigger +
//      option) -> the INP sample
//   7  repeat / TE track: counts, paging controls, independence from the filter
//   8  context-window size 10k/20k/50k (dense-site comparison)
//   9  keyboard a11y on 注释类型 and 参考模板: Tab focus, ArrowDown, Enter, Escape
//  10  performance summary (trusted vs synthetic, P50/max, longtasks) + final
//
// Why 提取区域 is synthetic: on this host a trusted CDP click on that button was
// observed (2026-10-18, evidence 2026-10-18-browser-annotation-filter §9) to
// kill the Chrome renderer, which would destroy the rest of the run. A DOM
// .click() is dispatched instead and is labelled as such everywhere; it
// contributes long-task information but no Event Timing entry, so it is NOT
// counted in the INP sample. Phase 10b re-tests a trusted click at the very end,
// after every artefact has been POSTed, and reports whether the renderer
// survived.
(() => {
  const W = window.__D;
  if (!W) return "no-bootstrap";
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const step = W.step, fail = W.fail, waitFor = W.waitFor, post = W.post;
  const TYPE_SEL = '[role="combobox"][aria-label="注释类型"]';
  const TPL_SEL = '[aria-label="参考模板"]';
  const SEQID_SEL = "#coordinate-seqid";

  const listboxOptions = () => {
    const lb = document.querySelector('[role="listbox"]');
    if (!lb) return [];
    return Array.from(lb.querySelectorAll('[role="option"]'));
  };
  const openListbox = () => listboxOptions().length > 0;

  const R = {
    startedAt: new Date().toISOString(),
    url: location.href,
    title: document.title,
    phases: {},
    steps: W.log,
  };

  (async () => {
    // ---------- phase 1: reference template --------------------------------
    try {
      const shown = ((document.querySelector(TPL_SEL) || {}).textContent || "").trim();
      const P = { triggerTextBefore: shown };
      const id = W.need("click", { selector: W.markTarget(TPL_SEL), effect: "template listbox opens" });
      await waitFor(openListbox, 90000, "template listbox");
      W.clearNeed(id, "listbox open");
      P.options = listboxOptions().map((o, i) => ({ index: i, text: o.textContent.trim(), selected: o.getAttribute("aria-selected") }));
      P.hasSearchField = !!document.querySelector('input[type="search"]');
      const target = listboxOptions().find((o) => /mazie_b73/.test(o.textContent));
      if (!target) throw new Error("mazie_b73 template not in list; options=" + JSON.stringify(P.options.slice(0, 12)));
      const label = target.textContent.trim();
      target.click(); // option rows are not inside a <label>: synthetic is fine, setup only
      await sleep(2500);
      P.selectedText = label;
      P.triggerTextAfter = ((document.querySelector(TPL_SEL) || {}).textContent || "").trim();
      P.expandedAfter = (document.querySelector(TPL_SEL) || {}).getAttribute
        ? document.querySelector(TPL_SEL).getAttribute("aria-expanded")
        : null;
      R.phases.template = P;
      step("template.selected", P);
    } catch (e) {
      fail("template", e);
      R.phases.template = { error: e.message };
    }

    // ---------- phase 2: coordinate switch ---------------------------------
    try {
      const sw = await waitFor(
        () => document.querySelector('[role="switch"][aria-label="坐标设计"]') || document.querySelector('[role="switch"]'),
        60000,
        "[role=switch]"
      );
      const before = { aria: sw.getAttribute("aria-label"), checked: sw.getAttribute("aria-checked") };
      if (sw.getAttribute("aria-checked") !== "true") sw.click();
      await sleep(1500);
      const after = document.querySelector('[role="switch"][aria-label="坐标设计"]') || sw;
      R.phases.coordinateSwitch = { before: before, checkedAfter: after.getAttribute("aria-checked"), state: after.getAttribute("data-state") };
      step("coordinateSwitch", R.phases.coordinateSwitch);
      if (after.getAttribute("aria-checked") !== "true") throw new Error("coordinate switch did not turn on");
    } catch (e) {
      fail("coordinateSwitch", e);
      R.phases.coordinateSwitch = { error: e.message };
    }

    // ---------- phase 3: chr1 + 1000000 ------------------------------------
    try {
      await waitFor(() => { const e = document.querySelector(SEQID_SEL); return e && !e.disabled ? e : null; }, 60000, SEQID_SEL + " enabled");
      const id = W.need("click", { selector: W.markTarget(SEQID_SEL), effect: "chr listbox opens" });
      await waitFor(openListbox, 90000, "seqid listbox");
      W.clearNeed(id, "listbox open");
      R.phases.seqidOptions = listboxOptions().slice(0, 8).map((o, i) => ({ index: i, text: o.textContent.trim() }));
      const target = listboxOptions().find((o) => o.textContent.trim() === "chr1");
      if (!target) throw new Error("chr1 not found in seqid list; first=" + JSON.stringify(R.phases.seqidOptions));
      target.click(); // setup only, synthetic
      await sleep(2000);
      R.phases.seqid = { selected: "chr1", triggerText: (document.querySelector(SEQID_SEL) || {}).textContent };
      step("seqid.selected", R.phases.seqid);

      const pos = await waitFor(() => document.querySelector("#design-coordinate-position"), 30000, "#design-coordinate-position");
      W.setNative(pos, "1000000");
      await sleep(800);
      const up = document.querySelector("#design-coordinate-upstream");
      const down = document.querySelector("#design-coordinate-downstream");
      R.phases.coordinateInputs = {
        position: pos.value,
        upstreamDesign: up ? up.value : null,
        downstreamDesign: down ? down.value : null,
        note: "upstream/downstream size the DESIGN SEQUENCE; the context window size is chosen separately (图谱窗口)",
      };
      step("coordinateInputs", R.phases.coordinateInputs);
    } catch (e) {
      fail("coordinateInputs", e);
      R.phases.coordinateInputs = { error: e.message };
    }

    // ---------- phase 4: 提取区域 (SYNTHETIC on purpose) --------------------
    try {
      const btn = await waitFor(
        () => Array.from(document.querySelectorAll("button, [role='button']")).find((n) => (n.textContent || "").indexOf("提取区域") >= 0 && !n.disabled) || null,
        60000,
        "提取区域 button"
      );
      const t = performance.now();
      step("extractRegion.clicked", { trusted: false, why: "a trusted CDP click on this button killed the renderer in the 2026-10-18 B73 run; excluded from INP" });
      W.synthetic.push({ what: "提取区域", atMs: W.now(), excludedFromInp: true });
      btn.click();
      const seq = await waitFor(() => {
        const s = document.querySelector("#design-sequence");
        if (!s) return null;
        const len = (s.value !== undefined ? s.value : s.textContent) || "";
        return len.length > 500 ? s : null;
      }, 180000, "#design-sequence length > 500");
      R.phases.extract = {
        trusted: false,
        excludedFromInp: true,
        sequenceReadyMs: Math.round(performance.now() - t),
        sequenceLength: (seq.value || seq.textContent || "").length,
        sequenceHead: (seq.value || seq.textContent || "").slice(0, 40),
      };
      step("extractRegion.sequenceReady", R.phases.extract);
      await waitFor(
        () => document.querySelectorAll("[data-feature-id]").length > 0,
        120000,
        "features rendered"
      );
      await sleep(2500);
    } catch (e) {
      fail("extractRegion", e);
      R.phases.extract = { error: e.message, trusted: false, excludedFromInp: true };
    }

    // ---------- phase 5: dense-site state at the default 10 kb window ------
    R.phases.denseBaseline = W.snapshot("dense-baseline-10kb");
    step("dense.baseline", R.phases.denseBaseline);
    // Ask the shell for a screenshot while the dense window is on screen.
    W.post("need", { needId: ++W.needSeq, op: "shot", name: "dense-10kb-baseline" });
    await sleep(2500);

    // ---------- phase 6: three measured TRUSTED filter rounds --------------
    const rounds = [];
    const pickByText = async (matcher, label) => {
      const opts = listboxOptions();
      const target = opts.find((o) => matcher(o.textContent.trim()));
      if (!target) throw new Error("option " + label + " not found; options=" + JSON.stringify(opts.map((o) => o.textContent.trim())));
      return target;
    };
    const roundSpecs = [
      { name: "exon", matcher: (t) => /^exon/.test(t), label: "exon" },
      { name: "CDS", matcher: (t) => /^CDS/.test(t), label: "CDS" },
      { name: "全部", matcher: (t) => t === "全部", label: "全部" },
    ];
    for (let i = 0; i < roundSpecs.length; i++) {
      const spec = roundSpecs[i];
      const rec = { round: i + 1, target: spec.label };
      try {
        const trigger = await waitFor(() => document.querySelector(TYPE_SEL), 30000, TYPE_SEL);
        rec.before = W.snapshot("before-" + spec.name);
        // (a) trusted click on the trigger: inside a <label>, a synthetic click
        //     opens and immediately closes the popover, so this must be real.
        const id1 = W.need("click", { selector: W.markTarget(trigger), effect: "type menu opens", round: rec.round });
        await waitFor(openListbox, 90000, "type menu open");
        W.clearNeed(id1, "menu open");
        rec.menu = {
          triggerExpanded: trigger.getAttribute("aria-expanded"),
          hasSearchField: !!document.querySelector('input[type="search"]'),
          options: listboxOptions().map((o, k) => ({ index: k, text: o.textContent.trim(), selected: o.getAttribute("aria-selected") })),
          focusAfterOpen: W.describe(document.activeElement),
        };
        const target = await pickByText(spec.matcher, spec.label);
        // (b) trusted click on the option row as well, so the whole
        //     open->select->fetch->render path is a real user interaction.
        const id2 = W.need("click", { selector: W.markTarget(target), effect: "menu closes with " + spec.label, round: rec.round });
        const t = performance.now();
        await waitFor(() => !openListbox() || document.querySelector(TYPE_SEL).getAttribute("aria-expanded") === "false", 90000, "type menu closed");
        W.clearNeed(id2, "menu closed");
        await waitFor(
          () => {
            const tr = document.querySelector(TYPE_SEL);
            return tr && tr.textContent.indexOf(spec.label === "全部" ? "全部" : spec.label) === 0;
          },
          30000,
          "trigger text = " + spec.label
        );
        await sleep(2500);
        rec.after = W.snapshot("after-" + spec.name);
        rec.settleMs = Math.round(performance.now() - t);
        rec.selectedText = rec.after.typeTriggerText;
        rec.chip = rec.after.filterChip;
        rec.trustedClicks = 2;
        rec.countedInInp = true;
      } catch (e) {
        fail("filterRound:" + spec.label, e);
        rec.error = e.message;
        rec.countedInInp = false;
        try { rec.after = W.snapshot("after-failed-" + spec.name); } catch (_) {}
      }
      rounds.push(rec);
      step("filter.round", rec);
      if (i === 0) {
        W.post("need", { needId: ++W.needSeq, op: "shot", name: "filter-exon-applied" });
        await sleep(2500);
      }
      await sleep(600);
    }
    R.phases.filterRounds = rounds;

    // ---------- phase 7: repeat / TE track --------------------------------
    try {
      const base = W.snapshot("repeat-check");
      R.phases.repeat = {
        repeatPageSummary: base.repeatPageSummary,
        repeatNodesInSvg: base.dataFeatureIdRepeatTrack,
        referenceNodesInSvg: base.dataFeatureIdReferenceTrack,
        totalNodesInSvg: base.dataFeatureIdTotal,
        repeatPagePrevButtons: base.repeatPagePrev,
        repeatPageNextButtons: base.repeatPageNext,
        perRoundRepeatSummary: rounds.map((r) => ({
          round: r.round,
          target: r.target,
          repeatPageSummary: r.after ? r.after.repeatPageSummary : null,
          repeatNodesInSvg: r.after ? r.after.dataFeatureIdRepeatTrack : null,
          referenceNodesInSvg: r.after ? r.after.dataFeatureIdReferenceTrack : null,
        })),
        note: "repeat/TE is a separate track, never an entry of the 注释类型 filter (GenomeContextPanel.jsx:1342-1344)",
      };
      step("repeat.track", R.phases.repeat);
    } catch (e) {
      fail("repeatTrack", e);
      R.phases.repeat = { error: e.message };
    }

    // ---------- phase 8: context window sizes (dense comparison) ----------
    const windowSizes = [];
    for (const size of ["20000", "50000", "10000"]) {
      try {
        const sel = '[role="combobox"][aria-label="图谱窗口"]';
        const trigger = await waitFor(() => document.querySelector(sel), 20000, sel);
        const id = W.need("click", { selector: W.markTarget(trigger), effect: "window menu opens for " + size });
        await waitFor(openListbox, 60000, "window menu");
        W.clearNeed(id, "menu open");
        const target = listboxOptions().find((o) => o.textContent.trim() === size + " kb" || o.textContent.trim().replace(/[^\d]/g, "") === String(Number(size) / 1000));
        if (!target) throw new Error("window option " + size + " kb not found; options=" + JSON.stringify(listboxOptions().map((o) => o.textContent.trim())));
        const sel2 = W.markTarget(target);
        // The window-size control is not a measurement target: synthetic option
        // click keeps the trusted budget for the filter rounds.
        const opt = document.querySelector(sel2);
        opt.click();
        await sleep(3500);
        const snap = W.snapshot("window-" + size);
        snap.selectedLabel = target.textContent.trim();
        windowSizes.push(snap);
        step("window.size", snap);
        await sleep(800);
      } catch (e) {
        fail("windowSize:" + size, e);
        windowSizes.push({ size: size, error: e.message });
      }
    }
    R.phases.windowSizes = windowSizes;

    // ---------- phase 9: keyboard accessibility ---------------------------
    const kb = { typeCombobox: {}, templateCombobox: {} };
    const tabbable = () =>
      Array.from(document.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])')).filter(
        (el) => el.offsetParent !== null || el.getClientRects().length
      );
    try {
      const trigger = await waitFor(() => document.querySelector(TYPE_SEL), 20000, TYPE_SEL);
      const list = tabbable();
      kb.typeCombobox.domIndexInTabbables = list.indexOf(trigger);
      kb.typeCombobox.totalTabbables = list.length;
      const focusPathStart = W.focusPath.length;
      const keyPathStart = W.keyLog.length;
      // Tab from the document start until the trigger takes focus. The shell
      // presses real Tab keys; this page only watches what focus does.
      document.body.setAttribute("tabindex", "-1");
      document.body.focus();
      kb.typeCombobox.focusBefore = W.describe(document.activeElement);
      W.post("need", { needId: ++W.needSeq, op: "tabUntil", selector: TYPE_SEL, max: Math.min(list.length + 4, 80), why: "Tab focus reachability" });
      const reached = await waitFor(() => document.activeElement === trigger, 120000, "Tab focus on 注释类型 combobox").catch((e) => {
        W.post("focusReached", { reached: false, error: e.message, activeElement: W.describe(document.activeElement) });
        return null;
      });
      kb.typeCombobox.tabReached = !!reached;
      kb.typeCombobox.focusAfterTab = W.describe(document.activeElement);
      kb.typeCombobox.focusPathSince = W.focusPath.slice(focusPathStart).map((f) => f.target);
      kb.typeCombobox.keyPathSince = W.keyLog.slice(keyPathStart).map((k) => ({ type: k.type, key: k.key, isTrusted: k.isTrusted }));
      step("a11y.type.tab", kb.typeCombobox);

      if (reached) {
        // ArrowDown must open the menu (SearchableSelect trigger key handler).
        await W.trustedKeys(["ArrowDown"]);
        await sleep(900);
        kb.typeCombobox.afterArrowDown = {
          expanded: trigger.getAttribute("aria-expanded"),
          listboxOpen: openListbox(),
          activeElement: W.describe(document.activeElement),
          activedescendant: trigger.getAttribute("aria-activedescendant"),
          listboxActiveDescendant: (document.querySelector('[role="listbox"]') || {}).ariaActiveDescendant || null,
        };
        W.post("need", { needId: ++W.needSeq, op: "shot", name: "keyboard-type-menu-open" });
        await sleep(3000);
        await W.trustedKeys(["ArrowDown"]);
        await sleep(700);
        kb.typeCombobox.afterSecondArrowDown = {
          expanded: trigger.getAttribute("aria-expanded"),
          activeElement: W.describe(document.activeElement),
          optionsSelectedState: listboxOptions().map((o) => o.getAttribute("aria-selected")),
        };
        step("a11y.type.arrow", kb.typeCombobox.afterSecondArrowDown);
        // Enter selects the highlighted option.
        await W.trustedKeys(["Enter"]);
        await sleep(2500);
        kb.typeCombobox.afterEnter = {
          expanded: trigger.getAttribute("aria-expanded"),
          triggerText: trigger.textContent.trim(),
          chip: (document.querySelector('[data-testid="feature-type-filter-chip"]') || {}).textContent || null,
          snapshot: W.snapshot("after-keyboard-enter"),
        };
        step("a11y.type.enter", { expanded: kb.typeCombobox.afterEnter.expanded, triggerText: kb.typeCombobox.afterEnter.triggerText, chip: kb.typeCombobox.afterEnter.chip });
        // Escape must close a menu and return focus to the trigger.
        await W.trustedKeys(["ArrowDown"]);
        await sleep(800);
        const openedAgain = trigger.getAttribute("aria-expanded");
        await W.trustedKeys(["Escape"]);
        await sleep(800);
        kb.typeCombobox.afterEscape = {
          expandedBeforeEscape: openedAgain,
          expandedAfterEscape: trigger.getAttribute("aria-expanded"),
          listboxOpen: openListbox(),
          activeElement: W.describe(document.activeElement),
          focusReturnedToTrigger: document.activeElement === trigger,
        };
        step("a11y.type.escape", kb.typeCombobox.afterEscape);
      }
    } catch (e) {
      fail("a11y.type", e);
      kb.typeCombobox.error = e.message;
    }

    try {
      const trigger = await waitFor(() => document.querySelector(TPL_SEL), 20000, TPL_SEL);
      const list = tabbable();
      kb.templateCombobox.domIndexInTabbables = list.indexOf(trigger);
      const fStart = W.focusPath.length;
      // The template trigger is the first control of the panel; from the
      // document start it needs fewer presses, but the shell is told the exact
      // ceiling anyway.
      document.body.focus();
      W.post("need", { needId: ++W.needSeq, op: "tabUntil", selector: TPL_SEL, max: Math.max(4, Math.min((list.indexOf(trigger) + 4) || list.length + 4, 80)), why: "Tab focus reachability" });
      const reached = await waitFor(() => document.activeElement === trigger, 120000, "Tab focus on 参考模板 combobox").catch((e) => {
        W.post("focusReached", { reached: false, error: e.message, activeElement: W.describe(document.activeElement) });
        return null;
      });
      kb.templateCombobox.tabReached = !!reached;
      kb.templateCombobox.focusAfterTab = W.describe(document.activeElement);
      kb.templateCombobox.focusPathSince = W.focusPath.slice(fStart).map((f) => f.target);
      step("a11y.template.tab", kb.templateCombobox);
      if (reached) {
        await W.trustedKeys(["ArrowDown"]);
        await sleep(1000);
        kb.templateCombobox.afterArrowDown = {
          expanded: trigger.getAttribute("aria-expanded"),
          listboxOpen: openListbox(),
          optionCount: listboxOptions().length,
          activeElement: W.describe(document.activeElement),
          activedescendant: trigger.getAttribute("aria-activedescendant"),
        };
        W.post("need", { needId: ++W.needSeq, op: "shot", name: "keyboard-template-menu-open" });
        await sleep(3000);
        step("a11y.template.arrow", kb.templateCombobox.afterArrowDown);
        await W.trustedKeys(["Escape"]);
        await sleep(900);
        kb.templateCombobox.afterEscape = {
          expanded: trigger.getAttribute("aria-expanded"),
          listboxOpen: openListbox(),
          activeElement: W.describe(document.activeElement),
          focusReturnedToTrigger: document.activeElement === trigger,
          triggerText: trigger.textContent.trim(),
        };
        step("a11y.template.escape", kb.templateCombobox.afterEscape);
      }
    } catch (e) {
      fail("a11y.template", e);
      kb.templateCombobox.error = e.message;
    }
    R.phases.keyboard = kb;

    // ---------- phase 10: performance summary ------------------------------
    const evs = W.events.slice();
    const trusted = evs.filter((e) => e.isTrusted);
    const untrusted = evs.filter((e) => !e.isTrusted);
    const byInteraction = {};
    for (const e of evs) {
      if (!e.interactionId) continue;
      if (!byInteraction[e.interactionId]) byInteraction[e.interactionId] = { interactionId: e.interactionId, events: [], latencyMs: 0, allTrusted: true };
      const b = byInteraction[e.interactionId];
      b.events.push({ name: e.name, duration: e.duration, isTrusted: e.isTrusted });
      b.latencyMs = Math.max(b.latencyMs, e.duration);
      if (!e.isTrusted) b.allTrusted = false;
    }
    const inter = Object.values(byInteraction).sort((a, b) => a.latencyMs - b.latencyMs);
    const lat = inter.map((x) => x.latencyMs);
    const median = (a) => (a.length ? (a.length % 2 ? a[(a.length - 1) / 2] : (a[a.length / 2 - 1] + a[a.length / 2]) / 2) : null);
    const pct = (a, p) => {
      if (!a.length) return null;
      const idx = Math.min(a.length - 1, Math.max(0, Math.ceil((p / 100) * a.length) - 1));
      return a[idx];
    };
    const lt = W.longtasks.slice().sort((a, b) => b.duration - a.duration);
    R.phases.performance = {
      installedAtIso: W.installedAtIso,
      observers: W.perfOk,
      eventTimingTotal: evs.length,
      eventTimingTrusted: trusted.length,
      eventTimingUntrusted: untrusted.length,
      trustedEventNames: trusted.reduce((acc, e) => ((acc[e.name] = (acc[e.name] || 0) + 1), acc), {}),
      untrustedEventNames: untrusted.reduce((acc, e) => ((acc[e.name] = (acc[e.name] || 0) + 1), acc), {}),
      interactions: inter,
      interactionCount: inter.length,
      inpN: lat.length,
      inpP50Ms: median(lat),
      inpP75Ms: pct(lat, 75),
      inpMaxMs: lat.length ? lat[lat.length - 1] : null,
      inpAllTrusted: inter.every((x) => x.allTrusted),
      syntheticDispatched: W.synthetic,
      longTaskCount: lt.length,
      longTaskOver50ms: lt.filter((t) => t.duration >= 50).length,
      longTaskMaxMs: lt.length ? lt[0].duration : 0,
      longTasksTop: lt.slice(0, 10),
      keyEventsSeen: W.keyLog.length,
      keyEventsTrusted: W.keyLog.filter((k) => k.isTrusted).length,
      note:
        "durationThreshold=16ms means interactions faster than 16 ms are not reported and durations are quantised to 8 ms; n<50 is NOT a formal INP baseline.",
    };
    step("performance.summary", {
      interactions: inter.length,
      p50: R.phases.performance.inpP50Ms,
      max: R.phases.performance.inpMaxMs,
      trusted: trusted.length,
      untrusted: untrusted.length,
      longTasks: lt.length,
    });

    R.api = W.apiEntries();
    R.finalSnapshot = W.snapshot("final");
    R.errors = W.errors;
    R.finishedAt = new Date().toISOString();
    R.totalMs = W.now();
    post("final", R);
    W.phase = "done";
    step("driver.done", { totalMs: R.totalMs, errors: W.errors.length });
    post("final-done", { totalMs: R.totalMs, interactions: inter.length });
  })().catch((e) => {
    fail("fatal", e);
    post("final", { fatal: e.message, errors: W.errors, steps: W.log });
    post("final-done", { fatal: e.message });
  });

  return "driver-started";
})()
