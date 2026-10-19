// setup-page.js — installs W.setup(opts), the shared page bootstrap every stage
// needs before a combobox / the genome context panel exists.
//
// It performs the same read-only navigation the 2026-10-18 dense-annotation run
// used: pick reference template mazie_b73_v5_gnome -> switch 坐标设计 on ->
// chr1 -> position -> 提取区域 -> wait for the annotation tracks to render.
//
// TRUSTED vs SYNTHETIC (labelled everywhere it matters):
//   * every trigger that sits inside a <label> (参考模板, 坐标 seqid, 图谱窗口)
//     gets a TRUSTED click through the marker relay — a synthetic .click()
//     bubbles to the label and the popover opens and immediately closes;
//   * option rows are plain buttons outside a label: synthetic is enough and is
//     marked as setup-only, not part of any measurement;
//   * 提取区域 is synthetic ON PURPOSE: a trusted CDP click on that button was
//     observed on 2026-08 to kill the Chrome renderer on this host, which would
//     destroy the rest of a run. Every artefact is POSTed to the collector
//     first, so a renderer death later cannot lose earlier evidence.
(() => {
  const W = (window.__D = window.__D || null);
  if (!W) return "no-bootstrap";
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const TPL_SEL = '[aria-label="参考模板"]';
  const SEQID_SEL = "#coordinate-seqid";
  const WINDOW_SEL = '[role="combobox"][aria-label="图谱窗口"]';
  const POS_SEL = "#coordinate-position";

  const listboxOptions = () => {
    const lb = document.querySelector('[role="listbox"]');
    if (!lb) return [];
    return Array.from(lb.querySelectorAll('[role="option"]'));
  };
  const clickMarked = (sel, effectFn, labelTxt, timeoutMs) =>
    W.trustedClick(sel, effectFn, labelTxt, { attempts: 3, timeoutMs: timeoutMs || 20000 });

  W.setup = (opts) => {
    const options = Object.assign({ position: "1000000", windowSize: null, template: /mazie_b73/ }, opts || {});
    (async () => {
      const R = { startedAt: new Date().toISOString(), options: options, phases: {} };
      // ---------- reference template -------------------------------------
      await W.waitFor(() => document.querySelector(TPL_SEL), 120000, TPL_SEL);
      const tpl = await clickMarked(
        TPL_SEL,
        () => listboxOptions().length > 0,
        "setup:template listbox opens",
        60000
      );
      R.phases.templateClick = tpl;
      const items = listboxOptions().map((o) => (o.textContent || "").trim());
      R.phases.templateOptions = items.slice(0, 12);
      R.phases.templateHasSearchField = !!document.querySelector('input[type="search"]');
      const target = listboxOptions().find((o) => options.template.test(o.textContent || ""));
      if (!target) throw new Error("template not in list: " + JSON.stringify(R.phases.templateOptions));
      R.phases.templateChosen = (target.textContent || "").trim();
      target.click(); // setup-only synthetic option click
      await sleep(3000);
      R.phases.templateTriggerAfter = ((document.querySelector(TPL_SEL) || {}).textContent || "").trim();
      W.step("setup.template", R.phases.templateChosen);

      // ---------- coordinate mode switch ---------------------------------
      const sw = await W.waitFor(
        () => document.querySelector('[role="switch"][aria-label="坐标设计"]') || document.querySelector('[role="switch"]'),
        60000,
        "[role=switch]"
      );
      R.phases.switchBefore = sw.getAttribute("aria-checked");
      if (sw.getAttribute("aria-checked") !== "true") sw.click();
      await sleep(2000);
      const swAfter = document.querySelector('[role="switch"][aria-label="坐标设计"]') || sw;
      R.phases.switchAfter = swAfter.getAttribute("aria-checked");
      if (R.phases.switchAfter !== "true") throw new Error("coordinate switch did not turn on");
      W.step("setup.coordinateSwitch", R.phases.switchAfter);

      // ---------- seqid ---------------------------------------------------
      await W.waitFor(() => { const e = document.querySelector(SEQID_SEL); return e && !e.disabled ? e : null; }, 60000, SEQID_SEL);
      const seqidClick = await clickMarked(SEQID_SEL, () => listboxOptions().length > 0, "setup:seqid listbox opens", 60000);
      R.phases.seqidClick = seqidClick;
      const seqItems = listboxOptions().map((o) => (o.textContent || "").trim());
      R.phases.seqidOptionCount = seqItems.length;
      const chr1 = listboxOptions().find((o) => (o.textContent || "").trim() === "chr1");
      if (!chr1) throw new Error("chr1 missing; first=" + JSON.stringify(seqItems.slice(0, 8)));
      chr1.click();
      await sleep(2000);
      R.phases.seqid = ((document.querySelector(SEQID_SEL) || {}).textContent || "").trim();
      W.step("setup.seqid", R.phases.seqid);

      // ---------- position -----------------------------------------------
      const pos = await W.waitFor(() => document.querySelector(POS_SEL), 30000, POS_SEL);
      W.setNative(pos, String(options.position));
      await sleep(800);
      R.phases.position = pos.value;
      R.phases.upstream = (document.querySelector("#design-coordinate-upstream") || {}).value || null;
      R.phases.downstream = (document.querySelector("#design-coordinate-downstream") || {}).value || null;
      W.step("setup.position", R.phases.position);

      // ---------- optional context window size ---------------------------
      if (options.windowSize) {
        const wclick = await clickMarked(WINDOW_SEL, () => listboxOptions().length > 0, "setup:window listbox opens", 30000);
        R.phases.windowClick = wclick;
        const winItems = listboxOptions().map((o) => (o.textContent || "").trim());
        R.phases.windowOptions = winItems;
        const want = listboxOptions().find((o) => (o.textContent || "").trim() === options.windowSize);
        if (!want) throw new Error("window size " + options.windowSize + " missing; options=" + JSON.stringify(winItems));
        want.click();
        await sleep(1500);
        R.phases.windowAfter = ((document.querySelector(WINDOW_SEL) || {}).textContent || "").trim();
        W.step("setup.windowSize", R.phases.windowAfter);
      }

      // ---------- 提取区域 (SYNTHETIC on purpose) -------------------------
      const btn = await W.waitFor(
        () => Array.from(document.querySelectorAll("button, [role='button']")).find((n) => (n.textContent || "").indexOf("提取区域") >= 0 && !n.disabled) || null,
        60000,
        "提取区域 button"
      );
      R.phases.extract = { trusted: false, why: "a trusted click on this button killed the renderer in the 2026-10-18 B73 run" };
      btn.click();
      await W.waitFor(() => {
        const s = document.querySelector("#design-sequence");
        const len = s ? ((s.value !== undefined ? s.value : s.textContent) || "") : "";
        return len.length > 500 ? s : null;
      }, 240000, "#design-sequence length > 500");
      R.phases.extract.sequenceLength = (document.querySelector("#design-sequence").value || "").length;
      await W.waitFor(() => document.querySelectorAll("[data-feature-id]").length > 0, 180000, "features rendered");
      await sleep(3000);
      R.phases.featuresRendered = document.querySelectorAll("[data-feature-id]").length;
      R.phases.typeComboboxPresent = !!document.querySelector('[role="combobox"][aria-label="注释类型"]');
      W.step("setup.extract", R.phases.extract.sequenceLength);

      R.finishedAt = new Date().toISOString();
      W.post("final-setup", R);
      W.post("final-done", { stage: "setup" });
      return R;
    })().catch((e) => {
      W.fail("setup", e);
      W.post("final-setup", { error: String(e && e.message), phases: {} });
      W.post("final-done", { stage: "setup", fatal: String(e && e.message) });
    });
    return "setup-started";
  };
  return "setup-installed";
})()
