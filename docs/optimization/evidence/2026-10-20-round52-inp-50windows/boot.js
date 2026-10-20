// Page-side instrumentation for the web-vitals INP evidence run.
// Injected via CDP Runtime.evaluate. Measurement-only; no product code.
(() => {
  if (window.__bootVersion === 'lab-inp-1') return { reinstalled: false };
  window.__bootVersion = 'lab-inp-1';

  window.__wf = async (fn, ms, step = 150) => {
    const t0 = Date.now();
    for (;;) {
      let v; try { v = fn(); } catch (e) { v = null; }
      if (v) return v;
      if (Date.now() - t0 > ms) return null;
      await new Promise((r) => setTimeout(r, step));
    }
  };

  window.__P = { events: [], longtasks: [], eventsSupported: null, longtaskSupported: null };
  // Event Timing. Chromium only surfaces TRUSTED input in the `event` type
  // (PerformanceObserver('event') ignores dispatchEvent()/el.click()), so every
  // entry recorded here is a real user input event by construction.
  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) {
        window.__P.events.push({
          name: e.name,
          startTime: +e.startTime.toFixed(1),
          duration: +e.duration.toFixed(1),
          processingStart: +e.processingStart.toFixed(1),
          processingEnd: +e.processingEnd.toFixed(1),
          processingDelay: +(e.processingStart - e.startTime).toFixed(1),
          interactionId: e.interactionId || 0,
          target: (e.target && (e.target.id || (e.target.getAttribute && e.target.getAttribute('aria-label')) || e.target.tagName)) || null,
        });
      }
    }).observe({ type: 'event', durationThreshold: 16, buffered: true });
    window.__P.eventsSupported = true;
  } catch (e) { window.__P.eventsSupported = 'ERR ' + e; }
  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) {
        window.__P.longtasks.push({ startTime: +e.startTime.toFixed(1),
                                    duration: +e.duration.toFixed(1), name: e.name });
      }
    }).observe({ type: 'longtask', buffered: true });
    window.__P.longtaskSupported = true;
  } catch (e) { window.__P.longtaskSupported = 'ERR ' + e; }

  // --- page state probes ---------------------------------------------------
  window.__state = () => {
    const trig = document.querySelector('[role="combobox"][aria-label="注释类型"]');
    const lb = document.querySelector('[role="listbox"]');
    const chip = document.querySelector('[data-testid="feature-type-filter-chip"]');
    const s = document.querySelector('#design-sequence');
    return {
      listboxOpen: !!lb,
      typeExpanded: trig ? trig.getAttribute('aria-expanded') : null,
      typeValue: trig ? trig.getAttribute('data-select-value') : null,
      typeText: trig ? (trig.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 40) : null,
      chip: chip ? (chip.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 40) : null,
      features: document.querySelectorAll('[data-feature-id]').length,
      seqLen: s ? (s.value || '').length : 0,
      featurePageSummary: (document.querySelector('[data-testid="feature-page-summary"]') || {}).textContent || null,
      repeatSummary: (document.querySelector('[data-testid="repeat-page-summary"]') || {}).textContent || null,
      zoom: (document.querySelector('[data-testid="genome-context-map"]') || {}).getAttribute
        ? document.querySelector('[data-testid="genome-context-map"]').getAttribute('width') : null,
      helpOpen: [...document.querySelectorAll('button[aria-label^="查看说明"]')]
        .filter((b) => b.getAttribute('aria-expanded') === 'true').length,
    };
  };

  // Tag the option row matching `key` so the driver can trusted-click it.
  // Options scrolled outside the listbox clip are not hit-testable at their
  // layout position, so the geometry proof is returned to the driver.
  window.__tagOpt = (key) => {
    const opts = [...document.querySelectorAll('[role="option"]')];
    const txt = (o) => (o.innerText || '').replace(/\s+/g, ' ').trim();
    const rules = {
      exon: /^exon\b/i, cds: /\bcds\b/i, gene: /^gene\b/i, mrna: /^m?rna\b/i,
      utr5: /five_prime_UTR/i, utr3: /three_prime_UTR/i, chrom: /^chromosome/i,
      all: /^全部|^all\b/i,
    };
    const re = rules[String(key).toLowerCase()];
    let hit = null;
    opts.forEach((o) => { const t = txt(o); if (!hit && re && re.test(t)) hit = o; });
    if (!hit && String(key).toLowerCase() === 'all' && opts.length) hit = opts[0];
    opts.forEach((o) => o.removeAttribute('data-ab-opt'));
    if (hit) hit.setAttribute('data-ab-opt', String(key));
    const lb = document.querySelector('[role="listbox"]');
    const lbR = lb ? lb.getBoundingClientRect() : null;
    const hitR = hit ? hit.getBoundingClientRect() : null;
    return {
      found: !!hit, optionCount: opts.length, ruleFound: !!re,
      label: hit ? txt(hit).slice(0, 60) : null,
      insideClip: !!(lbR && hitR) && hitR.top >= lbR.top - 1 && hitR.bottom <= lbR.bottom + 1 && hitR.height > 0,
      options: opts.map((o, i) => ({ i, text: txt(o).slice(0, 44), selected: o.getAttribute('aria-selected') })),
    };
  };

  // Scroll a selector into view and return a clickable viewport point for it,
  // proving with elementFromPoint that the point really hits the element.
  window.__point = (sel, nth) => {
    const els = [...document.querySelectorAll(sel)];
    const el = els[nth || 0];
    if (!el) return null;
    el.scrollIntoView({ block: 'center', inline: 'nearest' });
    const r = el.getBoundingClientRect();
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    const top = document.elementFromPoint(x, y);
    const hit = !!top && (top === el || el.contains(top) || top.contains(el));
    return {
      x, y, hit, rect: { top: +r.top.toFixed(1), left: +r.left.toFixed(1),
                         w: +r.width.toFixed(1), h: +r.height.toFixed(1) },
      disabled: el.disabled === true || el.getAttribute('aria-disabled') === 'true',
      topTag: top ? top.tagName + '#' + (top.id || '') + '.' + (top.className || '').toString().slice(0, 40) : null,
      text: (el.innerText || el.value || '').replace(/\s+/g, ' ').trim().slice(0, 50),
    };
  };

  return { reinstalled: true, events: window.__P.eventsSupported, longtask: window.__P.longtaskSupported,
           userAgent: navigator.userAgent };
})()
