"""Target 4c — the real HTTP endpoint: GET /api/v1/genomes against a live uvicorn.

Service-level numbers (t4_library.py) exclude FastAPI routing, response-model
validation and JSON serialization, which at 10,000 rows is a 5.7 MiB body.  This
script starts the real app on a loopback port with PRIMER_DATA_DIR pointed at the
synthetic library and times the endpoint over the wire.

Run:  .venv/bin/python .tool-tmp/perf-profile/t4c_http_list.py [rows]
"""
from __future__ import annotations

import json
import os
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

ROWS = int(sys.argv[1]) if len(sys.argv) > 1 else 10_000
DATA_DIR = C.SCRATCH / "t4" / "library" / str(ROWS)
REPEATS = 20


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> None:
    if not (DATA_DIR / "uploads").exists():
        raise SystemExit(f"library for {ROWS} rows not built; run t4_library.py first")

    env = dict(os.environ, PRIMER_DATA_DIR=str(DATA_DIR), PRIMER_WEB_HOST="127.0.0.1")
    port = free_port()
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "--factory", "primer3.web.app:create_app",
         "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(REPO), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    try:
        # httpx in this venv cannot parse an IPv4 URL under Python 3.14
        # (InvalidURL: ':1]'), so the wire measurement uses stdlib http.client.
        import http.client

        path = "/api/v1/genomes"

        def get() -> tuple[bytes, float]:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=180.0)
            try:
                t0 = time.perf_counter()
                conn.request("GET", path)
                response = conn.getresponse()
                body = response.read()
                return body, (time.perf_counter() - t0) * 1000
            finally:
                conn.close()

        deadline = time.time() + 90
        ready = False
        while time.time() < deadline:
            if server.poll() is not None:
                raise SystemExit(f"server died: {server.stderr.read().decode()[-2000:]}")
            try:
                body, _ = get()
                ready = True
                break
            except OSError:
                time.sleep(0.5)
        if not ready:
            raise SystemExit("server never became ready")

        warm = get()[0]  # untimed warm-up
        samples, sizes = [], []
        for _ in range(REPEATS):
            body, ms = get()
            samples.append(ms)
            sizes.append(len(body))
        rows = len(json.loads(body)["genomes"])

        C.save("t4c_http_list", {
            "target": "4c_genome_library_list_http", "synthetic": True, "rows_on_disk": ROWS,
            "endpoint": "GET /api/v1/genomes", "server": "uvicorn --factory primer3.web.app:create_app",
            "warmup": "one untimed GET", "repeats": REPEATS,
            "latency_ms": C.summarize(samples),
            "payload_bytes_p50": statistics.median(sizes),
            "payload_bytes_min": min(sizes), "payload_bytes_max": max(sizes),
            "rows_in_response": rows,
            "cache_note": "warm: OS page cache and the GenomeService list/meta caches are hot after the warm-up GET",
            "client": "stdlib http.client over loopback; httpx unusable in this venv (InvalidURL on IPv4)",
        })
        print(f"[http rows={ROWS}] returned {rows} genomes | P50 {C.pct(samples,0.5):.0f} ms | "
              f"P95 {C.pct(samples,0.95):.0f} ms | body {statistics.median(sizes)/2**20:.2f} MiB")
    finally:
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    main()
