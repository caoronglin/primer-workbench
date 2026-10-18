if (typeof window.__wf !== 'function') {
  window.__wf = async (fn, ms, step = 200) => {
    const t0 = Date.now();
    for (;;) {
      let v; try { v = fn(); } catch (e) { v = null; }
      if (v) return v;
      if (Date.now() - t0 > ms) return null;
      await new Promise(r => setTimeout(r, step));
    }
  };
}
if (!window.__R) window.__R = { steps: [], errors: [], marks: [] };
if (typeof window.__M !== 'function') {
  // Phase boundaries, stamped with page-relative performance.now() so every
  // Event Timing entry can be attributed to a phase afterwards.
  window.__M = (k) => { window.__R.marks.push({ k: k, t: +performance.now().toFixed(1) }); };
}
if (!window.__P) {
  window.__P = { events: [], longtasks: [], eventsSupported: null, longtaskSupported: null };
  // Chromium Event Timing reports TRUSTED input only: events synthesized with
  // el.click() / dispatchEvent() from JS never appear here.
  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) {
        window.__P.events.push({
          name: e.name, startTime: +e.startTime.toFixed(1), duration: +e.duration.toFixed(1),
          processingStart: +e.processingStart.toFixed(1), processingEnd: +e.processingEnd.toFixed(1),
          interactionId: e.interactionId,
          target: (e.target && (e.target.id || (e.target.getAttribute && e.target.getAttribute('aria-label')) || e.target.tagName)) || null
        });
      }
    }).observe({ type: 'event', durationThreshold: 16, buffered: true });
    window.__P.eventsSupported = true;
  } catch (e) { window.__P.eventsSupported = 'ERR ' + e; }
  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) {
        window.__P.longtasks.push({
          startTime: +e.startTime.toFixed(1), duration: +e.duration.toFixed(1), name: e.name
        });
      }
    }).observe({ type: 'longtask', buffered: true });
    window.__P.longtaskSupported = true;
  } catch (e) { window.__P.longtaskSupported = 'ERR ' + e; }
}
// Tag the option row whose label matches a round key, so the following
// `ab.sh click '[role=option][data-ab-opt=...]'` is a trusted pointer click.
window.__tagOpt = (key) => {
  const opts = [...document.querySelectorAll('[role="option"]')];
  const txt = (o) => (o.innerText || '').replace(/\s+/g, ' ').trim();
  // Keys are lower-cased here because the round driver may pass "CDS"/"mRNA";
  // a missing rule silently yields found:false and voids the round.
  const rules = {
    exon: /^exon\b/i, cds: /\bcds\b/i, gene: /^gene\b/i, mrna: /^mrna\b/i,
    all: /^全部|^all\b/i
  };
  const re = rules[String(key).toLowerCase()];
  let hit = null;
  opts.forEach((o) => { const t = txt(o); if (!hit && re && re.test(t)) hit = o; });
  if (!hit && key === 'all' && opts.length) hit = opts[0];
  opts.forEach((o) => o.removeAttribute('data-ab-opt'));
  if (hit) hit.setAttribute('data-ab-opt', String(key));
  // Geometry proof: options below the listbox's scroll clip are NOT hit-testable
  // at their layout position, so a trusted click there lands on whatever is
  // painted underneath and silently only closes the menu.
  const lb = document.querySelector('[role="listbox"]');
  const lbR = lb ? lb.getBoundingClientRect() : null;
  const hitR = hit ? hit.getBoundingClientRect() : null;
  const fullyInsideListboxClip = !!(lbR && hitR)
    && hitR.top >= lbR.top - 1 && hitR.bottom <= lbR.bottom + 1
    && hitR.height > 0;
  return {
    key: key, ruleFound: !!re, found: !!hit, optionCount: opts.length,
    label: hit ? txt(hit).slice(0, 60) : null,
    fully_inside_listbox_clip: fullyInsideListboxClip,
    listbox_rect: lbR ? { top: +lbR.top.toFixed(1), bottom: +lbR.bottom.toFixed(1), height: +lbR.height.toFixed(1) } : null,
    target_rect: hitR ? { top: +hitR.top.toFixed(1), bottom: +hitR.bottom.toFixed(1), height: +hitR.height.toFixed(1) } : null,
    options: opts.map((o, i) => ({ i: i, text: txt(o).slice(0, 44), selected: o.getAttribute('aria-selected') }))
  };
};
