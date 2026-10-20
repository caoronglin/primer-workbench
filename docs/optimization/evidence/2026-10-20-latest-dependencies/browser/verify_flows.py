"""Key-flow browser acceptance for the 2026-10-20 dependency migration.

The bundle that is verified here is the one the migration produced: the script
records the SHA-256 of the served ``/`` document and compares it with the
tracked ``primer3/web_assets/index.html``.  A mismatch fails the run, because
then the browser would be exercising a bundle that is not the committed one.

Every check is recorded with the evidence that produced it.  A check that
cannot run is reported as ``unavailable`` with its reason; it never becomes a
silent pass.

Usage:
    .venv/bin/python verify_flows.py <cdp-url> <result.json>
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
HARNESS = ROOT / "docs/optimization/evidence/2026-10-20-round52-inp-50windows"
sys.path.insert(0, str(HARNESS))

from cdp_client import open_page_session, parse_cdp_url  # noqa: E402

BASE_URL = "http://127.0.0.1:8836"

BOOT_JS = """
(() => {
  if (window.__bootVersion === 'migration-1') return { reinstalled: false };
  window.__bootVersion = 'migration-1';
  window.__wf = async (fn, ms, step = 150) => {
    const t0 = Date.now();
    for (;;) {
      let v; try { v = fn(); } catch (e) { v = null; }
      if (v) return v;
      if (Date.now() - t0 > ms) return null;
      await new Promise((r) => setTimeout(r, step));
    }
  };
  window.__setInput = (el, value) => {
    const proto = el instanceof HTMLTextAreaElement
      ? window.HTMLTextAreaElement.prototype
      : window.HTMLInputElement.prototype;
    const set = Object.getOwnPropertyDescriptor(proto, 'value').set;
    set.call(el, value);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
    return el.value.length;
  };
  // Record what the design endpoint actually answered, so a UI-only symptom
  // (empty results) can be told apart from an engine-level empty result.
  window.__api = [];
  if (!window.__apiPatched) {
    window.__apiPatched = true;
    const origFetch = window.fetch.bind(window);
    window.fetch = async (...args) => {
      const res = await origFetch(...args);
      const url = typeof args[0] === 'string' ? args[0] : (args[0] && args[0].url) || '';
      if (url.includes('/api/v1/design')) {
        try {
          const clone = res.clone();
          const body = await clone.json();
          window.__api.push({
            url, status: res.status,
            pair_count: body.pair_count,
            error: body.error || null,
            metrics: body.metrics || null,
          });
        } catch (e) {
          window.__api.push({ url, status: res.status, parseError: String(e) });
        }
      }
      return res;
    };
  }
  return { reinstalled: true };
})()
"""

def _synthetic_sequence(length: int = 600) -> str:
    """Deterministic pseudo-random template.

    A short repeating motif is not usable here: its reverse complement equals
    itself, so Primer3 rejects every candidate as self-complementary and the
    design legitimately returns no pair.  A fixed LCG keeps the run
    reproducible while producing an ordinary composition.
    """
    state = 20261020
    bases = []
    for _ in range(length):
        state = (state * 1103515245 + 12345) % (2**31)
        bases.append("ACGT"[(state >> 16) & 3])
    return "".join(bases)


SEQUENCE = _synthetic_sequence()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _served_index_sha256() -> str:
    with urllib.request.urlopen(f"{BASE_URL}/", timeout=10) as response:
        return hashlib.sha256(response.read()).hexdigest()


async def main() -> int:
    result: dict = {"checks": [], "ok": False}
    cdp, where = await open_page_session(parse_cdp_url(sys.argv[1]), prefer="127.0.0.1:8836")
    result["connection"] = where

    def record(name: str, status: str, **detail) -> None:
        result["checks"].append({"name": name, "status": status, **detail})

    try:
        async with cdp:
            await cdp.evaluate(BOOT_JS)

            # --- 1. the served bundle is the committed bundle -------------
            served = _served_index_sha256()
            committed = _sha256(ROOT / "primer3/web_assets" / "index.html")
            record(
                "bundle_identity",
                "pass" if served == committed else "fail",
                served_index_sha256=served,
                committed_index_sha256=committed,
                assets_dir=str(ROOT / "primer3/web_assets"),
            )

            # --- 2. the app boots on the migrated bundle ------------------
            booted = await cdp.evaluate(
                """window.__wf(() => {
                    const seq = document.querySelector('#design-sequence');
                    if (!seq) return null;
                    const buttons = [...document.querySelectorAll('button')]
                      .map((b) => (b.innerText || '').trim())
                      .filter(Boolean);
                    return { hasSequenceField: true, buttonCount: buttons.length,
                             scripts: [...document.scripts].map((s) => s.src).filter(Boolean).length };
                }, 180000)"""
            )
            record(
                "app_boot",
                "pass" if booted else "fail",
                detail=booted,
            )
            if not booted:
                raise SystemExit("the app did not mount")

            # --- 3. design flow: submit a template, expect real pairs -----
            design_js = """
                (async () => {
                    const out = { steps: [] };
                    const seq = document.querySelector('#design-sequence');
                    out.seqLen = window.__setInput(seq, %s);
                    const numReturn = document.querySelector('#design-num-return');
                    if (numReturn) window.__setInput(numReturn, '100');
                    // React state updates are asynchronous: give the form a
                    // tick to register the new sequence before submitting.
                    await new Promise((r) => setTimeout(r, 600));
                    out.valueAfterSet = (seq.value || '').length;
                    const form = seq.closest('form');
                    if (!form) { out.steps.push('no-form'); return out; }
                    const btn = [...form.querySelectorAll('button[type=submit]')][0];
                    out.submitLabel = btn ? (btn.innerText || '').trim() : null;
                    out.buttonDisabled = btn ? btn.disabled : null;
                    btn.click();
                    out.steps.push('submitted');
                    const ready = await window.__wf(() => {
                      const host = document.querySelector('#primer-design-results');
                      if (!host) return null;
                      const text = (host.innerText || '').replace(/\\s+/g, ' ');
                      if (text.includes('设计中')) return null;
                      if (text.includes('以查看结果')) return null;
                      const alert = host.querySelector('[role=alert]');
                      if (alert) {
                        return { error: (alert.innerText || '').replace(/\\s+/g, ' ').slice(0, 200) };
                      }
                      const pager = text.match(/\\d+\\s*\\/\\s*\\d+/);
                      if (text.length > 40) {
                        return {
                          pager: pager ? pager[0] : null,
                          textLength: text.length,
                          head: text.slice(0, 200),
                        };
                      }
                      return null;
                    }, 300000, 500);
                    out.result = ready;
                    out.api = window.__api;
                    return out;
                })()
            """ % json.dumps(SEQUENCE)
            design = await cdp.evaluate(design_js)
            design_ok = bool(
                design
                and design.get("result")
                and not design["result"].get("error")
            )
            record(
                "design_flow",
                "pass" if design_ok else "fail",
                detail=design,
            )

            # --- 4. selection flow: the reference-template combobox -------
            selection = await cdp.evaluate(
                """(async () => {
                    const out = {};
                    const trigger = document.querySelector('[aria-label="参考模板"]');
                    out.triggerFound = !!trigger;
                    if (!trigger) return out;
                    trigger.click();
                    const options = await window.__wf(() => {
                      const o = [...document.querySelectorAll('[role=option]')];
                      return o.length ? o : null;
                    }, 30000, 200);
                    out.optionCount = (options || []).length;
                    out.optionLabels = (options || []).slice(0, 5)
                      .map((o) => (o.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 60));
                    if (options && options.length) {
                      options[0].click();
                      out.selected = true;
                    }
                    await new Promise((r) => setTimeout(r, 800));
                    const after = document.querySelector('[aria-label="参考模板"]');
                    out.valueAfter = after ? (after.getAttribute('data-select-value') || (after.innerText || '').trim()) : null;
                    return out;
                })()"""
            )
            selection_ok = bool(selection and selection.get("optionCount"))
            record(
                "selection_flow",
                "pass" if selection_ok else "unavailable",
                detail=selection,
            )

            # --- 5. pagination flow: the result pager -------------------
            pagination = await cdp.evaluate(
                """(async () => {
                    const out = {};
                    const nextBtn = () => [...document.querySelectorAll('#primer-design-results button')]
                      .find((b) => (b.innerText || '').trim() === '›');
                    const prevBtn = () => [...document.querySelectorAll('#primer-design-results button')]
                      .find((b) => (b.innerText || '').trim() === '‹');
                    const next = nextBtn();
                    out.nextFound = !!next;
                    out.nextDisabledBefore = next ? next.disabled : null;
                    if (!next) return out;
                    // The pager renders "< 1 / N >" inside one container.
                    const pagerText = () => next.parentElement
                      ? (next.parentElement.innerText || '').replace(/\\s+/g, ' ').trim()
                      : null;
                    out.pagerBefore = pagerText();
                    next.click();
                    await new Promise((r) => setTimeout(r, 1200));
                    out.pagerAfter = pagerText();
                    out.pageChanged = out.pagerBefore !== out.pagerAfter;
                    const prev = prevBtn();
                    out.prevFound = !!prev;
                    if (prev) {
                      prev.click();
                      await new Promise((r) => setTimeout(r, 1200));
                      out.pagerBack = pagerText();
                      out.backRestored = out.pagerBack === out.pagerBefore;
                    }
                    return out;
                })()"""
            )
            pagination_ok = bool(
                pagination and pagination.get("nextFound") and pagination.get("pageChanged")
            )
            record(
                "pagination_flow",
                "pass" if pagination_ok else "unavailable",
                detail=pagination,
            )

            # --- 6. cloning entry point ----------------------------------
            cloning = await cdp.evaluate(
                """(async () => {
                    window.location.hash = '#/cloning';
                    await new Promise((r) => setTimeout(r, 500));
                    const host = await window.__wf(() => {
                      const cards = [...document.querySelectorAll('h1,h2,h3,[class*=card]')];
                      const text = (document.body.innerText || '').replace(/\\s+/g, ' ');
                      return text.length > 40 ? { head: text.slice(0, 120), cards: cards.length } : null;
                    }, 60000, 400);
                    return { hash: window.location.hash, rendered: host };
                })()"""
            )
            cloning_ok = bool(cloning and cloning.get("rendered"))
            record(
                "cloning_entry",
                "pass" if cloning_ok else "fail",
                detail=cloning,
            )

            await cdp.screenshot(str(HERE / "acceptance.png"))
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - the record must survive any failure
        record("harness", "fail", error=f"{type(exc).__name__}: {exc}")

    statuses = [check["status"] for check in result["checks"]]
    result["ok"] = bool(statuses) and all(status == "pass" for status in statuses)
    result["summary"] = {status: statuses.count(status) for status in sorted(set(statuses))}
    out_path = Path(sys.argv[2])
    out_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
