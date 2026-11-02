#!/usr/bin/env python3
"""Minimal raw-Chrome-DevTools-Protocol client used by this evidence run.

Measurement-only helper (not product code).

`agent-browser` exposes no `cdp send`-style raw command (verified in this
round: `ab.sh --help` lists commands only; there is no `cdp` subcommand), but it
does expose `agent-browser get cdp-url`.  Talking to that endpoint directly is
the only way to issue arbitrary CDP methods such as `Emulation.setCPUThrottlingRate`
and `Network.emulateNetworkConditions` while still driving the page through
agent-browser's own (trusted) input pipeline for the rest of the work.

Only the stdlib + `websockets` (already in .venv) are used.

IMPORTANT (found by the 2026-10-18 run, attempt 1): `get cdp-url` returns the
**browser** endpoint, `ws://host:port/devtools/browser/<uuid>`.  Only
browser-level domains answer there — `Browser.getVersion` works, but
`Runtime.evaluate` and `Page.enable` fail with
`{'code': -32601, 'message': "'Runtime.evaluate' wasn't found"}`.
Use `open_page_session()`, which resolves a real page target.
"""

from __future__ import annotations

import asyncio
import json
import re
import urllib.request
from typing import Any

import websockets


class CDPError(RuntimeError):
    pass


class CDP:
    """One websocket connection to one target; request/response by message id."""

    def __init__(self, url: str, timeout: float = 60.0,
                 session_id: str | None = None) -> None:
        self.url = url
        self.timeout = timeout
        self.session_id = session_id
        self._ws: Any = None
        self._id = 0
        self._pending: dict[int, asyncio.Future] = {}
        self._reader: asyncio.Task | None = None

    async def __aenter__(self) -> CDP:
        self._ws = await websockets.connect(self.url, max_size=64 * 1024 * 1024)
        self._reader = asyncio.create_task(self._pump())
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._reader:
            self._reader.cancel()
            try:
                await self._reader
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        if self._ws:
            await self._ws.close()

    async def _pump(self) -> None:
        assert self._ws is not None
        try:
            async for raw in self._ws:
                try:
                    msg = json.loads(raw)
                except (ValueError, TypeError):
                    continue
                fut = self._pending.pop(msg.get("id"), None)
                if fut is not None and not fut.done():
                    fut.set_result(msg)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - connection teardown ends the pump
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(CDPError("websocket closed"))
            self._pending.clear()

    async def send(self, method: str, params: dict | None = None,
                   session_id: str | None = None) -> dict:
        assert self._ws is not None
        # A flat Target.attachToTarget session, when present, must ride along on
        # every page-domain command or the browser endpoint rejects them.
        sid = session_id or self.session_id
        self._id += 1
        msg_id = self._id
        payload: dict[str, Any] = {"id": msg_id, "method": method,
                                   "params": params or {}}
        if sid:
            payload["sessionId"] = sid
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[msg_id] = fut
        await self._ws.send(json.dumps(payload))
        msg = await asyncio.wait_for(fut, self.timeout)
        if "error" in msg:
            raise CDPError(f"{method}: {msg['error']}")
        return msg.get("result", {})

    # ---------------------------------------------------------------- helpers

    async def evaluate(self, expression: str, await_promise: bool = True):
        """Runtime.evaluate, unwrapping exceptions and returning the JSON value."""
        res = await self.send("Runtime.evaluate", {
            "expression": expression,
            "returnByValue": True,
            "awaitPromise": await_promise,
            "userGesture": False,
        })
        if res.get("exceptionDetails"):
            raise CDPError("page exception: " +
                           json.dumps(res["exceptionDetails"], ensure_ascii=False)[:800])
        return res.get("result", {}).get("value")

    async def click_point(self, x: float, y: float) -> None:
        """A real trusted mouse click via the Input domain (same path ab.sh uses)."""
        common = {"x": x, "y": y, "button": "left", "clickCount": 1,
                  "buttons": 1, "pointerType": "mouse"}
        await self.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y,
                                                     "buttons": 0, "pointerType": "mouse"})
        await self.send("Input.dispatchMouseEvent", {"type": "mousePressed", **common})
        await self.send("Input.dispatchMouseEvent", {"type": "mouseReleased", **common})

    async def press_escape(self) -> None:
        base = {"key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27,
                "nativeVirtualKeyCode": 27}
        await self.send("Input.dispatchKeyEvent", {"type": "rawKeyDown", **base})
        await self.send("Input.dispatchKeyEvent", {"type": "keyUp", **base})

    async def screenshot(self, path: str) -> None:
        res = await self.send("Page.captureScreenshot", {"format": "png",
                                                        "captureBeyondViewport": False})
        import base64
        with open(path, "wb") as fh:
            fh.write(base64.b64decode(res["data"]))


CDP_URL_RE = re.compile(r"ws://[^\s\"']+")


def parse_cdp_url(text: str) -> str:
    m = CDP_URL_RE.search(text)
    if not m:
        raise CDPError(f"no ws:// url in agent-browser output: {text[:400]!r}")
    return m.group(0)


def _discovery_url(ws_url: str) -> str:
    m = re.match(r"wss?://([^/]+)/", ws_url)
    if not m:
        raise CDPError(f"cannot derive host:port from {ws_url!r}")
    scheme = "https" if ws_url.startswith("wss") else "http"
    return f"{scheme}://{m.group(1)}/json/list"


def _fetch_discovery(url: str, timeout: float) -> list[dict]:
    """Blocking GET of the DevTools discovery endpoint (run via to_thread)."""
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def page_target_url(ws_url: str, prefer: str = "",
                          timeout: float = 10.0) -> tuple[str, str]:
    """Return (page websocket url, how it was found) for a browser endpoint.

    Uses the DevTools HTTP discovery endpoint that Chrome exposes on the same
    host:port.  `prefer` is a substring the page URL should contain (the app's
    host:port), so a stray about:blank or extension page cannot win.
    """
    url = _discovery_url(ws_url)
    targets = await asyncio.to_thread(_fetch_discovery, url, timeout)
    pages = [t for t in targets
             if t.get("type") == "page" and t.get("webSocketDebuggerUrl")
             and not str(t.get("url", "")).startswith("devtools://")]
    if not pages:
        raise CDPError(f"no page target at {url}: "
                       f"{[t.get('type') for t in targets]}")
    chosen = next((t for t in pages if prefer and prefer in str(t.get("url", ""))),
                  pages[0])
    return str(chosen["webSocketDebuggerUrl"]), f"http-discovery:{url}"


async def open_page_session(browser_ws_url: str, prefer: str = "",
                            timeout: float = 60.0) -> tuple[CDP, dict]:
    """Open a CDP connection that can actually drive the page.

    Two ways out of a browser endpoint, tried in this order:
      1. the page target's own websocket URL (from HTTP discovery), or
      2. `Target.attachToTarget(flatten=True)` on the browser endpoint, whose
         sessionId is then carried by every command.

    Returns the live connection plus a provenance record.
    """
    # (1) direct page target
    try:
        page_url, how = await page_target_url(browser_ws_url, prefer)
        cdp = CDP(page_url, timeout=timeout)
        await cdp.__aenter__()
        await cdp.send("Runtime.enable")
        return cdp, {"how": how, "url": page_url, "attached": False}
    except Exception as exc:  # noqa: BLE001 - fall through to (2)
        discovery_error = f"{type(exc).__name__}: {exc}"

    # (2) flat session on the browser endpoint
    cdp = CDP(browser_ws_url, timeout=timeout)
    await cdp.__aenter__()
    targets = await cdp.send("Target.getTargets")
    infos = [t for t in targets.get("targetInfos", []) if t.get("type") == "page"]
    if prefer:
        infos.sort(key=lambda t: 0 if prefer in str(t.get("url", "")) else 1)
    if not infos:
        await cdp.__aexit__()
        raise CDPError(f"no page target to attach (discovery said: {discovery_error})")
    attached = await cdp.send("Target.attachToTarget",
                              {"targetId": infos[0]["targetId"], "flatten": True})
    cdp.session_id = attached.get("sessionId")
    await cdp.send("Runtime.enable")
    return cdp, {"how": "Target.attachToTarget(flatten)",
                 "url": browser_ws_url,
                 "attached": True,
                 "targetId": infos[0]["targetId"],
                 "sessionId": cdp.session_id,
                 "discovery_error": discovery_error}
