#!/usr/bin/env python3
"""Task B follow-up: does the gzip step block the server event loop?

Starlette 1.7's ``GZipMiddleware`` compresses in an anyio worker thread once the
body exceeds ``thread_minimum_size`` (131072 B), so a large ``Accept-Encoding:
gzip`` response should cost wall clock *for that request* without stalling
concurrent requests.  This probe fires the same 2 MB real response serially and
then 4-at-a-time through ``httpx.ASGITransport`` and compares the wall clocks:

* serial N requests  -> N x compression time;
* 4 concurrent       -> ~1 x compression time if the work is offloaded,
                        ~N x if the event loop is blocked.

    PRIMER_DATA_DIR=.tool-tmp/b73-data .venv/bin/python gzip_concurrency_probe.py
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import time

import httpx

B73 = "52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11"
REGION = f"/api/v1/genomes/{B73}/region?seqid=chr1&position=1000000&upstream=1000000&downstream=1000000"
REMOTE_CLIENT = ("10.0.0.5", 12345)


async def timed_get(app, encoding: str) -> tuple[float, int, str | None]:
    transport = httpx.ASGITransport(app=app, client=REMOTE_CLIENT)
    async with httpx.AsyncClient(transport=transport, base_url="http://workbench.invalid",
                                 trust_env=False, timeout=600.0) as client:
        t0 = time.perf_counter()
        response = await client.get(REGION, headers={"Accept-Encoding": encoding})
        body = response.content
        wall = time.perf_counter() - t0
    return wall, len(body), response.headers.get("content-encoding")


async def main_async(args) -> int:
    from primer3.web import create_app

    app = create_app()
    result = {
        "schema": "primer3-remote-gzip-concurrency/1",
        "date": "2026-10-18",
        "endpoint": REGION,
        "client": f"{REMOTE_CLIENT[0]}:{REMOTE_CLIENT[1]}",
        "python": sys.version.split()[0],
        "starlette": __import__("starlette").__version__,
        "question": "does the gzip step block the event loop, or does it run off-loop?",
        "runs": [],
    }

    # warm caches first so the comparison is about gzip, not index validation
    await timed_get(app, "identity")

    for encoding in ("identity", "gzip"):
        for label, concurrency, repeats in (("serial", 1, 3), ("concurrent4", 4, 3)):
            walls = []
            wire = enc = None
            for _ in range(repeats):
                t0 = time.perf_counter()
                if concurrency == 1:
                    samples = [await timed_get(app, encoding)]
                else:
                    samples = await asyncio.gather(*[timed_get(app, encoding) for _ in range(concurrency)])
                batch = time.perf_counter() - t0
                walls.append(batch)
                wire, enc = samples[0][1], samples[0][2]
            result["runs"].append({
                "accept_encoding": encoding,
                "mode": label,
                "concurrency": concurrency,
                "repeats": repeats,
                "batch_wall_s": [round(w, 4) for w in walls],
                "batch_wall_p50_s": round(statistics.median(walls), 4),
                "per_request_wall_p50_s": round(statistics.median(walls) / concurrency, 4),
                "decoded_bytes": wire,  # httpx auto-decodes; wire bytes are in task-b-gzip-remote.json
                "content_encoding": enc,
            })
            print(json.dumps(result["runs"][-1], ensure_ascii=False), flush=True)

    by = {(r["accept_encoding"], r["mode"]): r for r in result["runs"]}
    result["conclusion"] = {
        "gzip_serial_batch_p50_s": by[("gzip", "serial")]["batch_wall_p50_s"],
        "gzip_concurrent4_batch_p50_s": by[("gzip", "concurrent4")]["batch_wall_p50_s"],
        "identity_concurrent4_batch_p50_s": by[("identity", "concurrent4")]["batch_wall_p50_s"],
        "note": (
            "if gzip_concurrent4_batch_p50_s is close to gzip_serial_batch_p50_s (not 4x), the "
            "compression ran concurrently in worker threads and did not block the event loop"
        ),
    }

    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print(f"wrote {args.out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default=".tool-tmp/b73-data")
    parser.add_argument("--out", default="task-b-gzip-concurrency.json")
    args = parser.parse_args()
    os.environ["PRIMER_DATA_DIR"] = os.path.abspath(args.data_dir)
    os.environ.setdefault("PRIMER_OPEN_BROWSER", "false")
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
