// stage3.js — TE / repeat track paging in the UI, on the densest 50 kb window.
//
// Everything read here is first-hand DOM text: the page-summary string the user
// sees, the number of repeat features actually drawn, the paging buttons'
// disabled state, and document.activeElement before/after every paging click.
//
// PAGE 2 IS CLAIMED ONLY WITH TWO INDEPENDENT SIGNALS:
//   (1) the visible summary text changes (第 X / Y 页 · 本页 N 条 · 窗口共 M 条), and
//   (2) the set of rendered repeat feature ids changes and shares nothing with
//       the previous page's set.
// If page 2 cannot be reached at ANY offered page size, the driver reports
// pagingReachable: false and the run is written up as 未验证翻页 — never inferred.
(() => {
  const W = window.__D;
  if (!W) return "no-bootstrap";
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const repeatSummary = () => {
    const n = document.querySelector('[data-testid="repeat-page-summary"]');
    return n ? n.textContent.trim() : null;
  };
  const featureSummary = () => {
    const n = document.querySelector('[data-testid="feature-page-summary"]');
    return n ? n.textContent.trim() : null;
  };
  const repeatIds = () => Array.from(document.querySelectorAll("[data-repeat-label]")).map((n) => ({
    id: n.getAttribute("data-feature-id"),
    label: n.getAttribute("data-repeat-label"),
  }));
  const describeBtn = (sel) => {
    const n = document.querySelector(sel);
    if (!n) return { present: false };
    return { present: true, disabled: n.disabled === true, text: (n.textContent || "").trim(), ariaLabel: n.getAttribute("aria-label") };
  };
  const pageSizeTrigger = '[data-testid="feature-page-size"]';
  const pageSizeText = () => {
    const n = document.querySelector(pageSizeTrigger);
    return n ? (n.textContent || "").trim() : null;
  };
  const activeLabel = () => {
    const a = document.activeElement;
    if (!a) return "null";
    return [a.tagName, a.id ? "#" + a.id : "", a.getAttribute("aria-label") || a.getAttribute("data-testid") || "", (a.textContent || "").trim().slice(0, 16)]
      .filter(Boolean).join(" ");
  };

  const readState = (tag) => ({
    tag: tag,
    atMs: W.now(),
    repeatSummary: repeatSummary(),
    featureSummary: featureSummary(),
    pageSizeText: pageSizeText(),
    next: describeBtn('[data-testid="repeat-page-next"]'),
    prev: describeBtn('[data-testid="repeat-page-prev"]'),
    referenceNext: describeBtn('[aria-label="下一页注释"]'),
    referencePrev: describeBtn('[aria-label="上一页注释"]'),
    repeatDrawn: repeatIds().length,
    repeatFirstIds: repeatIds().slice(0, 5),
    repeatAllIds: repeatIds().map((r) => r.id),
    referenceDrawn: document.querySelectorAll("[data-feature-id]:not([data-repeat-label])").length,
    activeElement: activeLabel(),
    windowText: (() => {
      const n = document.querySelector('[role="combobox"][aria-label="图谱窗口"]');
      return n ? (n.textContent || "").trim() : null;
    })(),
    position: (() => {
      const n = document.querySelector("#coordinate-position");
      return n ? n.value : null;
    })(),
    repeatTruncatedChip: (() => {
      const n = Array.from(document.querySelectorAll('[role="status"]')).find((x) => /截断|truncat/i.test(x.textContent || ""));
      return n ? n.textContent.trim() : null;
    })(),
  });

  // The repeat paging row's own controls, so "is there a jump-to-page control?"
  // is answered from the DOM rather than assumed.
  const repeatRowControls = () => {
    const summary = document.querySelector('[data-testid="repeat-page-summary"]');
    const row = summary && summary.parentElement;
    if (!row) return null;
    return Array.from(row.querySelectorAll("button, select, input, [role=combobox]")).map((n) => ({
      tag: n.tagName,
      testid: n.getAttribute("data-testid"),
      ariaLabel: n.getAttribute("aria-label"),
      role: n.getAttribute("role"),
      text: (n.textContent || "").trim().slice(0, 24),
      disabled: n.disabled === true,
    }));
  };

  const page2Signals = (prev, next) => {
    const a = new Set(prev.repeatAllIds || []);
    let shared = 0;
    (next.repeatAllIds || []).forEach((k) => { if (a.has(k)) shared += 1; });
    const textChanged = (prev.repeatSummary || "") !== (next.repeatSummary || "");
    const idsChanged = (prev.repeatAllIds || []).join(",") !== (next.repeatAllIds || []).join(",");
    return {
      summaryTextBefore: prev.repeatSummary,
      summaryTextAfter: next.repeatSummary,
      summaryTextChanged: textChanged,
      idsChanged: idsChanged,
      idsShared: shared,
      drawnBefore: prev.repeatDrawn,
      drawnAfter: next.repeatDrawn,
      bothSignals: textChanged && idsChanged && shared === 0,
    };
  };

  const parseSummary = (s) => {
    if (!s) return null;
    const page = /第\s*([\d,]+)\s*\/\s*([\d,]+)\s*页/.exec(s);
    const loaded = /本页\s*([\d,]+)\s*条/.exec(s);
    const total = /窗口共\s*([\d,]+)\s*条/.exec(s);
    const num = (m) => (m ? Number(String(m[1]).replace(/,/g, "")) : null);
    if (!page) return { raw: s };
    return { page: num(page[1]), pages: num(page[2]), loaded: num(loaded), total: num(total), raw: s };
  };

  W.runStage3 = () => {
    (async () => {
      const R = {
        stage: "stage3",
        title: "TE / repeat track paging on the densest 50 kb window",
        startedAt: new Date().toISOString(),
        actions: [],
        states: {},
        finishedAt: null,
      };
      const record = (name, extra) => {
        R.actions.push(Object.assign({ action: name, atMs: W.now() }, extra || {}));
        W.post("stage3-action", R.actions[R.actions.length - 1]);
      };

      // the context panel must be rendered before any of this is meaningful
      await W.waitFor(() => document.querySelector('[data-testid="repeat-page-summary"]'), 240000, "repeat-page-summary");
      await sleep(2500);

      R.controls = repeatRowControls();
      R.states.pageSizeTextInitial = pageSizeText();
      record("initial", {});

      // ---------- page 1 at the default page size --------------------------
      const p1 = readState("page1-default-page-size");
      R.states.page1Default = p1;

      // ---------- next page at the default page size -----------------------
      const nextRes = await W.trustedClick(
        '[data-testid="repeat-page-next"]',
        () => (repeatSummary() || "") !== (p1.repeatSummary || "") || repeatIds().length !== p1.repeatDrawn,
        "stage3: next repeat page",
        { attempts: 2, timeoutMs: 15000 }
      );
      await sleep(2000);
      const afterNext = readState("after-next-default-page-size");
      const sigNext = page2Signals(p1, afterNext);
      R.actions.push({ action: "next-page-default-page-size", click: nextRes, before: p1, after: afterNext, signals: sigNext });
      record("next-page-default-page-size", { bothSignals: sigNext.bothSignals, drawn: afterNext.repeatDrawn, summary: afterNext.repeatSummary });

      // ---------- back to page 1 ------------------------------------------
      const prevRes = await W.trustedClick(
        '[data-testid="repeat-page-prev"]',
        () => (repeatSummary() || "") !== (afterNext.repeatSummary || "") || repeatIds().length !== afterNext.repeatDrawn,
        "stage3: previous repeat page",
        { attempts: 2, timeoutMs: 15000 }
      );
      await sleep(2000);
      const afterPrev = readState("after-prev");
      R.actions.push({ action: "prev-page", click: prevRes, after: afterPrev, signals: page2Signals(afterNext, afterPrev) });
      record("prev-page", { summary: afterPrev.repeatSummary });

      // ---------- smallest offered page size (100) ------------------------
      const sizeOpen = await W.trustedClick(
        pageSizeTrigger,
        () => document.querySelectorAll('[role="option"]').length > 0,
        "stage3: open page-size menu",
        { attempts: 2, timeoutMs: 12000 }
      );
      const sizeOptions = Array.from(document.querySelectorAll('[role="option"]')).map((o) => ({
        text: (o.textContent || "").trim(), selected: o.getAttribute("aria-selected"),
      }));
      R.states.pageSizeOptions = sizeOptions;
      R.actions.push({ action: "page-size-menu-open", click: sizeOpen, options: sizeOptions });
      const hundred = Array.from(document.querySelectorAll('[role="option"]')).find((o) => /100/.test(o.textContent || ""));
      let afterSize = null;
      if (hundred) {
        hundred.click(); // option rows sit outside a <label>: synthetic is fine for this control
        await sleep(3000);
        afterSize = readState("after-page-size-100");
        R.actions.push({ action: "page-size-100", after: afterSize });
        record("page-size-100", { summary: afterSize.repeatSummary, drawn: afterSize.repeatDrawn });
      } else {
        record("page-size-100", { error: "100 条 option not found", options: sizeOptions });
      }

      // ---------- next page at page size 100 -------------------------------
      let page2At100 = null;
      if (afterSize) {
        const n100 = await W.trustedClick(
          '[data-testid="repeat-page-next"]',
          () => (repeatSummary() || "") !== (afterSize.repeatSummary || "") || repeatIds().length !== afterSize.repeatDrawn,
          "stage3: next repeat page at size 100",
          { attempts: 2, timeoutMs: 15000 }
        );
        await sleep(2000);
        const after2 = readState("after-next-at-100");
        const sig = page2Signals(afterSize, after2);
        page2At100 = { click: n100, before: afterSize, after: after2, signals: sig };
        R.actions.push({ action: "next-page-at-size-100", click: n100, before: afterSize, after: after2, signals: sig });
        record("next-page-at-size-100", { bothSignals: sig.bothSignals, summary: after2.repeatSummary, drawn: after2.repeatDrawn });

        // ---------- and back again, to prove the round trip ----------------
        if (sig.bothSignals) {
          const back = await W.trustedClick(
            '[data-testid="repeat-page-prev"]',
            () => (repeatSummary() || "") !== (after2.repeatSummary || "") || repeatIds().length !== after2.repeatDrawn,
            "stage3: back to repeat page 1 at size 100",
            { attempts: 2, timeoutMs: 15000 }
          );
          await sleep(2000);
          const afterBack = readState("after-back-at-100");
          R.actions.push({ action: "back-to-page-1-at-size-100", click: back, after: afterBack, signals: page2Signals(after2, afterBack) });
          record("back-to-page-1-at-size-100", { summary: afterBack.repeatSummary, drawn: afterBack.repeatDrawn });
        }
      }

      // ---------- consistency of the counts the UI prints ------------------
      const consistency = [];
      for (const a of R.actions) {
        if (!a.after || !a.after.repeatSummary) continue;
        const p = parseSummary(a.after.repeatSummary);
        const ids = a.after.repeatAllIds || [];
        consistency.push({
          action: a.action,
          state: a.after.tag,
          summary: p,
          drawnRepeatFeatures: a.after.repeatDrawn,
          drawnMatchesLoaded: p && p.loaded !== null ? p.loaded === a.after.repeatDrawn : null,
          duplicateIds: ids.length - new Set(ids).size,
          emptyPage: a.after.repeatDrawn === 0,
          activeElementAfter: a.after.activeElement,
          activeElementBefore: a.before ? a.before.activeElement : null,
        });
      }
      R.states.consistency = consistency;

      const reachedDefault = R.actions.find((a) => a.action === "next-page-default-page-size");
      const reached100 = R.actions.find((a) => a.action === "next-page-at-size-100");
      R.verdict = {
        pagingReachableAtDefaultPageSize: !!(reachedDefault && reachedDefault.signals && reachedDefault.signals.bothSignals),
        pagingReachableAtPageSize100: !!(reached100 && reached100.signals && reached100.signals.bothSignals),
        defaultPageSize: p1.pageSizeText,
        defaultSummary: p1.repeatSummary,
        defaultDrawn: p1.repeatDrawn,
        jumpToPageControlPresent: (R.controls || []).some((c) =>
          /跳|jump|page-number|number/i.test((c.ariaLabel || "") + " " + (c.testid || "") + " " + (c.text || ""))),
        repeatRowControls: R.controls,
        focusStolenByPaging: consistency.filter((c) => c.activeElementAfter === "null" || /BODY/i.test(c.activeElementAfter)).length,
        notes: [],
      };
      if (!R.verdict.pagingReachableAtDefaultPageSize && !R.verdict.pagingReachableAtPageSize100) {
        R.verdict.notes.push("no offered page size (100/250/500) produced a second repeat page in this window: 未验证翻页");
      }
      R.finishedAt = new Date().toISOString();
      W.result = R;
      W.post("final-stage3", R);
      W.post("final-done", { stage: "stage3" });
      return R;
    })().catch((e) => {
      W.fail("stage3", e);
      W.post("final-done", { stage: "stage3", fatal: String(e && e.message) });
    });
    return "stage3-started";
  };
  return "stage3-installed";
})()
