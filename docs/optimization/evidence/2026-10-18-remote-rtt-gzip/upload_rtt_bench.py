#!/usr/bin/env python3
"""Task A bench: chunked genome upload over a simulated remote link.

Compares a strictly serial chunk POST loop against a bounded 4-worker
concurrent loop, against a real backend (uvicorn) reached through the byte
transparent delay proxy ``rtt_proxy.py``.  Measurement only -- no product code
is imported or modified.

    docs/optimization/evidence/2026-10-18-remote-rtt-gzip/upload_rtt_bench.py \
        --proxy-base http://127.0.0.1:8827 --direct-base http://127.0.0.1:8826

Every run: ``POST /api/v1/uploads`` (init, measured separately) -> N chunk
POSTs (``POST /api/v1/uploads/{upload_id}/chunks?chunk_index=i``) ->
``DELETE /api/v1/uploads/{upload_id}`` (cleanup, measured separately).  The
finalize/index job is deliberately not started: ``/complete`` would dominate the
wall clock with genome parsing/indexing and would measure the server, not the
transport.  Cleanup is therefore DELETE.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

CHUNK_URL = "/api/v1/uploads/{upload_id}/chunks"

# NOTE (environment): httpx 0.28.1 on Python 3.14.8 raises
#   InvalidURL: Invalid port: ':1]'
# from ``httpx.Client()`` with the default ``trust_env=True`` on this host:
# ``Client.__init__`` builds ``URLPattern(None)`` for the "no proxy" entry that
# ``get_environment_proxies()`` returns, and httpx 0.28's own URL parser cannot
# handle the None pattern on 3.14.  ``trust_env=False`` skips that code path and
# is also what we want here (the host has HTTP(S)_PROXY/ALL_PROXY set and the
# measurement must not be routed through a proxy).
CLIENT_KWARGS = {"trust_env": False}


def new_client(**kwargs) -> httpx.Client:
    return httpx.Client(**CLIENT_KWARGS, **kwargs)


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


def payload_bytes(chunk_bytes: int, chunks: int, seed: int) -> list[bytes]:
    """Deterministic incompressible bytes so every run sends identical data."""
    rng = random.Random(seed)
    blob = bytes(rng.getrandbits(8) for _ in range(chunk_bytes))
    return [blob] * chunks


def init_upload(client: httpx.Client, total_bytes: int, filename: str) -> tuple[dict, float]:
    t0 = time.perf_counter()
    resp = client.post("/api/v1/uploads", data={"filename": filename, "file_size": str(total_bytes)})
    elapsed = time.perf_counter() - t0
    resp.raise_for_status()
    return resp.json(), elapsed


def upload_one_chunk(client: httpx.Client, upload_id: str, index: int, data: bytes) -> tuple[int, float, int]:
    t0 = time.perf_counter()
    resp = client.post(
        CHUNK_URL.format(upload_id=upload_id),
        params={"chunk_index": index},
        content=data,
        headers={"Content-Type": "application/octet-stream"},
    )
    elapsed = time.perf_counter() - t0
    return resp.status_code, elapsed, len(data)


def run_mode(client: httpx.Client, upload_id: str, chunks: list[bytes], mode: str) -> dict:
    """Serial or bounded-concurrency chunk phase; returns timings + counters."""
    latencies: list[float] = []
    statuses: dict[int, int] = {}
    bytes_sent = 0
    inflight = 0
    max_inflight = 0
    lock = threading.Lock()

    t0 = time.perf_counter()
    if mode == "serial":
        for index, data in enumerate(chunks):
            status, elapsed, size = upload_one_chunk(client, upload_id, index, data)
            with lock:
                latencies.append(elapsed)
                statuses[status] = statuses.get(status, 0) + 1
                bytes_sent += size
    else:
        workers = int(mode.replace("concurrent", ""))

        def worker(queue: list[int]) -> None:
            nonlocal inflight, max_inflight, bytes_sent
            local = new_client(base_url=client.base_url, timeout=client.timeout)
            try:
                while queue:
                    with lock:
                        index = queue.pop(0)
                        inflight += 1
                        max_inflight = max(max_inflight, inflight)
                    try:
                        status, elapsed, size = upload_one_chunk(local, upload_id, index, chunks[index])
                    except Exception:
                        status, elapsed, size = -1, time.perf_counter() - t0, 0
                    with lock:
                        inflight -= 1
                        latencies.append(elapsed)
                        statuses[status] = statuses.get(status, 0) + 1
                        bytes_sent += size
            finally:
                local.close()

        queue = list(range(len(chunks)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(worker, queue) for _ in range(workers)]
            for future in futures:
                future.result()
    wall = time.perf_counter() - t0

    ok = sum(count for status, count in statuses.items() if 200 <= status < 300)
    return {
        "mode": mode,
        "chunks": len(chunks),
        "wall_s": round(wall, 4),
        "ok_chunks": ok,
        "failed_chunks": len(chunks) - ok,
        "status_counts": {str(k): v for k, v in sorted(statuses.items())},
        "bytes_sent": bytes_sent,
        "throughput_MBps": round(bytes_sent / wall / 1e6, 3) if wall else None,
        "max_inflight": max_inflight,
        "chunk_latency_s": {
            "p50": round(pct(latencies, 50) or 0, 4),
            "p95": round(pct(latencies, 95) or 0, 4),
            "min": round(min(latencies), 4) if latencies else None,
            "max": round(max(latencies), 4) if latencies else None,
        },
    }


def cleanup(client: httpx.Client, upload_id: str) -> tuple[bool, float]:
    t0 = time.perf_counter()
    try:
        resp = client.delete(f"/api/v1/uploads/{upload_id}")
        return resp.status_code == 200, time.perf_counter() - t0
    except Exception:
        return False, time.perf_counter() - t0


def probe_rtt(client: httpx.Client, n: int) -> dict:
    """Keep-alive small-request latency: models one request/response RTT."""
    client.get("/api/v1/health")  # warm the pooled connection
    samples = []
    for _ in range(n):
        t0 = time.perf_counter()
        resp = client.get("/api/v1/health")
        samples.append(time.perf_counter() - t0)
        if resp.status_code != 200:
            raise RuntimeError(f"health probe returned {resp.status_code}")
    return {
        "requests": n,
        "p50_s": round(pct(samples, 50) or 0, 5),
        "p95_s": round(pct(samples, 95) or 0, 5),
        "min_s": round(min(samples), 5),
        "max_s": round(max(samples), 5),
        "mean_s": round(statistics.fmean(samples), 5),
    }


def bench_link(base: str, label: str, chunk_bytes: int, chunks: int, repeats: int, modes: list[str], seed: int, probe_n: int) -> dict:
    limit = httpx.Limits(max_connections=16, max_keepalive_connections=16)
    out: dict = {"label": label, "base": base, "chunk_bytes": chunk_bytes, "chunks": chunks,
                 "repeats": repeats, "modes": modes, "runs": []}
    with new_client(base_url=base, timeout=120.0, limits=limit) as client:
        out["rtt_probe"] = probe_rtt(client, probe_n)
        payloads = payload_bytes(chunk_bytes, chunks, seed)
        total = chunk_bytes * chunks
        for repeat in range(1, repeats + 1):
            order = modes if repeat % 2 == 1 else list(reversed(modes))  # alternate to cancel drift
            for mode in order:
                init, init_s = init_upload(client, total, f"rtt_bench_{label}_{mode}.fasta")
                upload_id = init["upload_id"]
                result = run_mode(client, upload_id, payloads, mode)
                deleted, delete_s = cleanup(client, upload_id)
                result.update({
                    "repeat": repeat,
                    "upload_id": upload_id,
                    "negotiated_chunk_size": init.get("chunk_size"),
                    "init_s": round(init_s, 4),
                    "cleanup_deleted": deleted,
                    "cleanup_s": round(delete_s, 4),
                })
                out["runs"].append(result)
                print(f"[{label}] repeat={repeat} {mode}: wall={result['wall_s']}s "
                      f"ok={result['ok_chunks']}/{chunks} inflight_max={result['max_inflight']}", flush=True)
    return out


def summarize(link: dict) -> dict:
    summary = {}
    for mode in link["modes"]:
        walls = [r["wall_s"] for r in link["runs"] if r["mode"] == mode]
        ok = sum(r["ok_chunks"] for r in link["runs"] if r["mode"] == mode)
        fail = sum(r["failed_chunks"] for r in link["runs"] if r["mode"] == mode)
        summary[mode] = {
            "n": len(walls),
            "wall_s_values": walls,
            "wall_s_p50": round(pct(walls, 50) or 0, 4),
            "wall_s_min": min(walls) if walls else None,
            "wall_s_max": max(walls) if walls else None,
            "ok_chunks": ok,
            "failed_chunks": fail,
        }
    if len(link["modes"]) == 2:
        serial = summary[link["modes"][0]]["wall_s_p50"]
        conc = summary[link["modes"][1]]["wall_s_p50"]
        summary["speedup_p50"] = round(serial / conc, 3) if conc else None
        summary["serial_mode"] = link["modes"][0]
        summary["concurrent_mode"] = link["modes"][1]
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proxy-base", default="http://127.0.0.1:8827")
    parser.add_argument("--direct-base", default="http://127.0.0.1:8826")
    parser.add_argument("--shapes", default="262144x12,1048576x8",
                        help="comma separated <chunk_bytes>x<chunks> payload shapes")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--modes", default="serial,concurrent4")
    parser.add_argument("--seed", type=int, default=20261018)
    parser.add_argument("--probe-requests", type=int, default=12)
    parser.add_argument("--out", default="task-a-upload-rtt.json")
    args = parser.parse_args()

    modes = [m for m in args.modes.split(",") if m]
    shapes = []
    for shape in args.shapes.split(","):
        chunk_bytes, _, chunks = shape.partition("x")
        shapes.append((int(chunk_bytes), int(chunks)))

    result = {
        "schema": "primer3-remote-rtt-upload-bench/1",
        "date": "2026-10-18",
        "baseline_commit": "573ed9c",
        "method": {
            "backend": "real uvicorn backend, PRIMER_DATA_DIR=.tool-tmp/rtt-data, 127.0.0.1:8826",
            "proxy": "rtt_proxy.py, 127.0.0.1:8827 -> 8826, await asyncio.sleep(0.025) per direction "
                     "after every 64 KiB read (modelled RTT ~50 ms per request/response)",
            "chunk_endpoint": "POST /api/v1/uploads/{upload_id}/chunks?chunk_index=i (raw body)",
            "init_endpoint": "POST /api/v1/uploads (form: filename, file_size)",
            "cleanup": "DELETE /api/v1/uploads/{upload_id} (no /complete: genome finalize+index would "
                       "measure the server, not the transport)",
            "payload": "deterministic pseudo-random (incompressible) bytes, identical for every run",
            "client": "httpx 0.28.1 keep-alive, Limits(max_connections=16)",
            "mode_serial": "for each chunk: POST, wait for the response, then the next chunk",
            "mode_concurrent4": "4 worker threads pull the next chunk index from one shared queue "
                                "(mirrors frontend GENOME_UPLOAD_CONCURRENCY=4)",
            "alternation": "run order alternates between repeats to cancel warm-up drift",
        },
        "links": [],
    }

    for label, base in (("proxy50ms", args.proxy_base), ("direct_loopback", args.direct_base)):
        for chunk_bytes, chunks in shapes:
            link = bench_link(base, f"{label}-{chunk_bytes}x{chunks}", chunk_bytes, chunks,
                              args.repeats, modes, args.seed, args.probe_requests)
            link["summary"] = summarize(link)
            result["links"].append(link)
            print(json.dumps(link["summary"], indent=2), flush=True)

    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
