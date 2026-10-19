#!/usr/bin/env python3
"""web-vitals-flavoured INP evidence run over raw CDP.

Measurement-only driver (no product code).  It:
  * installs PerformanceObserver('event', durationThreshold=16, buffered) plus
    a longtask observer (boot.js),
  * drives >= 50 REAL interactions with CDP Input events (trusted, the same
    input path `ab.sh click` uses), each round asserting the listbox is closed
    first and recording whether a state change was actually committed,
  * optionally applies real CDP CPU / network throttling,
  * dumps the raw observer entries + per-round validity log as JSON.

The INP aggregation itself lives in analyze_inp.py; this file never computes it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time

from cdp_client import CDP, open_page_session, parse_cdp_url

HERE = os.path.dirname(os.path.abspath(__file__))

TYPE_TRIGGER = '[role="combobox"][aria-label="注释类型"]'
WINDOW_TRIGGER = '[role="combobox"][aria-label="图谱窗口"]'
PAGESIZE_TRIGGER = '[role="combobox"][aria-label="每页条数"]'
HELP_TRIGGER = 'button[aria-label^="查看说明"]'
ZOOM_IN = 'button[aria-label="放大图谱"]'
ZOOM_OUT = 'button[aria-label="缩小图谱"]'
HELP_CLOSE = 'button[aria-label="关闭说明"]'

# Annotation-type rotation.  Every round asks for a value different from the
# current one so each round must actually commit a state change.
TYPE_ROTATION = ["exon", "cds", "gene", "mrna", "all", "utr5", "utr3", "chrom",
                 "exon", "cds", "mrna", "gene", "utr3", "utr5", "all", "chrom"]
WINDOW_ROTATION = [1, 2, 3, 0]
PAGESIZE_ROTATION = [0, 1, 2]


class Run:
    def __init__(self, cdp: CDP, scenario: str) -> None:
        self.cdp = cdp
        self.scenario = scenario
        self.rounds: list[dict] = []
        self.notes: list[str] = []
        self.errors: list[str] = []
        self.state_changes_escape = 0
        # Last option index picked per selector, so a rotation never re-picks
        # the row that is already selected (that round would change nothing).
        self._last_index: dict[str, int] = {}

    # -------------------------------------------------------------- utilities
    async def ev(self, js: str):
        return await self.cdp.evaluate(f"(async () => {{ {js} }})()")

    async def state(self) -> dict:
        return await self.cdp.evaluate("window.__state ? window.__state() : null")

    async def event_index(self) -> int:
        """How many Event Timing entries exist right now.

        Sampled around every round so each round can be attributed to the
        exact entries it produced, even if the run dies half way through.
        """
        return int(await self.cdp.evaluate(
            "window.__P && window.__P.events ? window.__P.events.length : 0") or 0)

    async def wait_state(self, pred_js: str, ms: int = 12000) -> bool:
        return bool(await self.ev(f"""
          return await window.__wf(() => {{ {pred_js} }}, {ms}, 120);"""))

    async def point(self, sel: str, nth: int = 0):
        return await self.cdp.evaluate(
            f"window.__point ? window.__point({json.dumps(sel)}, {nth}) : null")

    async def trusted_click(self, sel: str, nth: int = 0, settle_ms: int = 350) -> dict:
        """Scroll into view, prove the point hit-tests, dispatch a trusted click."""
        p = await self.point(sel, nth)
        if not p:
            return {"ok": False, "why": "element not found", "sel": sel, "nth": nth}
        if p["disabled"]:
            return {"ok": False, "why": "disabled", "sel": sel, "nth": nth, "point": p}
        if not p["hit"]:
            # elementFromPoint disagrees: do not click blindly, report instead.
            return {"ok": False, "why": "occluded", "sel": sel, "nth": nth, "point": p}
        await self.cdp.click_point(p["x"], p["y"])
        await asyncio.sleep(settle_ms / 1000.0)
        return {"ok": True, "sel": sel, "nth": nth, "point": p}

    async def ensure_listbox_closed(self) -> dict:
        """The runbook pitfall: a stale open listbox flips every later toggle."""
        st = await self.state()
        if not st or not st.get("listboxOpen"):
            return {"forced": False, "state": st}
        await self.cdp.press_escape()
        await asyncio.sleep(0.3)
        ok = await self.wait_state("return !document.querySelector('[role=listbox]')", 4000)
        st2 = await self.state()
        self.state_changes_escape += 1
        return {"forced": True, "closed": ok, "state_after": st2}

    # ------------------------------------------------------------------ steps
    async def open_select(self, sel: str) -> tuple[dict, list]:
        st0 = await self.state()
        click = await self.trusted_click(sel, 0, settle_ms=260)
        opened = await self.wait_state(
            f"return document.querySelector({json.dumps(sel)})?.getAttribute('aria-expanded') === 'true' "
            f"|| !!document.querySelector('[role=listbox]')", 8000)
        opts = await self.cdp.evaluate(
            "[...document.querySelectorAll('[role=\"option\"]')]"
            ".map((o,i)=>({i,text:(o.innerText||'').replace(/\\s+/g,' ').trim().slice(0,44),"
            "selected:o.getAttribute('aria-selected')}))")
        return click, (opts or []) if opened else []

    async def pick_option(self, index: int) -> dict:
        click = await self.trusted_click('[role="option"]', index, settle_ms=420)
        closed = await self.wait_state("return !document.querySelector('[role=listbox]')", 8000)
        click["listboxClosedAfter"] = closed
        return click

    # ------------------------------------------------------------------ rounds
    async def round_filter(self, i: int, key: str) -> dict:
        rec: dict = {"i": i, "kind": "annotation-type-filter", "target": key}
        rec["pre_close"] = await self.ensure_listbox_closed()
        before = await self.state()
        rec["before"] = {"typeValue": before["typeValue"], "chip": before["chip"],
                         "features": before["features"]}
        if before["listboxOpen"]:
            rec["valid"] = False
            rec["why"] = "listbox still open before round"
            return rec
        open_click, opts = await self.open_select(TYPE_TRIGGER)
        rec["open"] = {k: open_click[k] for k in ("ok", "why") if k in open_click}
        rec["optionCount"] = len(opts)
        if not opts:
            rec["valid"] = False
            rec["why"] = "listbox did not open"
            return rec
        tagged = await self.cdp.evaluate(
            f"(() => {{ const r = window.__tagOpt({json.dumps(key)});"
            f" return {{found: r.found, insideClip: r.insideClip, label: r.label}}; }})()")
        rec["tagged"] = tagged
        idx = next((o["i"] for o in opts
                    if tagged.get("found") and _matches(o["text"], key)), None)
        rec["optionIndex"] = idx
        if idx is None:
            rec["valid"] = False
            rec["why"] = f"option for {key!r} not found in {opts}"
            return rec
        rec["pick"] = await self.pick_option(idx)
        after = await self.state()
        rec["after"] = {"typeValue": after["typeValue"], "chip": after["chip"],
                        "features": after["features"]}
        changed = after["typeValue"] != before["typeValue"]
        rec["committed"] = bool(changed and rec["pick"].get("ok"))
        rec["featureDelta"] = after["features"] - before["features"]
        rec["valid"] = bool(rec["committed"])
        if not rec["valid"]:
            rec["why"] = "no committed state change" if not changed else "option click not dispatched"
        return rec

    async def round_select_index(self, i: int, sel: str, label: str,
                                 rotation: list[int], kind: str) -> dict:
        rec: dict = {"i": i, "kind": kind, "sel": sel, "target": label}
        rec["pre_close"] = await self.ensure_listbox_closed()
        before = await self.state()
        trig_txt_before = (await self.cdp.evaluate(
            f"(document.querySelector({json.dumps(sel)})||{{}}).textContent||''")).strip()[:40]
        rec["before"] = {"triggerText": trig_txt_before,
                         "features": before["features"],
                         "featurePageSummary": before["featurePageSummary"]}
        open_click, opts = await self.open_select(sel)
        rec["open"] = {k: open_click[k] for k in ("ok", "why") if k in open_click}
        rec["optionCount"] = len(opts)
        rec["options"] = opts
        if not opts:
            rec["valid"] = False
            rec["why"] = "listbox did not open"
            return rec
        current = next((o["i"] for o in opts if o.get("selected") == "true"), None)
        rec["selectedIndexBefore"] = current
        idx = rotation[i % len(rotation)] % len(opts)
        # A round only counts when it commits a state change, so never re-pick
        # the row that is already selected (nor the one the last round picked):
        # that re-renders nothing and would void the round by construction.
        avoid = {x for x in (current, self._last_index.get(sel)) if x is not None}
        if idx in avoid:
            for step in range(1, len(opts) + 1):
                cand = (idx + step) % len(opts)
                if cand not in avoid:
                    idx = cand
                    break
        self._last_index[sel] = idx
        rec["optionIndex"] = idx
        rec["pick"] = await self.pick_option(idx)
        await asyncio.sleep(0.45)
        after = await self.state()
        trig_txt_after = (await self.cdp.evaluate(
            f"(document.querySelector({json.dumps(sel)})||{{}}).textContent||''")).strip()[:40]
        rec["after"] = {"triggerText": trig_txt_after, "features": after["features"],
                        "featurePageSummary": after["featurePageSummary"]}
        rec["committed"] = bool(rec["pick"].get("ok") and trig_txt_after != trig_txt_before)
        rec["valid"] = rec["committed"]
        if not rec["valid"]:
            rec["why"] = "no committed state change"
        return rec

    async def round_help(self, i: int, nth: int) -> dict:
        rec: dict = {"i": i, "kind": "context-help-open-close", "nth": nth}
        before = await self.state()
        rec["before"] = {"helpOpen": before["helpOpen"]}
        open_click = await self.trusted_click(HELP_TRIGGER, nth, settle_ms=400)
        rec["open"] = {k: open_click[k] for k in ("ok", "why") if k in open_click}
        opened = await self.wait_state(
            "return [...document.querySelectorAll('button[aria-label^=\"查看说明\"]')]"
            ".some(b => b.getAttribute('aria-expanded') === 'true')", 6000)
        rec["dialogOpen"] = opened
        close_click = await self.trusted_click(HELP_CLOSE, 0, settle_ms=400)
        rec["close"] = {k: close_click[k] for k in ("ok", "why") if k in close_click}
        after = await self.state()
        rec["after"] = {"helpOpen": after["helpOpen"]}
        rec["committed"] = bool(open_click.get("ok") and close_click.get("ok") and opened)
        rec["valid"] = rec["committed"]
        if not rec["valid"]:
            rec["why"] = "help popover did not open/close"
        return rec

    async def round_zoom(self, i: int, sel: str) -> dict:
        rec: dict = {"i": i, "kind": "context-zoom", "sel": sel}
        before = await self.state()
        rec["before"] = {"svgWidth": before.get("zoom")}
        click = await self.trusted_click(sel, 0, settle_ms=320)
        rec["click"] = {k: click[k] for k in ("ok", "why") if k in click}
        after = await self.state()
        rec["after"] = {"svgWidth": after.get("zoom")}
        rec["committed"] = bool(click.get("ok") and after.get("zoom") != before.get("zoom"))
        rec["valid"] = rec["committed"]
        if not rec["valid"]:
            rec["why"] = "zoom width unchanged"
        return rec


def _matches(text: str, key: str) -> bool:
    t = text.lower()
    return {
        "exon": t.startswith("exon"), "cds": "cds" in t, "gene": t.startswith("gene"),
        "mrna": "mrna" in t, "all": t.startswith("全部") or t.startswith("all"),
        "utr5": "five_prime" in t, "utr3": "three_prime" in t,
        "chrom": t.startswith("chromosome"),
    }.get(key, False)


async def apply_throttle(cdp: CDP, cpu_rate: float, latency_ms: float, mbps: float) -> dict:
    """Real CDP throttling. Returns the exact parameters plus a verification probe."""
    await cdp.send("Network.enable")
    throughput = mbps * 1024 * 1024 / 8.0
    await cdp.send("Network.emulateNetworkConditions", {
        "offline": False, "latency": latency_ms,
        "downloadThroughput": throughput, "uploadThroughput": throughput})
    await cdp.send("Emulation.setCPUThrottlingRate", {"rate": cpu_rate})

    async def busy_probe():
        return await cdp.evaluate("""
          (() => { const t0 = performance.now();
            let x = 0; for (let i = 0; i < 4e6; i++) x += Math.sqrt(i);
            return { ms: +(performance.now() - t0).toFixed(1), x: x > 0 }; })()""")

    async def net_probe():
        return await cdp.evaluate("""
          (async () => { const t0 = performance.now();
            const r = await fetch('/api/v1/health', { cache: 'no-store' });
            await r.text();
            return { ms: +(performance.now() - t0).toFixed(1), status: r.status }; })()""")

    probe = {"after_throttle": {"cpu": await busy_probe(), "net": await net_probe()}}
    # temporarily lift throttling to measure the un-throttled baseline
    await cdp.send("Emulation.setCPUThrottlingRate", {"rate": 1})
    await cdp.send("Network.emulateNetworkConditions", {
        "offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1})
    probe["baseline"] = {"cpu": await busy_probe(), "net": await net_probe()}
    # re-apply for the measurement phase
    await cdp.send("Network.emulateNetworkConditions", {
        "offline": False, "latency": latency_ms,
        "downloadThroughput": throughput, "uploadThroughput": throughput})
    await cdp.send("Emulation.setCPUThrottlingRate", {"rate": cpu_rate})
    probe["applied"] = {"cpu_rate": cpu_rate, "latency_ms": latency_ms, "mbps": mbps,
                        "downloadThroughput_Bps": throughput}
    return probe


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cdp-url", required=True,
                    help="agent-browser `get cdp-url` output; the browser endpoint "
                         "is resolved to its page target automatically")
    ap.add_argument("--prefer-url", default="127.0.0.1",
                    help="substring the page target's URL must contain")
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rounds-out", default="",
                    help="append every finished round to this .jsonl immediately")
    ap.add_argument("--filter-rounds", type=int, default=26)
    ap.add_argument("--select-rounds", type=int, default=6)
    ap.add_argument("--help-rounds", type=int, default=6)
    ap.add_argument("--zoom-rounds", type=int, default=8)
    ap.add_argument("--cpu-rate", type=float, default=1.0)
    ap.add_argument("--latency-ms", type=float, default=0.0)
    ap.add_argument("--mbps", type=float, default=0.0)
    # The web-vitals aggregation groups interactions that are less than 4 s
    # apart into one window. A machine-gun burst therefore collapses into a
    # single window and P98 degenerates into "the worst interaction". Cutting
    # the run into blocks separated by a deliberate idle gap produces the
    # several interaction windows the 4 s rule is actually for.
    ap.add_argument("--block-size", type=int, default=10,
                    help="rounds per interaction window")
    ap.add_argument("--block-gap-s", type=float, default=5.0,
                    help="idle seconds inserted between blocks (0 disables)")
    ap.add_argument("--shot", default="")
    ap.add_argument("--shot-open-listbox", default="")
    args = ap.parse_args()

    with open(os.path.join(HERE, "boot.js"), encoding="utf-8") as fh:
        boot_js = fh.read()

    started = time.time()
    rounds_fh = None
    if args.rounds_out:
        # Truncated on purpose: a re-run must never append to a previous run.
        rounds_fh = open(args.rounds_out, "w", encoding="utf-8")

    cdp, where = await open_page_session(parse_cdp_url(args.cdp_url),
                                         prefer=args.prefer_url)
    async with cdp:
        r = Run(cdp, args.scenario)
        r.notes.append("cdp target: " + json.dumps(where, ensure_ascii=False))
        await cdp.send("Page.enable")
        await cdp.send("Runtime.enable")
        boot = await cdp.evaluate(boot_js)
        r.notes.append(f"boot: {json.dumps(boot, ensure_ascii=False)}")

        ready = await r.ev("return await window.__wf(() => "
                           "!!document.querySelector('[role=\\\"combobox\\\"][aria-label=\\\"注释类型\\\"]') "
                           "&& document.querySelectorAll('[data-feature-id]').length > 0, 120000, 300);")
        r.notes.append(f"page_ready(type combobox + >=1 feature node): {bool(ready)}")
        if not ready:
            raise SystemExit("page never became ready (extract region missing?)")

        throttle = None
        if args.cpu_rate != 1.0 or args.latency_ms > 0:
            throttle = await apply_throttle(cdp, args.cpu_rate, args.latency_ms, args.mbps)
            r.notes.append("throttle probe: " + json.dumps(throttle, ensure_ascii=False))

        if args.shot_open_listbox:
            await r.ensure_listbox_closed()
            await r.trusted_click(TYPE_TRIGGER, 0, settle_ms=500)
            await cdp.screenshot(args.shot_open_listbox)

        # Discard everything the setup phase produced; only the interaction
        # phase below is measured.  Runtime.evaluate rejects a top-level
        # `return`, so the whole thing has to be an IIFE.
        await cdp.evaluate("(() => { window.__P.events.length = 0; window.__P.longtasks.length = 0;"
                           " window.__phaseStart = performance.now(); return true; })()")
        t0 = time.time()

        def dump_rounds() -> None:
            if rounds_fh:
                rounds_fh.write(json.dumps(r.rounds[-1], ensure_ascii=False) + "\n")
                rounds_fh.flush()

        async def gap_if_needed(i: int) -> None:
            if args.block_gap_s > 0 and i > 1 and (i - 1) % max(1, args.block_size) == 0:
                r.notes.append(f"idle gap {args.block_gap_s}s before round {i}")
                await asyncio.sleep(args.block_gap_s)

        async def one_round(i: int, make) -> None:
            """Time-stamp, run and immediately persist a single round."""
            before = await r.event_index()
            rec = await make()
            rec["eventIndexBefore"] = before
            rec["eventIndexAfter"] = await r.event_index()
            r.rounds.append(rec)
            dump_rounds()

        i = 0
        error = None
        try:
            for n in range(args.filter_rounds):
                i += 1
                await gap_if_needed(i)
                await one_round(
                    i, lambda i=i, n=n: r.round_filter(
                        i, TYPE_ROTATION[n % len(TYPE_ROTATION)]))
            for n in range(args.select_rounds):
                i += 1
                await gap_if_needed(i)
                await one_round(
                    i, lambda i=i, n=n: r.round_select_index(
                        i, WINDOW_TRIGGER, "图谱窗口", WINDOW_ROTATION,
                        "context-window-size"))
            for n in range(args.select_rounds):
                i += 1
                await gap_if_needed(i)
                await one_round(
                    i, lambda i=i, n=n: r.round_select_index(
                        i, PAGESIZE_TRIGGER, "每页条数", PAGESIZE_ROTATION,
                        "feature-page-size"))
            for n in range(args.help_rounds):
                i += 1
                await gap_if_needed(i)
                await one_round(i, lambda i=i, n=n: r.round_help(i, n % 3))
            for n in range(args.zoom_rounds):
                i += 1
                await gap_if_needed(i)
                await one_round(
                    i, lambda i=i, n=n: r.round_zoom(
                        i, ZOOM_IN if n % 2 == 0 else ZOOM_OUT))
        except Exception as exc:  # noqa: BLE001 - keep whatever was measured
            # A dead run must still hand back the entries it did produce.
            error = f"{type(exc).__name__}: {exc}"
            r.errors.append(error)
            await asyncio.sleep(0.5)

        wall = time.time() - t0
        try:
            final = await r.state()
        except Exception:  # noqa: BLE001
            final = None
        entries = await cdp.evaluate("""
          (() => ({ events: window.__P.events, longtasks: window.__P.longtasks,
                    eventsSupported: window.__P.eventsSupported,
                    longtaskSupported: window.__P.longtaskSupported,
                    phaseEnd: +performance.now().toFixed(1) }))()""")
        if args.shot:
            await cdp.screenshot(args.shot)

        # Attribute the raw entries back to the round that produced them.
        evs = entries.get("events") or []
        for rec in r.rounds:
            b, a = rec.get("eventIndexBefore"), rec.get("eventIndexAfter")
            sl = evs[b:a] if (b is not None and a is not None and 0 <= b <= a <= len(evs)) else []
            rec["entryCount"] = len(sl)
            rec["trustedEntryCount"] = sum(
                1 for e in sl if (e.get("interactionId") or 0) > 0)
            rec["maxEntryDurationMs"] = max((e["duration"] for e in sl), default=None)
            rec["maxInteractionId"] = max(
                (e.get("interactionId") or 0 for e in sl), default=None)

        payload = {
            "scenario": args.scenario,
            "started_at": started,
            "throttle_request": {"cpu_rate": args.cpu_rate, "latency_ms": args.latency_ms,
                                 "mbps": args.mbps, "block_size": args.block_size,
                                 "block_gap_s": args.block_gap_s},
            "throttle": throttle,
            "interaction_phase_wall_s": round(wall, 1),
            "aborted_with_error": error,
            "final_state": final,
            "rounds": r.rounds,
            "observer": entries,
            "notes": r.notes,
        }
    if rounds_fh:
        rounds_fh.close()
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)

    valid = sum(1 for x in r.rounds if x.get("valid"))
    # Every round is two trusted clicks (open the control + commit the choice,
    # or open + close the help popover) except the zoom rounds, which are one.
    clicks = sum(1 if x.get("kind") == "context-zoom" else 2 for x in r.rounds)
    print(json.dumps({"scenario": args.scenario, "rounds": len(r.rounds),
                      "valid_rounds": valid, "expected_trusted_clicks": clicks,
                      "raw_event_entries": len(entries["events"]),
                      "trusted_entries": sum(
                          1 for e in entries["events"] if (e.get("interactionId") or 0) > 0),
                      "longtasks": len(entries["longtasks"]),
                      "forced_escapes": r.state_changes_escape,
                      "aborted_with_error": error,
                      "wall_s": round(wall, 1)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
