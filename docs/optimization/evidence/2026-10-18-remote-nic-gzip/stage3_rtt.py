#!/usr/bin/env python3
"""Stage 3 - where does the gzip transfer saving start to beat the compression CPU?

Everything here crosses **real sockets**: client -> RTT-injecting proxy (on the
host LAN address) -> real backend (on the host LAN address, so the backend
sees a non-loopback peer and actually applies gzip).

Two link models are measured, because "RTT" alone cannot answer the question:

``chunk``   the payload is delivered in 64 KiB segments, each costing one-way
            delay ``D``.  Effective bandwidth ``B = 64 KiB / D``; transfer time
            of B bytes is ``ceil(B / 64 KiB) * D``.  This is the model the
            previous round used (with a non-deterministic chunk count).

``latency`` only the first byte of the request and of the response is delayed
            by ``D``; the body streams at full speed.  A pure-latency link
            with effectively unlimited bandwidth.

For each (model, delay, endpoint, encoding) the script records the end-to-end
client wall clock, the wire bytes and the response headers.

The **crossover** is *measured*, not derived: the wall-clock difference
``gzip - identity`` is computed at every delay level, and the level where its
sign flips is bracketed and then refined with extra measured levels.

Writes ``raw/stage3-rtt.json``.
"""

from __future__ import annotations

import json
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx
from bench_common import (  # noqa: E402
    EVIDENCE_DIR,
    REPO_ROOT,
    RealBackend,
    clean_env,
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
BACKEND_PORT = 8842
PROXY_PORT = 8841
B73 = "52f0663221e46f562eb0923c6dfa1bb43537abb7f13e0f637b5def2571de2c11"
PYTHON = str(REPO_ROOT / ".venv/bin/python")

ENDPOINTS = {
    "region": f"/api/v1/genomes/{B73}/region?seqid=chr1&position=1000000"
    "&upstream=1000000&downstream=1000000",
    "features": f"/api/v1/genomes/{B73}/features?limit=500",
}
# region is the 2 MB DNA payload; features costs ~15 s of server-side scan per
# request, so it gets fewer repeats.
REPEATS = {"region": 5, "features": 3}

CHUNK_MODE_DELAYS_MS = [20, 60, 120]      # -> nominal RTT 40 / 120 / 240 ms
LATENCY_MODE_DELAYS_MS = [20, 60]         # -> nominal RTT 40 / 120 ms
REFINEMENT_LEVELS = 2                     # extra measured levels inside the bracket


class Proxy:
    """Manage one rtt_proxy_real.py child process."""

    def __init__(self, listen_host: str, target_host: str, target_port: int, port: int,
                 delay_ms: float, mode: str, stats_path: Path) -> None:
        self.listen_host = listen_host
        self.target_host = target_host
        self.target_port = target_port
        self.port = port
        self.delay_ms = delay_ms
        self.mode = mode
        self.stats_path = stats_path
        self.proc: subprocess.Popen | None = None

    def start(self) -> None:
        self.stats_path.parent.mkdir(parents=True, exist_ok=True)
        if self.stats_path.exists():
            self.stats_path.unlink()
        self.proc = subprocess.Popen(
            [
                PYTHON,
                str(EVIDENCE_DIR / "rtt_proxy_real.py"),
                "--listen-host", self.listen_host,
                "--listen-port", str(self.port),
                "--target-host", self.target_host,
                "--target-port", str(self.target_port),
                "--delay", str(self.delay_ms / 1000.0),
                "--mode", self.mode,
                "--stats-path", str(self.stats_path),
            ],
            cwd=str(REPO_ROOT),
            env=clean_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        # wait for the listener
        for _ in range(100):
            if not port_is_free(self.port, self.listen_host):
                return
            time.sleep(0.1)
        raise RuntimeError("proxy did not start")

    def stop(self) -> dict[str, Any]:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        if self.stats_path.exists():
            try:
                return json.loads(self.stats_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return {}
        return {}

    def __enter__(self) -> Proxy:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()


def measure_via_proxy(base_url: str, path: str, encoding: str, n: int) -> dict[str, Any]:
    """n end-to-end requests through the proxy; each on a fresh connection.

    ``Connection: close`` is required: the latency model delays the *first*
    byte of a connection, so a keep-alive connection would only pay the delay
    once.  It also makes the chunk model's segmentation deterministic.
    """
    walls: list[float] = []
    ttfbs: list[float] = []
    wires: list[int] = []
    encs: list[Any] = []
    xrt: list[float] = []
    statuses: list[int] = []
    headers_out: dict[str, Any] = {}
    with httpx.Client(trust_env=False, timeout=900) as client:
        for _ in range(n):
            started = time.perf_counter()
            with client.stream(
                "GET",
                base_url + path,
                headers={"Accept-Encoding": encoding, "Connection": "close"},
            ) as response:
                head_at = time.perf_counter()
                wire = 0
                for chunk in response.iter_raw():
                    wire += len(chunk)
                finished = time.perf_counter()
                headers_out = dict(response.headers)
                statuses.append(response.status_code)
            ttfbs.append((head_at - started) * 1000.0)
            walls.append((finished - started) * 1000.0)
            wires.append(wire)
            encs.append(headers_out.get("content-encoding"))
            if headers_out.get("x-response-time") is not None:
                xrt.append(float(headers_out["x-response-time"]))
    return {
        "n": n,
        "wall_ms": stats(walls),
        "ttfb_ms": stats(ttfbs),
        "wire_bytes": sorted(set(wires)),
        "content_encoding": encs,
        "x_response_time_s": stats(xrt),
        "status": statuses,
        "vary": headers_out.get("vary"),
    }


def measure_proxy_rtt(base_url: str, n: int = 20) -> dict[str, Any]:
    """Measured RTT of the proxy itself (health endpoint, small response)."""
    walls: list[float] = []
    with httpx.Client(trust_env=False, timeout=60) as client:
        for _ in range(n):
            started = time.perf_counter()
            response = client.get(
                base_url + "/api/v1/health",
                headers={"Accept-Encoding": "identity", "Connection": "close"},
            )
            walls.append((time.perf_counter() - started) * 1000.0)
            response.raise_for_status()
    return stats(walls)


def run_level(
    model: str,
    delay_ms: float,
    nic_ip: str,
    endpoints: list[str],
    repeats: dict[str, int],
) -> dict[str, Any]:
    """Start the proxy at one delay level and measure everything through it."""
    base_url = f"http://{nic_ip}:{PROXY_PORT}"
    stats_path = EVIDENCE_DIR / "raw" / f"proxy-stats-{model}-{int(delay_ms)}.json"
    proxy = Proxy(nic_ip, nic_ip, BACKEND_PORT, PROXY_PORT, delay_ms, model, stats_path)
    proxy.start()
    try:
        time.sleep(0.5)
        level: dict[str, Any] = {
            "model": model,
            "delay_ms_one_way": delay_ms,
            "nominal_rtt_ms": delay_ms * 2,
            "effective_bandwidth_Mbit_s": (
                round((65536 * 8) / (delay_ms / 1000.0) / 1e6, 4) if model == "chunk" and delay_ms else None
            ),
            "measured_proxy_rtt_ms": measure_proxy_rtt(base_url, n=20),
            "endpoints": {},
        }
        for name in endpoints:
            path = ENDPOINTS[name]
            entry: dict[str, Any] = {}
            for encoding in ("gzip", "identity"):
                entry[encoding] = measure_via_proxy(base_url, path, encoding, repeats[name])
            gz = entry["gzip"]["wall_ms"]
            idt = entry["identity"]["wall_ms"]
            entry["delta_gzip_minus_identity_ms"] = round(gz["p50"] - idt["p50"], 3)
            entry["gzip_wins"] = entry["delta_gzip_minus_identity_ms"] < 0
            level["endpoints"][name] = entry
    finally:
        proxy_stats = proxy.stop()
    level["proxy_stats"] = proxy_stats
    return level


def crossover(levels: list[dict[str, Any]], endpoint: str) -> dict[str, Any]:
    """Bracket + interpolate the delay at which gzip starts winning."""
    points = [
        {
            "delay_ms": lv["delay_ms_one_way"],
            "measured_rtt_ms": lv["measured_proxy_rtt_ms"]["p50"],
            "delta_ms": lv["endpoints"][endpoint]["delta_gzip_minus_identity_ms"],
            "gzip_wins": lv["endpoints"][endpoint]["gzip_wins"],
        }
        for lv in levels
        if endpoint in lv.get("endpoints", {})
    ]
    points.sort(key=lambda p: p["delay_ms"])
    bracket = None
    for left, right in zip(points, points[1:]):
        if left["gzip_wins"] != right["gzip_wins"]:
            bracket = (left, right)
            break
    if bracket is None:
        return {
            "points": points,
            "bracket": None,
            "crossover_found": False,
            "reason": (
                "gzip wins at every measured level"
                if points and points[-1]["gzip_wins"]
                else "gzip loses at every measured level"
            ),
        }
    left, right = bracket
    span = left["delta_ms"] - right["delta_ms"]
    frac = (left["delta_ms"] / span) if span else 0.0
    delay_star = left["delay_ms"] + frac * (right["delay_ms"] - left["delay_ms"])
    rtt_star = left["measured_rtt_ms"] + frac * (right["measured_rtt_ms"] - left["measured_rtt_ms"])
    return {
        "points": points,
        "bracket": [left["delay_ms"], right["delay_ms"]],
        "crossover_found": True,
        "crossover_delay_ms_one_way": round(delay_star, 3),
        "crossover_measured_rtt_ms": round(rtt_star, 3),
        "crossover_effective_bandwidth_Mbit_s": (
            round((65536 * 8) / (delay_star / 1000.0) / 1e6, 4) if delay_star else None
        ),
        "interpolation": "linear between the two bracketing measured levels",
    }


def main() -> int:
    nic_ip, nic_iface = pick_nic_ip()
    result: dict[str, Any] = {
        "stage": "stage3-rtt",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "host": host_info(),
        "versions": tool_versions(),
        "dataset": dataset_fingerprint(DATA_DIR),
        "setup": {
            "backend_port": BACKEND_PORT,
            "proxy_port": PROXY_PORT,
            "nic_ip": nic_ip,
            "nic_iface": nic_iface,
            "path": "client -> proxy(LAN) -> backend(LAN); the backend therefore "
                    "sees a non-loopback peer and really applies gzip",
            "connection": "one fresh TCP connection per request (Connection: close)",
            "repeats": REPEATS,
            "honesty": [
                "The delay is an application-layer asyncio.sleep injection; it is NOT tc/netem.",
                "No packet loss, no reordering, no jitter, no congestion control, "
                "no TCP slow start, no TLS, no bandwidth shaping other than the "
                "explicit chunk model.",
                "Client and server are on the SAME host, so the measured RTT is a "
                "loopback RTT plus the injected delay - it is not a WAN RTT.",
            ],
        },
    }

    backend = RealBackend(DATA_DIR, port=BACKEND_PORT, host="0.0.0.0")
    backend.start()
    try:
        health = wait_for_health("127.0.0.1", BACKEND_PORT, timeout=180)
        result["health"] = health
        if not health.get("ok"):
            result["fatal"] = "health check failed"
            write_raw("stage3-rtt.json", result)
            return 1

        # direct (no proxy) reference for the two endpoints
        direct: dict[str, Any] = {}
        for name in ENDPOINTS:
            entry: dict[str, Any] = {}
            for encoding in ("gzip", "identity"):
                entry[encoding] = measure_via_proxy(
                    f"http://{nic_ip}:{BACKEND_PORT}", ENDPOINTS[name], encoding, REPEATS[name]
                )
            entry["delta_gzip_minus_identity_ms"] = round(
                entry["gzip"]["wall_ms"]["p50"] - entry["identity"]["wall_ms"]["p50"], 3
            )
            direct[name] = entry
        result["direct_no_proxy"] = direct

        # ---- chunk model: 3 levels, then refine inside the bracket ----------
        chunk_levels: list[dict[str, Any]] = []
        for delay in CHUNK_MODE_DELAYS_MS:
            print(f"[stage3] chunk model delay={delay}ms ...", flush=True)
            try:
                level = run_level("chunk", delay, nic_ip, ["region", "features"], REPEATS)
            except Exception as exc:  # noqa: BLE001 - a failed level must not discard the others
                print(f"    level failed: {type(exc).__name__}: {exc}", flush=True)
                chunk_levels.append({"delay_ms": delay, "failed": f"{type(exc).__name__}: {exc}"})
                result["chunk_model_levels"] = chunk_levels
                write_raw("stage3-rtt.json", result)
                continue
            chunk_levels.append(level)
            result["chunk_model_levels"] = chunk_levels
            write_raw("stage3-rtt.json", result)
            print(
                f"    region delta={level['endpoints']['region']['delta_gzip_minus_identity_ms']} ms "
                f"gzip_wins={level['endpoints']['region']['gzip_wins']} "
                f"measured_rtt={level['measured_proxy_rtt_ms']['p50']} ms",
                flush=True,
            )
        result["chunk_model_levels"] = chunk_levels
        cross_region = crossover(chunk_levels, "region")
        result["crossover_chunk_model_region"] = cross_region

        if cross_region["crossover_found"]:
            lo, hi = cross_region["bracket"]
            span = hi - lo
            refine = [round(lo + span * (i + 1) / (REFINEMENT_LEVELS + 1), 3)
                      for i in range(REFINEMENT_LEVELS)]
            for delay in refine:
                print(f"[stage3] chunk model refinement delay={delay}ms ...", flush=True)
                try:
                    level = run_level("chunk", delay, nic_ip, ["region"], REPEATS)
                except Exception as exc:  # noqa: BLE001
                    print(f"    refinement level failed: {type(exc).__name__}: {exc}", flush=True)
                    continue
                chunk_levels.append(level)
                result["chunk_model_levels"] = chunk_levels
                write_raw("stage3-rtt.json", result)
                print(
                    f"    region delta={level['endpoints']['region']['delta_gzip_minus_identity_ms']} ms "
                    f"gzip_wins={level['endpoints']['region']['gzip_wins']}",
                    flush=True,
                )
            result["chunk_model_refinement_levels"] = refine
            result["crossover_chunk_model_region"] = crossover(chunk_levels, "region")
        result["crossover_chunk_model_features"] = crossover(chunk_levels, "features")

        # ---- latency model: pure latency, no bandwidth limit -----------------
        latency_levels: list[dict[str, Any]] = []
        for delay in LATENCY_MODE_DELAYS_MS:
            print(f"[stage3] latency model delay={delay}ms ...", flush=True)
            try:
                level = run_level("latency", delay, nic_ip, ["region"], REPEATS)
            except Exception as exc:  # noqa: BLE001
                print(f"    latency level failed: {type(exc).__name__}: {exc}", flush=True)
                latency_levels.append({"delay_ms": delay, "failed": f"{type(exc).__name__}: {exc}"})
                result["latency_model_levels"] = latency_levels
                write_raw("stage3-rtt.json", result)
                continue
            latency_levels.append(level)
            result["latency_model_levels"] = latency_levels
            write_raw("stage3-rtt.json", result)
            print(
                f"    region delta={level['endpoints']['region']['delta_gzip_minus_identity_ms']} ms "
                f"gzip_wins={level['endpoints']['region']['gzip_wins']} "
                f"measured_rtt={level['measured_proxy_rtt_ms']['p50']} ms",
                flush=True,
            )
        result["latency_model_levels"] = latency_levels
        result["crossover_latency_model_region"] = crossover(latency_levels, "region")
    finally:
        backend.stop()

    result["port_residue"] = {
        "backend_8842_listening": not port_is_free(BACKEND_PORT, "127.0.0.1"),
        "proxy_8841_listening": not port_is_free(PROXY_PORT, "127.0.0.1"),
        "proxy_8841_lan_listening": not port_is_free(PROXY_PORT, nic_ip),
    }
    write_raw("stage3-rtt.json", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
