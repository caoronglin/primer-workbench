(async () => {
  const out = { stage: 'stage2-setup', t0: Math.round(performance.now()) };
  const mounted = await window.__wf(() => document.querySelector('[aria-label="参考模板"]'), 180000);
  out.appMounted = !!mounted;
  if (!mounted) return out;

  // --- reference template -> the B73 entry of the template catalog
  const trig = document.querySelector('[aria-label="参考模板"]');
  trig.click();
  const opts = await window.__wf(() => {
    const o = [...document.querySelectorAll('[role="option"]')];
    return o.length ? o : null;
  }, 30000);
  out.templateOptionCount = (opts || []).length;
  const labels = (opts || []).map((o) => (o.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 80));
  let hit = null;
  (opts || []).forEach((o, i) => { if (!hit && /b73/i.test(labels[i])) { o.click(); hit = labels[i]; } });
  out.templateMatched = hit;
  out.templateOptions = labels.slice(0, 24);
  await window.__wf(() => {
    const b = [...document.querySelectorAll('button')].map((x) => (x.innerText || '').trim());
    return b.some((x) => /b73/i.test(x)) ? b.filter(Boolean).slice(0, 8) : null;
  }, 240000, 400);
  document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  document.body.click();

  // --- 按染色体坐标设计 -> ON
  const sw = document.querySelector('[role="switch"][aria-label="按染色体坐标设计"]');
  out.switchFound = !!sw;
  if (sw && sw.getAttribute('aria-checked') !== 'true') sw.click();
  out.coordinateControls = await window.__wf(() => {
    const s = document.querySelector('#coordinate-seqid');
    const p = document.querySelector('#coordinate-position');
    return (s && p) ? { seqidTag: s.tagName, posTag: p.tagName } : null;
  }, 90000);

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
    (so || []).forEach((o) => { const t = (o.innerText || '').trim(); if (!picked && /^chr1$/i.test(t)) { o.click(); picked = t; } });
  }
  out.chr1Selected = picked;

  // --- #coordinate-position = 1000000 through the native setter + input/change
  const pos = document.querySelector('#coordinate-position');
  if (pos) {
    const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
    set.call(pos, '137250000');
    pos.dispatchEvent(new Event('input', { bubbles: true }));
    pos.dispatchEvent(new Event('change', { bubbles: true }));
  }
  await new Promise((r) => setTimeout(r, 800));
  out.position = pos ? pos.value : null;

  // --- 提取区域: SYNTHETIC click ON PURPOSE.  A trusted click on this button
  // crashes the renderer under host thread pressure, and synthetic input
  // never reaches Event Timing, so this step can contribute a long task but
  // can never be mistaken for an interaction.
  const btn = await window.__wf(() =>
    [...document.querySelectorAll('button')].find((x) => (x.innerText || '').trim() === '提取区域') || null, 90000);
  out.extractFound = !!btn;
  out.extractDisabled = btn ? btn.disabled : null;
  if (btn && !btn.disabled) btn.click();

  // --- wait for the extraction to land
  const t0 = performance.now();
  const ready = await window.__wf(() => {
    const s = document.querySelector('#design-sequence');
    const f = document.querySelectorAll('[data-feature-id]').length;
    const len = s ? (s.value || '').length : 0;
    return (len > 500 && f > 0) ? { seqLen: len, features: f } : null;
  }, 600000, 500);
  const s = document.querySelector('#design-sequence');
  const trig2 = document.querySelector('[role="combobox"][aria-label="注释类型"]');
  out.ok = !!ready;
  out.extractWaitMs = Math.round(performance.now() - t0);
  out.seqLen = s ? (s.value || '').length : 0;
  out.features = document.querySelectorAll('[data-feature-id]').length;
  out.typeComboboxPresent = !!trig2;
  out.typeComboboxValue = trig2 ? trig2.getAttribute('data-select-value') : null;
  out.nativeSelectPresent = !!document.querySelector('select[aria-label="注释类型"]');
  out.featurePageSummary = (document.querySelector('[data-testid="feature-page-summary"]') || {}).textContent || null;
  out.repeatSummary = (document.querySelector('[data-testid="repeat-page-summary"]') || {}).textContent || null;
  out.t1 = Math.round(performance.now());
  return out;
})()