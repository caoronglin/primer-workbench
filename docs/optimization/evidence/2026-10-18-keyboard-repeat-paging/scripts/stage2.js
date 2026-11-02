// stage2.js — Home/End/PageUp/PageDown, Shift+Tab reverse reachability, and the
// searchable-vs-non-searchable contrast on the shared SearchableSelect.
//
// Every key here is TRUSTED and issued by the shell through the marker relay.
// bootstrap.js records a before/after sample for every trusted keydown, so the
// "what did the key do" answer comes from the DOM, not from the source code.
//
// PHASES
//   1  forward Tab walk from the first tabbable element -> is 注释类型 in the
//      FORWARD tab order, and how many stops away is it?
//   2  CLOSED state: Home / End / PageUp / PageDown on the 注释类型 trigger
//   3  OPEN state: Home / End / ArrowDown with the searchable menu open — where
//      does focus live, and does the virtual active option move?
//   4  Shift+Tab reverse walk from the last tabbable element — is 注释类型
//      reachable backwards?
//   5  NON-SEARCHABLE contrast on 图谱窗口 (3 options -> searchable=false):
//      the same keys, closed and open.
//   6  参考模板: how many options, i.e. searchable or not (context only).
(() => {
  const W = window.__D;
  if (!W) return "no-bootstrap";
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const TYPE_SEL = '[role="combobox"][aria-label="注释类型"]';
  const WINDOW_SEL = '[role="combobox"][aria-label="图谱窗口"]';
  const TPL_SEL = '[aria-label="参考模板"]';

  const trig = (sel) => document.querySelector(sel);
  const desc = (el) => (el ? W.describe(el) : null);
  const isTypeTrigger = (el) => !!(el && el.matches && el.matches(TYPE_SEL));
  const isWindowTrigger = (el) => !!(el && el.matches && el.matches(WINDOW_SEL));
  const label = (el) => {
    if (!el) return "null";
    return [
      el.tagName,
      el.id ? "#" + el.id : "",
      el.getAttribute("role") ? "role=" + el.getAttribute("role") : "",
      el.getAttribute("aria-label") ? "aria-label=" + el.getAttribute("aria-label") : "",
      el.getAttribute("data-testid") ? "testid=" + el.getAttribute("data-testid") : "",
      (el.textContent || "").trim().slice(0, 18),
    ].filter(Boolean).join(" ");
  };
  // Same shape, but for a describe() RESULT (a plain object), not an element.
  const labelObj = (o) => {
    if (!o || !o.tag) return String(o === null || o === undefined ? "null" : JSON.stringify(o).slice(0, 60));
    return [
      o.tag,
      o.id ? "#" + o.id : "",
      o.role ? "role=" + o.role : "",
      o.ariaLabel ? "aria-label=" + o.ariaLabel : "",
      o.testid ? "testid=" + o.testid : "",
      (o.text || "").slice(0, 18),
    ].filter(Boolean).join(" ");
  };
  const triggerAttr = (sel, name) => {
    const n = trig(sel);
    return n ? n.getAttribute(name) : null;
  };

  // --- marker helpers -------------------------------------------------------
  const clickMarked = (sel, effectFn, labelTxt, timeoutMs) =>
    W.trustedClick(sel, effectFn, labelTxt, { attempts: 3, timeoutMs: timeoutMs || 20000 });
  const pressAndWait = async (keys, tag, timeoutMs) => {
    const n = W.keyProbes.length;
    const id = W.need("keys", { keys: keys, effect: (tag || "") + " " + keys.join("+") });
    try {
      await W.waitFor(() => W.keyProbes.length > n, timeoutMs || 20000, "probe for " + keys.join("+"));
      W.clearNeed(id, "observed");
      return W.keyProbes[W.keyProbes.length - 1];
    } catch (e) {
      W.clearNeed(id, "timeout: " + e.message);
      return null;
    }
  };
  const summariseProbe = (p) => (p ? {
    key: p.key, shiftKey: p.shiftKey, probeId: p.probeId,
    defaultPreventedAtCapture: p.defaultPreventedAtCapture,
    targetBefore: labelObj(p.target),
    activeBefore: labelObj(p.before && p.before.active),
    activeAfter: labelObj(p.after && p.after.settle2 && p.after.settle2.active),
    selectionBefore: p.before && p.before.active ? p.before.active.selectionStart : null,
    selectionAfter: p.after && p.after.settle2 && p.after.settle2.active ? p.after.settle2.active.selectionStart : null,
    listboxBefore: !!(p.before && p.before.listboxPresent),
    listboxAfter: !!(p.after && p.after.settle2 && p.after.settle2.listboxPresent),
    comboboxesBefore: (p.before && p.before.comboboxes) || null,
    comboboxesAfter: (p.after && p.after.settle2 && p.after.settle2.comboboxes) || null,
    scrollBefore: p.before ? p.before.scrollY : null,
    scrollAfter: p.after && p.after.settle2 ? p.after.settle2.scrollY : null,
  } : null);

  // --- tabbable list -------------------------------------------------------
  const tabbables = () => Array.from(document.querySelectorAll(
    'a[href], button, input, select, textarea, [tabindex]'
  )).filter((el) => {
    if (el.disabled === true) return false;
    const ti = el.getAttribute("tabindex");
    if (ti !== null && Number(ti) < 0) return false;
    const r = el.getBoundingClientRect();
    return (r.width > 0 || r.height > 0) && el.offsetParent !== null;
  });

  (async () => {
    const out = {
      stage: "stage2",
      title: "Home/End/PageUp/PageDown + Shift+Tab reverse reachability, searchable vs non-searchable",
      startedAt: new Date().toISOString(),
      pageUrl: location.href,
      phases: {},
      finishedAt: null,
    };
    const post = (k, v) => W.post("stage2-phase", Object.assign({ phase: k }, v));

    const typeTrigger = await W.waitFor(() => trig(TYPE_SEL), 90000, TYPE_SEL);
    out.phases.targets = {
      typeTrigger: { present: true, options: null, searchable: null, text: (typeTrigger.textContent || "").trim() },
      windowTrigger: { present: !!trig(WINDOW_SEL), text: trig(WINDOW_SEL) ? (trig(WINDOW_SEL).textContent || "").trim() : null },
      templateTrigger: { present: !!trig(TPL_SEL), text: trig(TPL_SEL) ? (trig(TPL_SEL).textContent || "").trim() : null },
    };
    post("targets", out.phases.targets);

    // ---- phase 1: forward Tab walk to the 注释类型 trigger ------------------
    if (W.skipWalks) {
      out.phases.forwardTabWalk = { skipped: "window.__D.skipWalks was set; proven in stage2-run2 (raw/stage2-run2-final-stage2.json)" };
    }
    try {
      if (W.skipWalks) throw new Error("skipWalks");
      const list = tabbables();
      out.phases.tabbableCount = list.length;
      const first = list[0];
      first.focus();
      await sleep(200);
      const path = [{ step: 0, via: "synthetic focus on first tabbable", active: label(document.activeElement) }];
      let presses = 0, reached = false;
      const max = Math.min(list.length + 5, 140);
      while (presses < max) {
        const p = await pressAndWait(["Tab"], "phase1-tab-" + presses);
        presses += 1;
        const a = document.activeElement;
        path.push({ step: presses, via: "trusted Tab", active: label(a) });
        if (isTypeTrigger(a)) { reached = true; break; }
        if (a === list[list.length - 1]) break;
      }
      out.phases.forwardTabWalk = {
        tabbableCount: list.length,
        firstTabbable: label(first),
        presses: presses,
        reachedTypeTrigger: reached,
        reachedAtPress: reached ? presses : null,
        path: path,
        note: "the first element is focused synthetically only to enter the tab ring; every Tab after that is trusted",
      };
      post("forwardTabWalk", { presses: presses, reached: reached });
    } catch (e) {
      W.fail("phase1-forwardTabWalk", e);
      out.phases.forwardTabWalk = { error: String(e && e.message), stack: String(e && e.stack).split("\n").slice(0, 4).join(" | ") };
    }

    // ---- phase 2: CLOSED-state keys on the 注释类型 trigger ----------------
    try {
      // make sure the menu is closed and the trigger itself holds focus
      const esc0 = await pressAndWait(["Escape"], "phase2-ensure-closed");
      await sleep(300);
      typeTrigger.focus();
      await sleep(300);
      const rows = [];
      for (const key of ["Home", "End", "PageUp", "PageDown"]) {
        for (let rep = 0; rep < 3; rep++) {
          W.trial = { seq: "S2-closed-type", key: key, rep: rep + 1 };
          const before = {
            active: label(document.activeElement),
            expanded: triggerAttr(TYPE_SEL, "aria-expanded"),
            value: triggerAttr(TYPE_SEL, "data-select-value"),
            scrollY: window.scrollY,
          };
          const p = await pressAndWait([key], "phase2-" + key + "-" + rep);
          await sleep(500);
          rows.push({
            key: key, rep: rep + 1,
            before: before,
            after: {
              active: label(document.activeElement),
              expanded: triggerAttr(TYPE_SEL, "aria-expanded"),
              value: triggerAttr(TYPE_SEL, "data-select-value"),
              scrollY: window.scrollY,
              listboxOpen: !!document.querySelector('[role="listbox"]'),
            },
            probe: summariseProbe(p),
          });
        }
      }
      out.phases.closedTypeTrigger = rows;
      W.trial = null;
      post("closedTypeTrigger", { rows: rows.length });
    } catch (e) {
      W.fail("phase2-closed", e);
      out.phases.closedTypeTrigger = { error: String(e && e.message), stack: String(e && e.stack).split("\n").slice(0, 4).join(" | ") };
    }

    // ---- phase 3: OPEN-state keys on the searchable 注释类型 ---------------
    try {
      const opened = await clickMarked(TYPE_SEL, () => triggerAttr(TYPE_SEL, "aria-expanded") === "true", "phase3-open");
      await sleep(600);
      const openState = {
        opened: opened.ok,
        active: label(document.activeElement),
        activeIsSearchInput: document.activeElement && document.activeElement.type === "search",
        searchInputPresent: !!document.querySelector('input[type="search"]'),
        optionCount: document.querySelectorAll('[role="option"]').length,
        triggerActiveDescendant: triggerAttr(TYPE_SEL, "aria-activedescendant"),
        searchActiveDescendant: (document.querySelector('input[type="search"]') || {}).getAttribute
          ? document.querySelector('input[type="search"]').getAttribute("aria-activedescendant")
          : null,
      };
      const rows = [];
      for (const key of ["Home", "End", "ArrowDown", "ArrowDown", "Home", "End"]) {
        W.trial = { seq: "S2-open-type", key: key, rep: rows.length + 1 };
        const before = {
          active: label(document.activeElement),
          isSearchInput: !!(document.activeElement && document.activeElement.type === "search"),
          selectionStart: document.activeElement && document.activeElement.selectionStart !== undefined ? document.activeElement.selectionStart : null,
          searchActiveDescendant: (document.querySelector('input[type="search"]') || { getAttribute: () => null }).getAttribute("aria-activedescendant"),
          triggerActiveDescendant: triggerAttr(TYPE_SEL, "aria-activedescendant"),
          expanded: triggerAttr(TYPE_SEL, "aria-expanded"),
        };
        const p = await pressAndWait([key], "phase3-" + key + "-" + rows.length);
        await sleep(500);
        const si = document.querySelector('input[type="search"]');
        rows.push({
          key: key, rep: rows.length + 1,
          before: before,
          after: {
            active: label(document.activeElement),
            isSearchInput: !!(document.activeElement && document.activeElement.type === "search"),
            selectionStart: document.activeElement && document.activeElement.selectionStart !== undefined ? document.activeElement.selectionStart : null,
            searchActiveDescendant: si ? si.getAttribute("aria-activedescendant") : null,
            triggerActiveDescendant: triggerAttr(TYPE_SEL, "aria-activedescendant"),
            expanded: triggerAttr(TYPE_SEL, "aria-expanded"),
            listboxOpen: !!document.querySelector('[role="listbox"]'),
            optionCount: document.querySelectorAll('[role="option"]').length,
          },
          probe: summariseProbe(p),
        });
      }
      // close again so later phases start from a clean state
      const escOpen = await pressAndWait(["Escape"], "phase3-close");
      await sleep(400);
      out.phases.openTypeTrigger = {
        openState: openState,
        rows: rows,
        escapeWhileOpen: summariseProbe(escOpen),
        afterEscape: {
          active: label(document.activeElement),
          expanded: triggerAttr(TYPE_SEL, "aria-expanded"),
        },
      };
      W.trial = null;
      post("openTypeTrigger", { rows: rows.length });
    } catch (e) {
      W.fail("phase3-open", e);
      out.phases.openTypeTrigger = { error: String(e && e.message), stack: String(e && e.stack).split("\n").slice(0, 4).join(" | ") };
    }

    // ---- phase 4: Shift+Tab reverse walk -----------------------------------
    if (W.skipWalks) {
      out.phases.reverseTabWalk = { skipped: "window.__D.skipWalks was set; proven in stage2-run2 (raw/stage2-run2-final-stage2.json)" };
    }
    try {
      if (W.skipWalks) throw new Error("skipWalks");
      const list = tabbables();
      const last = list[list.length - 1];
      last.focus();
      await sleep(300);
      const path = [{ step: 0, via: "synthetic focus on last tabbable", active: label(document.activeElement) }];
      let presses = 0, reached = false, atPress = null;
      const max = Math.min(list.length + 5, 160);
      while (presses < max) {
        W.trial = { seq: "S2-shift-tab", step: presses + 1 };
        const p = await pressAndWait(["Shift+Tab"], "phase4-shifttab-" + presses);
        presses += 1;
        const a = document.activeElement;
        path.push({
          step: presses,
          via: "trusted Shift+Tab",
          shiftKeySeen: p ? p.shiftKey === true : null,
          active: label(a),
        });
        // if the CLI could not deliver a modifier+key chord, stop and say so
        if (!p || p.key !== "Tab") {
          W.trial = null;
          out.phases.reverseTabWalk = {
            tabbableCount: list.length,
            lastTabbable: label(last),
            presses: presses,
            pressSyntaxFailedAt: presses,
            probeKeySeen: p ? p.key : "no probe",
            path: path,
          };
          post("reverseTabWalk", { presses: presses, failed: true });
          throw new Error("Shift+Tab not delivered as a Tab keydown (probe key=" + (p ? p.key : "none") + ")");
        }
        if (isTypeTrigger(a)) { reached = true; atPress = presses; break; }
        if (a === first0(list)) break;
        if (!a || a === document.body) break;
      }
      W.trial = null;
      out.phases.reverseTabWalk = {
        tabbableCount: list.length,
        lastTabbable: label(last),
        presses: presses,
        reachedTypeTrigger: reached,
        reachedAtPress: atPress,
        shiftKeyActuallySeen: path.slice(1).every((s) => s.shiftKeySeen === true),
        path: path,
        note: "the LAST element is focused synthetically only to enter the tab ring; every Shift+Tab after that is trusted. The walk stops at the first tabbable element because one more Shift+Tab would leave the page for browser chrome.",
      };
      post("reverseTabWalk", { presses: presses, reached: reached });
    } catch (e) {
      W.fail("phase4-reverseTab", e);
      out.phases.reverseTabWalk = { error: String(e && e.message), stack: String(e && e.stack).split("\n").slice(0, 4).join(" | ") };
    }

    // ---- phase 5: NON-SEARCHABLE contrast (图谱窗口, 3 options) -------------
    try {
      const w = trig(WINDOW_SEL);
      const wOpened = await clickMarked(WINDOW_SEL, () => triggerAttr(WINDOW_SEL, "aria-expanded") === "true", "phase5-window-open");
      await sleep(500);
      const optionCount = document.querySelectorAll('[role="option"]').length;
      const openInfo = {
        opened: wOpened.ok,
        optionCount: optionCount,
        searchableByRule: optionCount > 5,
        searchInputPresent: !!document.querySelector('input[type="search"]'),
        activeAfterOpen: label(document.activeElement),
        activeIsTrigger: isWindowTrigger(document.activeElement),
      };
      const escW = await pressAndWait(["Escape"], "phase5-window-escape");
      await sleep(400);
      const closedFocus = label(document.activeElement);

      const closedRows = [];
      for (const key of ["Home", "End", "PageUp", "PageDown"]) {
        W.trial = { seq: "S2-closed-window", key: key, rep: 1 };
        const before = {
          active: label(document.activeElement),
          expanded: triggerAttr(WINDOW_SEL, "aria-expanded"),
          activeDescendant: triggerAttr(WINDOW_SEL, "aria-activedescendant"),
          scrollY: window.scrollY,
        };
        const p = await pressAndWait([key], "phase5-closed-" + key);
        await sleep(400);
        closedRows.push({
          key: key,
          before: before,
          after: {
            active: label(document.activeElement),
            expanded: triggerAttr(WINDOW_SEL, "aria-expanded"),
            activeDescendant: triggerAttr(WINDOW_SEL, "aria-activedescendant"),
            scrollY: window.scrollY,
            listboxOpen: !!document.querySelector('[role="listbox"]'),
          },
          probe: summariseProbe(p),
        });
      }
      // reopen for the open-state rows
      await clickMarked(WINDOW_SEL, () => triggerAttr(WINDOW_SEL, "aria-expanded") === "true", "phase5-window-reopen");
      await sleep(400);
      const openRows = [];
      for (const key of ["ArrowDown", "Home", "End", "ArrowDown", "Home"]) {
        W.trial = { seq: "S2-open-window", key: key, rep: openRows.length + 1 };
        const before = {
          active: label(document.activeElement),
          activeIsTrigger: isWindowTrigger(document.activeElement),
          activeDescendant: triggerAttr(WINDOW_SEL, "aria-activedescendant"),
          expanded: triggerAttr(WINDOW_SEL, "aria-expanded"),
        };
        const p = await pressAndWait([key], "phase5-open-" + key + "-" + openRows.length);
        await sleep(400);
        openRows.push({
          key: key,
          before: before,
          after: {
            active: label(document.activeElement),
            activeIsTrigger: isWindowTrigger(document.activeElement),
            activeDescendant: triggerAttr(WINDOW_SEL, "aria-activedescendant"),
            expanded: triggerAttr(WINDOW_SEL, "aria-expanded"),
            listboxOpen: !!document.querySelector('[role="listbox"]'),
            optionCount: document.querySelectorAll('[role="option"]').length,
            activeOptionLabel: (() => {
              const ad = triggerAttr(WINDOW_SEL, "aria-activedescendant");
              const n = ad ? document.getElementById(ad) : null;
              return n ? (n.textContent || "").trim() : null;
            })(),
          },
          probe: summariseProbe(p),
        });
      }
      const escW2 = await pressAndWait(["Escape"], "phase5-window-escape-2");
      W.trial = null;
      out.phases.nonSearchableWindow = {
        selector: WINDOW_SEL,
        openInfo: openInfo,
        escapeWhileOpen: summariseProbe(escW),
        focusAfterEscape: closedFocus,
        closedRows: closedRows,
        openRows: openRows,
        escapeAfterOpenRows: summariseProbe(escW2),
      };
      post("nonSearchableWindow", { openRows: openRows.length, closedRows: closedRows.length });
    } catch (e) {
      W.fail("phase5-nonSearchable", e);
      out.phases.nonSearchableWindow = { error: String(e && e.message), stack: String(e && e.stack).split("\n").slice(0, 4).join(" | ") };
    }

    // ---- phase 6: 参考模板 option count (context only) ----------------------
    try {
      const t = await clickMarked(TPL_SEL, () => document.querySelectorAll('[role="option"]').length > 0, "phase6-template-open");
      await sleep(500);
      out.phases.templateCombobox = {
        opened: t.ok,
        optionCount: document.querySelectorAll('[role="option"]').length,
        searchableByRule: document.querySelectorAll('[role="option"]').length > 5,
        searchInputPresent: !!document.querySelector('input[type="search"]'),
        options: Array.from(document.querySelectorAll('[role="option"]')).map((o) => (o.textContent || "").trim()).slice(0, 10),
      };
      await pressAndWait(["Escape"], "phase6-template-escape");
      await sleep(400);
      out.phases.templateCombobox.afterEscapeActive = label(document.activeElement);
      post("templateCombobox", out.phases.templateCombobox);
    } catch (e) {
      W.fail("phase6-template", e);
      out.phases.templateCombobox = { error: String(e && e.message), stack: String(e && e.stack).split("\n").slice(0, 4).join(" | ") };
    }

    out.finishedAt = new Date().toISOString();
    W.post("final-stage2", out);
    W.post("final-done", { stage: "stage2" });
    return out;
  })().catch((e) => {
    W.fail("fatal", e);
    W.post("final-done", { stage: "stage2", fatal: String(e && e.message) });
  });

  function first0(list) { return list && list.length ? list[0] : null; }
  return "stage2-started";
})()
