"""Trusted input acceptance on rebuilt Workbench, using real B73 data.

Preparation uses synthetic input; every acceptance key/click uses CDP Input.
No metric collector or synthetic event is used to certify INP here.
"""
import asyncio
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
HARNESS = HERE.parent / "2026-10-20-round52-inp-50windows"
sys.path.insert(0, str(HARNESS))
from cdp_client import open_page_session, parse_cdp_url  # noqa: E402


async def main():
    result = {"checks": [], "ok": False}
    cdp, where = await open_page_session(parse_cdp_url(sys.argv[1]), prefer="127.0.0.1:8836")
    result["connection"] = where
    try:
        async with cdp:
            await cdp.evaluate((HARNESS / "boot.js").read_text())
            result["setup"] = await cdp.evaluate((HERE / "setup.js").read_text())
            assert result["setup"]["ok"], result["setup"]
            result["index_sha256"] = hashlib.sha256((ROOT / "primer3/web_assets/index.html").read_bytes()).hexdigest()
            result["scripts"] = await cdp.evaluate("[...document.scripts].map(x=>x.src)")
            await cdp.evaluate("""window.__acceptanceEvents=[];
                for (const type of ['keydown','click','focusin']) document.addEventListener(type,e=>{
                    window.__acceptanceEvents.push({type,key:e.key,trusted:e.isTrusted,
                        label:e.target.getAttribute?.('aria-label'),tag:e.target.tagName});
                },true);""")

            async def wait(js, timeout=30000):
                ok = await cdp.evaluate(f"window.__wf(()=>({js}),{timeout},100)")
                assert ok, js
                return ok

            async def click(selector, index=0):
                point = await cdp.evaluate(f"window.__point({json.dumps(selector)},{index})")
                assert point and point["hit"] and not point["disabled"], (selector, point)
                await cdp.click_point(point["x"], point["y"])

            async def key(name, code):
                params = {"key": name, "code": name, "windowsVirtualKeyCode": code,
                          "nativeVirtualKeyCode": code}
                down = {"type": "rawKeyDown", **params}
                if name == "Enter":
                    # Enter's native button activation needs a keypress/char;
                    # rawKeyDown alone is not a complete Enter input sequence.
                    down.update(type="keyDown", text="\r", unmodifiedText="\r")
                await cdp.send("Input.dispatchKeyEvent", down)
                await cdp.send("Input.dispatchKeyEvent", {"type": "keyUp", **params})

            async def check(label, js):
                detail = await wait(js)
                result["checks"].append({"label": label, "passed": True, "detail": detail})

            # Searchable option navigation, then Escape focus restoration.
            trigger = '[role="combobox"][aria-label="注释类型"]'
            await click(trigger)
            await wait("document.activeElement?.type==='search'")
            await key("ArrowDown", 40)
            await key("End", 35)
            await check("searchable End reaches last", """(()=>{
                const opts=[...document.querySelectorAll('[role=option]')];
                return opts.length>1 && document.activeElement.getAttribute('aria-activedescendant')===opts.at(-1).id;
            })()""")
            await key("Home", 36)
            await check("searchable Home reaches first", """(()=>{
                const opts=[...document.querySelectorAll('[role=option]')];
                return document.activeElement.getAttribute('aria-activedescendant')===opts[0]?.id;
            })()""")
            await key("Escape", 27)
            await check("Escape returns trigger focus", f"document.activeElement===document.querySelector({json.dumps(trigger)})")

            # Non-searchable control must keep its existing Home/End behavior.
            window = '[role="combobox"][aria-label="图谱窗口"]'
            await click(window)
            await wait("!!document.querySelector('[role=listbox]')")
            await key("End", 35)
            await check("plain End reaches last", """document.activeElement.getAttribute('aria-activedescendant')===document.querySelector('[role=option]:last-child')?.id""")
            await key("Home", 36)
            await check("plain Home reaches first", """document.activeElement.getAttribute('aria-activedescendant')===document.querySelector('[role=option]')?.id""")
            # Select 50 kb using the live third option, to expose dense repeats.
            await click('[role="option"]', 2)
            await wait("!document.querySelector('[role=listbox]')")
            await wait("!!document.querySelector('[data-testid=feature-page-size]')", 90000)
            await click('[data-testid="feature-page-size"]')
            await wait("!!document.querySelector('[role=listbox]')")
            await click('[role="option"]', 0)  # 100 per page
            await wait("!document.querySelector('[role=listbox]')")
            await wait("document.querySelector('[data-testid=repeat-page-next]') && !document.querySelector('[data-testid=repeat-page-next]').disabled", 90000)

            result["repeat_summaries"] = []
            for direction, opposite in (("next", "prev"), ("prev", "next")):
                selector = f'[data-testid="repeat-page-{direction}"]'
                for turn in range(8):
                    if await cdp.evaluate(f"document.querySelector({json.dumps(selector)}).disabled"):
                        break
                    before = await wait("document.querySelector('[data-testid=repeat-page-summary]')?.textContent")
                    if direction == "next" and turn == 0:
                        await click(selector)
                    else:
                        assert await cdp.evaluate(f"document.activeElement===document.querySelector({json.dumps(selector)})")
                        await key("Enter", 13)
                    await wait("(()=>{const s=document.querySelector('[data-testid=repeat-page-summary]');return s && s.textContent!==" + json.dumps(before) + ";})()")
                else:
                    raise AssertionError("repeat boundary was not reached in 8 pages")
                await check(f"repeat {direction} disabled transfers to {opposite}", f"document.activeElement===document.querySelector('[data-testid=repeat-page-{opposite}]')")
                result["repeat_summaries"].append(await cdp.evaluate("document.querySelector('[data-testid=repeat-page-summary]').textContent"))
            await cdp.screenshot(str(HERE / "acceptance.png"))
            result["events"] = await cdp.evaluate("window.__acceptanceEvents")
            assert all(x["trusted"] for x in result["events"] if x["type"] in ("keydown", "click"))
            result["ok"] = True
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        (HERE / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print(json.dumps({k:v for k,v in result.items() if k != "events"}, ensure_ascii=False))


asyncio.run(main())
