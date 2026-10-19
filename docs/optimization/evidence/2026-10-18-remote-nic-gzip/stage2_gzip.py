#!/usr/bin/env python3
"""Stage 2 - the real gzip path, over real sockets, against the real B73 store.

Every request in this stage crosses a **real TCP socket** to a **real running
backend** that serves the **real** three-genome store (Zm-B73-REFERENCE-NAM-5.0
7.0 GB, NtaSR1v1.0 6.5 GB, Gmax_880_v6.0 2.3 GB).

The four cells per endpoint:

  loopback + Accept-Encoding: gzip   -> must NOT be compressed
                                        (_RemoteOnlyGZipMiddleware exempts
                                         127.0.0.1)
  nic      + Accept-Encoding: gzip   -> must BE compressed,
                                        Vary: Accept-Encoding, Origin
  nic      + Accept-Encoding: identity -> uncompressed reference bytes
  loopback + Accept-Encoding: identity -> loopback control wall clock

Reported per cell: wire bytes (body bytes actually transferred), the server's
own ``X-Response-Time`` header (seconds), client wall clock (n>=5, P50/P95),
client-side decompress + JSON parse time, and an isolated
``zlib.compress(level=9)`` CPU reference on the very same payload.

Writes ``raw/stage2-gzip.json``.
"""

from __future__ import annotations

import gzip
import json
import sys
import time
import zlib
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx
from bench_common import (  # noqa: E402
    REPO_ROOT,
    RealBackend,
    dataset_fingerprint,
    host_info,
    pick_nic_ip,
    port_is_free,
    stats,
    tool_versions,
    wait_for_health,
    write_raw,
)

DATA_DIR = REPO_ROOT / ".tool-tmp/real-check/data"
PORT = 8832
REPEATS = 5
ZLIB_REPEATS = 5

B73_GENOME_ID = "52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11"
B73_EXPECTED_NAME = "mazie_b73_v5_gnome"


def build_endpoints(gid: str) -> list[dict[str, Any]]:
    return [
        {
            "name": "genomes",
            "label": "GET /api/v1/genomes",
            "path": "/api/v1/genomes",
        },
        {
            "name": "summary",
            "label": "GET /api/v1/genomes?view=summary",
            "path": "/api/v1/genomes?view=summary",
        },
        {
            "name": "features",
            "label": f"GET /api/v1/genomes/{gid[:12]}…/features?limit=500",
            "path": f"/api/v1/genomes/{gid}/features?limit=500",
        },
        {
            "name": "region",
            "label": f"GET /api/v1/genomes/{gid[:12]}…/region?seqid=chr1&position=1000000"
            "&upstream=1000000&downstream=1000000",
            "path": (
                f"/api/v1/genomes/{gid}/region"
                "?seqid=chr1&position=1000000&upstream=1000000&downstream=1000000"
            ),
        },
    ]


def collect(client: httpx.Client, url: str, accept_encoding: str, keep_body: bool = False) -> dict[str, Any]:
    """Like :func:`one_request` but also keeps the raw bytes for CPU reference."""
    started = time.perf_counter()
    with client.stream("GET", url, headers={"Accept-Encoding": accept_encoding}) as response:
        headers_at = time.perf_counter()
        parts: list[bytes] = []
        wire = 0
        for chunk in response.iter_raw():
            wire += len(chunk)
            if keep_body:
                parts.append(chunk)
        finished = time.perf_counter()
        headers = dict(response.headers)
        status = response.status_code
    record = {
        "status": status,
        "wire_bytes": wire,
        "content_encoding": headers.get("content-encoding"),
        "content_length": headers.get("content-length"),
        "transfer_encoding": headers.get("transfer-encoding"),
        "vary": headers.get("vary"),
        "x_response_time_s": headers.get("x-response-time"),
        "ttfb_ms": round((headers_at - started) * 1000.0, 4),
        "wall_ms": round((finished - started) * 1000.0, 4),
    }
    if keep_body:
        record["_raw"] = b"".join(parts)
    else:
        record["_raw"] = None
    return record


def decode_and_parse(raw: bytes, compressed: bool) -> tuple[bytes, dict[str, Any]]:
    """Client-side gunzip + JSON parse, timed separately."""
    out: dict[str, Any] = {}
    if compressed:
        t0 = time.perf_counter()
        body = gzip.decompress(raw)
        out["decompress_ms"] = round((time.perf_counter() - t0) * 1000.0, 4)
    else:
        body = raw
        out["decompress_ms"] = 0.0
    t0 = time.perf_counter()
    parsed = json.loads(body)
    out["json_parse_ms"] = round((time.perf_counter() - t0) * 1000.0, 4)
    out["decoded_bytes"] = len(body)
    out["json_ok"] = True
    out["json_type"] = type(parsed).__name__
    return body, out


def zlib_reference(body: bytes, n: int = ZLIB_REPEATS) -> dict[str, Any]:
    """Isolated compression CPU reference for the same payload (level 9)."""
    samples: list[float] = []
    out_len = 0
    for _ in range(n):
        t0 = time.perf_counter()
        blob = zlib.compress(body, 9)
        samples.append((time.perf_counter() - t0) * 1000.0)
        out_len = len(blob)
    return {
        "level": 9,
        "n": n,
        "input_bytes": len(body),
        "output_bytes": out_len,
        "ms": stats(samples),
    }


def main() -> int:
    nic_ip, nic_iface = pick_nic_ip()
    endpoints = build_endpoints(B73_GENOME_ID)

    result: dict[str, Any] = {
        "stage": "stage2-gzip",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "host": host_info(),
        "versions": tool_versions(),
        "dataset": dataset_fingerprint(DATA_DIR),
        "setup": {
            "backend": ".venv/bin/python -m primer3.web --no-browser --host 0.0.0.0 --port 8832",
            "data_dir": str(DATA_DIR),
            "nic_ip": nic_ip,
            "nic_iface": nic_iface,
            "repeats": REPEATS,
            "zlib_repeats": ZLIB_REPEATS,
            "note": (
                "The backend binds 0.0.0.0 so the SAME server process is reachable "
                "on 127.0.0.1 (client seen as loopback -> gzip exempt) and on the "
                "LAN address (client seen as 10.133.20.92 -> gzip applied).  "
                "Binding only the LAN address leaves no 127.0.0.1 listener, which "
                "would make the loopback control impossible on the same port."
            ),
        },
    }

    backend = RealBackend(DATA_DIR, port=PORT, host="0.0.0.0")
    backend.start()
    try:
        health = wait_for_health("127.0.0.1", PORT, timeout=120)
        result["health"] = health
        if not health.get("ok"):
            result["fatal"] = "health check failed"
            write_raw("stage2-gzip.json", result)
            return 1

        # confirm the store really is the 3-genome library
        with httpx.Client(trust_env=False, timeout=120) as client:
            catalogue = client.get(f"http://127.0.0.1:{PORT}/api/v1/genomes").json()
        result["store"] = {
            "total": catalogue.get("total"),
            "genomes": [
                {"genome_id": g.get("genome_id"), "name": g.get("name"), "file_size": g.get("file_size")}
                for g in catalogue.get("genomes", [])
            ],
        }

        for endpoint in endpoints:
            url_loop = f"http://127.0.0.1:{PORT}{endpoint['path']}"
            url_nic = f"http://{nic_ip}:{PORT}{endpoint['path']}"
            cells: list[dict[str, Any]] = []
            for base, url, peer in (
                ("loopback", url_loop, "127.0.0.1"),
                ("nic", url_nic, nic_ip),
            ):
                for encoding in ("gzip", "identity"):
                    cells.append(
                        {
                            "endpoint": endpoint["name"],
                            "label": endpoint["label"],
                            "client": base,
                            "peer_ip": peer,
                            "accept_encoding": encoding,
                            "url": url,
                        }
                    )

            # per-endpoint measurement loop, alternating the cell order between
            # repeats so a warm-up drift cannot systematically favour one cell.
            per_cell: dict[tuple[str, str], dict[str, Any]] = {}
            order = list(cells)
            # One keep-alive client per peer address (loopback vs LAN).  A fresh
            # client per request would fold a TCP handshake into every sample.
            clients = {
                "loopback": httpx.Client(trust_env=False, timeout=900),
                "nic": httpx.Client(trust_env=False, timeout=900),
            }
            try:
                for repeat in range(REPEATS + 1):  # repeat 0 == warm-up, discarded
                    run_order = order if repeat % 2 == 0 else list(reversed(order))
                    for cell in run_order:
                        key = (cell["client"], cell["accept_encoding"])
                        bucket = per_cell.setdefault(
                            key,
                            {
                                "client": cell["client"],
                                "peer_ip": cell["peer_ip"],
                                "accept_encoding": cell["accept_encoding"],
                                "url": cell["url"],
                                "warmup": None,
                                "wall_ms": [],
                                "ttfb_ms": [],
                                "x_response_time_s": [],
                                "wire_bytes": [],
                                "content_encoding": [],
                                "vary": [],
                                "status": [],
                                "decompress_ms": [],
                                "json_parse_ms": [],
                                "decoded_bytes": [],
                                "zlib_ref": None,
                            },
                        )
                        record = collect(
                            clients[cell["client"]],
                            cell["url"],
                            cell["accept_encoding"],
                            keep_body=(repeat == REPEATS),  # keep body on the last repeat
                        )
                        raw = record.pop("_raw")
                        compressed = (record["content_encoding"] == "gzip")
                        if raw is not None:
                            body, timings = decode_and_parse(raw, compressed)
                            record.update(timings)
                            bucket["zlib_ref"] = zlib_reference(body)
                        if repeat == 0:
                            bucket["warmup"] = record
                            continue
                        bucket["wall_ms"].append(record["wall_ms"])
                        bucket["ttfb_ms"].append(record["ttfb_ms"])
                        bucket["wire_bytes"].append(record["wire_bytes"])
                        bucket["status"].append(record["status"])
                        bucket["content_encoding"].append(record["content_encoding"])
                        bucket["vary"].append(record["vary"])
                        if record["x_response_time_s"] is not None:
                            bucket["x_response_time_s"].append(float(record["x_response_time_s"]))
                        if "decompress_ms" in record:
                            bucket["decompress_ms"].append(record["decompress_ms"])
                            bucket["json_parse_ms"].append(record["json_parse_ms"])
                            bucket["decoded_bytes"].append(record["decoded_bytes"])
            finally:
                for client in clients.values():
                    client.close()

            # assertions + summary for this endpoint
            for (client_kind, encoding), bucket in per_cell.items():
                encs = [e for e in bucket["content_encoding"] if e is not None]
                bucket["compressed"] = bool(encs)
                bucket["wire_bytes_unique"] = sorted(set(bucket["wire_bytes"]))
                bucket["vary_unique"] = sorted({v for v in bucket["vary"] if v})
                bucket["wall_ms_stats"] = stats(bucket["wall_ms"])
                bucket["ttfb_ms_stats"] = stats(bucket["ttfb_ms"])
                bucket["decompress_ms_stats"] = stats(bucket["decompress_ms"])
                bucket["json_parse_ms_stats"] = stats(bucket["json_parse_ms"])
                bucket["x_response_time_s_stats"] = stats(bucket["x_response_time_s"])
                bucket["status_counts"] = {str(s): bucket["status"].count(s) for s in set(bucket["status"])}

            lb_gzip = per_cell.get(("loopback", "gzip"), {})
            nic_gzip = per_cell.get(("nic", "gzip"), {})
            nic_identity = per_cell.get(("nic", "identity"), {})
            checks = {
                "loopback_gzip_NOT_compressed": {
                    "ok": lb_gzip.get("compressed") is False,
                    "observed_content_encoding": lb_gzip.get("content_encoding"),
                    "wire_bytes": lb_gzip.get("wire_bytes_unique"),
                },
                "nic_gzip_IS_compressed": {
                    "ok": nic_gzip.get("compressed") is True,
                    "observed_content_encoding": nic_gzip.get("content_encoding"),
                    "wire_bytes": nic_gzip.get("wire_bytes_unique"),
                },
                "nic_gzip_vary_correct": {
                    "ok": "accept-encoding" in (nic_gzip.get("vary_unique") or [""])[0].lower()
                    and "origin" in (nic_gzip.get("vary_unique") or [""])[0].lower(),
                    "observed_vary": nic_gzip.get("vary_unique"),
                },
                "identity_not_compressed": {
                    "ok": nic_identity.get("compressed") is False,
                    "observed_content_encoding": nic_identity.get("content_encoding"),
                },
                "wire_bytes_identical_identity_loopback_and_nic": {
                    "ok": set(lb_gzip.get("wire_bytes_unique") or [])
                    == set(nic_identity.get("wire_bytes_unique") or []),
                    "loopback_bytes": lb_gzip.get("wire_bytes_unique"),
                    "nic_identity_bytes": nic_identity.get("wire_bytes_unique"),
                },
            }
            compression_ratio = None
            if nic_identity.get("wire_bytes_unique") and nic_gzip.get("wire_bytes_unique"):
                id_bytes = nic_identity["wire_bytes_unique"][0]
                gz_bytes = nic_gzip["wire_bytes_unique"][0]
                compression_ratio = {
                    "identity_bytes": id_bytes,
                    "gzip_bytes": gz_bytes,
                    "ratio": round(id_bytes / gz_bytes, 3) if gz_bytes else None,
                    "bytes_saved": id_bytes - gz_bytes,
                }
            result.setdefault("endpoints", {})[endpoint["name"]] = {
                "label": endpoint["label"],
                "path": endpoint["path"],
                "cells": {f"{k[0]}|{k[1]}": v for k, v in per_cell.items()},
                "assertions": checks,
                "all_assertions_ok": all(c["ok"] for c in checks.values()),
                "compression": compression_ratio,
            }
            print(
                f"[stage2] {endpoint['name']:9s} "
                f"lb_gzip_compressed={lb_gzip.get('compressed')} "
                f"nic_gzip_compressed={nic_gzip.get('compressed')} "
                f"ratio={compression_ratio['ratio'] if compression_ratio else None} "
                f"assertions_ok={result['endpoints'][endpoint['name']]['all_assertions_ok']}"
            )
    finally:
        backend.stop()

    result["port_residue"] = {
        "port_8832_loopback_listening": not port_is_free(PORT, "127.0.0.1"),
        "port_8832_lan_listening": not port_is_free(PORT, nic_ip),
    }
    write_raw("stage2-gzip.json", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
