#!/usr/bin/env python3
"""Task B bench: remote-client gzip wall clock for large JSON responses.

Drives the **real** ASGI application in-process through
``httpx.ASGITransport(app=app, client=("10.0.0.5", 12345))`` so the request
looks like it came from a non-loopback address, and compares it with the
loopback client that ``_RemoteOnlyGZipMiddleware`` (``primer3/web/app.py``)
must leave uncompressed.

Measured per endpoint x encoding x client:

* ``wire_bytes``      -- bytes actually handed to the transport (``iter_raw``),
                         i.e. what a network would carry;
* ``client_wall_s``   -- full request wall clock including reading the body;
* ``decompress_s``    -- client-side ``gzip.decompress`` of those wire bytes;
* ``json_parse_s``    -- ``json.loads`` of the decoded body;
* ``zlib_level9_s``   -- server-side compression cost proxy: the same bytes run
                         through ``zlib.compress(level=9)``, which is what
                         Starlette's ``GZipMiddleware`` (compresslevel=9) does.

    PRIMER_DATA_DIR=.tool-tmp/b73-data .venv/bin/python gzip_remote_bench.py

Limitations are printed in the summary: ASGITransport is not a network, so no
RTT/bandwidth is modelled, and the compression time is *inside* the response
time rather than separated by the transport.
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import os
import statistics
import sys
import time
import zlib

import httpx

B73 = "52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11"
DEFAULT_ENDPOINTS = [
    "/api/v1/genomes",
    "/api/v1/genomes?view=summary",
    f"/api/v1/genomes/{B73}/features?limit=500",
    f"/api/v1/genomes/{B73}/region?seqid=chr1&position=1000000&upstream=1000000&downstream=1000000",
]
REMOTE_CLIENT = ("10.0.0.5", 12345)
LOOPBACK_CLIENT = ("127.0.0.1", 54321)


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = q / 100 * (len(ordered) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def agg(values: list[float], digits: int = 4) -> dict:
    return {
        "n": len(values),
        "values": [round(v, digits) for v in values],
        "p50": round(pct(values, 50) or 0, digits),
        "p95": round(pct(values, 95) or 0, digits),
        "min": round(min(values), digits) if values else None,
        "max": round(max(values), digits) if values else None,
        "mean": round(statistics.fmean(values), digits) if values else None,
    }


async def one_request(app, client_addr, endpoint: str, accept_encoding: str, return_bytes: bool = False) -> dict:
    """Single ASGI request; returns wire/decoded bytes and client-side timings."""
    transport = httpx.ASGITransport(app=app, client=client_addr)
    headers = {"Accept-Encoding": accept_encoding} if accept_encoding else {}
    async with httpx.AsyncClient(transport=transport, base_url="http://workbench.invalid",
                                 trust_env=False, timeout=600.0) as client:
        t0 = time.perf_counter()
        async with client.stream("GET", endpoint, headers=headers) as response:
            wire_chunks: list[bytes] = []
            async for chunk in response.aiter_raw():
                wire_chunks.append(chunk)
            client_wall = time.perf_counter() - t0
            status = response.status_code
            resp_headers = dict(response.headers)
    wire = b"".join(wire_chunks)

    t0 = time.perf_counter()
    plain = gzip.decompress(wire) if resp_headers.get("content-encoding") == "gzip" else wire
    decompress_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    json.loads(plain.decode("utf-8"))
    json_parse_s = time.perf_counter() - t0

    sample = {
        "endpoint": endpoint,
        "client": f"{client_addr[0]}:{client_addr[1]}",
        "accept_encoding": accept_encoding or "<default>",
        "status": status,
        "content_encoding": resp_headers.get("content-encoding"),
        "vary": resp_headers.get("vary"),
        "content_type": resp_headers.get("content-type"),
        "wire_bytes": len(wire),
        "decoded_bytes": len(plain),
        "client_wall_s": round(client_wall, 4),
        "decompress_s": round(decompress_s, 5),
        "json_parse_s": round(json_parse_s, 5),
    }
    if return_bytes:
        sample["_plain"] = plain
    return sample


def compression_cost(plain: bytes, level: int = 9, repeats: int = 5) -> dict:
    samples = []
    out_len = None
    for _ in range(repeats):
        t0 = time.perf_counter()
        blob = zlib.compress(plain, level)
        samples.append(time.perf_counter() - t0)
        out_len = len(blob)
    return {"level": level, "bytes_in": len(plain), "bytes_out": out_len, "timing": agg(samples, 5)}


async def main_async(args) -> int:
    from primer3.web import create_app  # imported after PRIMER_DATA_DIR is set

    app = create_app()
    result = {
        "schema": "primer3-remote-gzip-bench/1",
        "date": "2026-10-18",
        "baseline_commit": "573ed9c",
        "environment": {
            "data_dir": os.environ.get("PRIMER_DATA_DIR"),
            "python": sys.version.split()[0],
            "fastapi": __import__("fastapi").__version__,
            "starlette": __import__("starlette").__version__,
            "httpx": httpx.__version__,
            "transport": "httpx.ASGITransport(app=create_app(), client=(host, port)) in-process",
            "remote_client": f"{REMOTE_CLIENT[0]}:{REMOTE_CLIENT[1]}",
            "loopback_client": f"{LOOPBACK_CLIENT[0]}:{LOOPBACK_CLIENT[1]}",
        },
        "method": {
            "wire_bytes": "sum(len(chunk) for chunk in response.aiter_raw()) -- undecoded transfer bytes",
            "client_wall_s": "perf_counter around the full ASGI request including body read",
            "decompress_s": "gzip.decompress() of the wire bytes, measured in-process",
            "json_parse_s": "json.loads() of the decoded body, measured in-process",
            "compression_cost": "zlib.compress(plain, level=9) on the same payload; "
                                "Starlette GZipMiddleware uses compresslevel=9",
            "repeat_order": "per repeat: remote identity, remote gzip, loopback gzip, loopback identity",
            "cache_note": "no sleep between repeats; the genomes list page cache TTL is "
                          "index_cache_ttl_seconds=30s by default, so identity/gzip repeats "
                          "of the same endpoint share a warm in-process page cache",
            "caveats": "ASGITransport is not a network: no RTT, no bandwidth, no TLS; the gzip "
                       "compression cost is inside the measured response time and cannot be "
                       "subtracted out exactly (see compression_cost for the isolated estimate)",
        },
        "repeats": args.repeats,
        "endpoints": args.endpoints,
        "measurements": [],
    }

    for endpoint in args.endpoints:
        cases = [
            (REMOTE_CLIENT, "identity"),
            (REMOTE_CLIENT, "gzip"),
            (LOOPBACK_CLIENT, "gzip"),
            (LOOPBACK_CLIENT, "identity"),
        ]
        # Cold sample per encoding: the first request after process start pays
        # index validation / manifest reads, so it is recorded separately and is
        # NOT mixed into the warm repeat statistics below.
        cold = {}
        for addr, encoding in cases:
            cold[f"{addr[0]}:{addr[1]}|{encoding}"] = await one_request(app, addr, endpoint, encoding)
        per_repeat: dict[tuple[str, str], list[dict]] = {}
        for repeat in range(1, args.repeats + 1):
            order = cases if repeat % 2 == 1 else list(reversed(cases))
            for addr, encoding in order:
                sample = await one_request(app, addr, endpoint, encoding)
                sample["repeat"] = repeat
                per_repeat.setdefault((f"{addr[0]}:{addr[1]}", encoding), []).append(sample)
        for (client, encoding), samples in per_repeat.items():
            plain_sample = samples[0]
            cold_sample = cold[f"{client}|{encoding}"]
            summary = {
                "endpoint": endpoint,
                "client": client,
                "accept_encoding": encoding,
                "status": all(s["status"] == 200 for s in samples),
                "content_encoding": plain_sample["content_encoding"],
                "vary": plain_sample["vary"],
                "wire_bytes": sorted({s["wire_bytes"] for s in samples}),
                "decoded_bytes": sorted({s["decoded_bytes"] for s in samples}),
                "cold_sample": {
                    "status": cold_sample["status"],
                    "wire_bytes": cold_sample["wire_bytes"],
                    "decoded_bytes": cold_sample["decoded_bytes"],
                    "content_encoding": cold_sample["content_encoding"],
                    "client_wall_s": cold_sample["client_wall_s"],
                },
                "client_wall_s": agg([s["client_wall_s"] for s in samples], 4),
                "decompress_s": agg([s["decompress_s"] for s in samples], 5),
                "json_parse_s": agg([s["json_parse_s"] for s in samples], 5),
            }
            # Isolated server-side compression cost for the same decoded payload.
            probe = await one_request(app, REMOTE_CLIENT, endpoint, "identity", return_bytes=True)
            summary["compression_cost"] = compression_cost(probe.pop("_plain"),
                                                           repeats=args.compression_repeats)
            for sample in samples:  # samples never carry _plain, kept JSON-serializable
                sample.pop("_plain", None)
            result["measurements"].append(summary)
            print(json.dumps({k: summary[k] for k in
                              ("endpoint", "client", "accept_encoding", "content_encoding", "wire_bytes",
                               "decoded_bytes")}, ensure_ascii=False), flush=True)
            print("   wall", summary["client_wall_s"], flush=True)

    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print(f"wrote {args.out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default=".tool-tmp/b73-data",
                        help="PRIMER_DATA_DIR; must hold the real genome uploads")
    parser.add_argument("--endpoints", nargs="*", default=DEFAULT_ENDPOINTS)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--compression-repeats", type=int, default=5)
    parser.add_argument("--out", default="task-b-gzip-remote.json")
    args = parser.parse_args()
    os.environ["PRIMER_DATA_DIR"] = os.path.abspath(args.data_dir)
    os.environ.setdefault("PRIMER_OPEN_BROWSER", "false")
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
