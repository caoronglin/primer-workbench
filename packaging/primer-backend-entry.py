"""
Entry point for the PyInstaller-built `primer-backend` sidecar binary.

Reads PRIMER_PORT / PRIMER_HOST / PRIMER_DATA_DIR from the environment (set by
the Tauri wrapper or the portable launcher script) and starts uvicorn on
127.0.0.1. Passing --no-browser prevents auto-launching a browser (Tauri mode).
Passing --open-browser will launch the system default browser after startup.
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import webbrowser


def _open_browser_delayed(url: str, delay: float = 1.5) -> None:
    def _worker():
        time.sleep(delay)
        try:
            webbrowser.open(url)
        except Exception:
            pass
    threading.Thread(target=_worker, daemon=True).start()


def main() -> int:
    parser = argparse.ArgumentParser(prog="primer-backend", add_help=True)
    parser.add_argument("--host", default=None, help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (default: $PRIMER_PORT or 8787)")
    parser.add_argument("--data-dir", default=None, help="Data directory (default: $PRIMER_DATA_DIR)")
    parser.add_argument("--open-browser", action="store_true",
                        help="Open the default web browser after startup")
    parser.add_argument("--no-browser", action="store_true",
                        help="Do not open a web browser (Tauri/sidecar mode)")
    args = parser.parse_args()

    # Ensure bundled Cython/Primer3 resources are importable
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        os.chdir(meipass)
        for p in [meipass, os.path.join(meipass, "_internal")]:
            if p not in sys.path:
                sys.path.insert(0, p)
        src_dir = os.path.join(meipass, "primer3", "src", "libprimer3")
        if os.path.isdir(src_dir):
            os.environ.setdefault("PRIMER3_THERMO_PARAMS_PATH", src_dir)

    import uvicorn

    host = args.host or os.environ.get("PRIMER_HOST", "127.0.0.1")
    port = args.port or int(os.environ.get("PRIMER_PORT", "8787"))
    data_dir = args.data_dir or os.environ.get("PRIMER_DATA_DIR")
    if data_dir:
        os.environ["PRIMER_DATA_DIR"] = data_dir

    url = f"http://{host}:{port}/"
    if args.open_browser:
        _open_browser_delayed(url)
        sys.stderr.write(f"Primer3 Workbench starting at {url}\\n")

    uvicorn.run(
        "primer3.web.app:create_app",
        factory=True,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
        loop="asyncio",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
