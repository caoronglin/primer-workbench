#!/usr/bin/env python3
"""Stage 1 - is a real (non-loopback) network path available on this host?

Answers, with measurements, three questions:

1.  Which non-loopback IPv4 addresses does the host have, and can a socket
    actually bind to each of them?
2.  Can the *real* Primer3 backend be bound to a host LAN address and answer
    ``GET /api/v1/health`` with HTTP 200 over that address?
3.  What is the measured RTT to loopback vs to the LAN address (n >= 20,
    P50/P95)?

The answer to (3) is the reason this stage exists: **two addresses on the same
host are not two hosts.**  The measured LAN RTT is the *intra-host* RTT, and it
must never be reported as a cross-host number.

Writes ``raw/stage1-network.json``.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx
from bench_common import (  # noqa: E402
    REPO_ROOT,
    RealBackend,
    all_nic_ips,
    can_bind,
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
MAIN_PORT = 8832
NIC_ONLY_PORT = 8834
RTT_N = 30


def rtt_probe(url: str, n: int = RTT_N) -> dict:
    """Keep-alive HTTP RTT of a tiny endpoint, one sample per request."""
    samples: list[float] = []
    statuses: dict[str, int] = {}
    with httpx.Client(trust_env=False, timeout=10.0) as client:
        # one warm-up request (TCP handshake + first route) is discarded
        client.get(url, headers={"Accept-Encoding": "identity"})
        for _ in range(n):
            started = time.perf_counter()
            response = client.get(url, headers={"Accept-Encoding": "identity"})
            samples.append((time.perf_counter() - started) * 1000.0)
            statuses[str(response.status_code)] = statuses.get(str(response.status_code), 0) + 1
    return {"url": url, "status_counts": statuses, "ms": stats(samples)}


def tcp_connect_rtt(host: str, port: int, n: int = RTT_N) -> dict:
    """Raw TCP handshake RTT (no HTTP), for reference against the HTTP RTT."""
    import socket

    samples: list[float] = []
    errors = 0
    for _ in range(n):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(5.0)
        started = time.perf_counter()
        try:
            sock.connect((host, port))
            samples.append((time.perf_counter() - started) * 1000.0)
        except OSError:
            errors += 1
        finally:
            sock.close()
    return {"host": host, "port": port, "errors": errors, "ms": stats(samples)}


def main() -> int:
    result: dict = {
        "stage": "stage1-network",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "host": host_info(),
        "versions": tool_versions(),
        "dataset": dataset_fingerprint(DATA_DIR),
    }

    # ---- 1. NIC inventory + bind feasibility ---------------------------------
    nics = all_nic_ips()
    result["nic_inventory"] = {
        "command": "ip -br -4 addr",
        "non_loopback_ipv4": nics,
        "bind_tests": [can_bind(entry["ip"]) for entry in nics],
    }
    nic_ip, nic_iface = pick_nic_ip()
    result["selected"] = {"ip": nic_ip, "iface": nic_iface}
    print(f"[stage1] selected non-loopback address {nic_ip} on {nic_iface}")

    # ---- 2. Can the backend bind to the LAN address *only*? -------------------
    # This is the "bind exactly to <host IP>" variant.  A process bound to a
    # single non-loopback address has NO listener on 127.0.0.1, so the
    # loopback control group of stage 2 would be unreachable on that port.
    nic_only = RealBackend(DATA_DIR, port=NIC_ONLY_PORT, host=nic_ip)
    nic_only_evidence: dict = {"bind_host": nic_ip, "port": NIC_ONLY_PORT}
    try:
        nic_only.start()
        time.sleep(2.0)
        nic_only_evidence["health_on_nic_ip"] = wait_for_health(nic_ip, NIC_ONLY_PORT, timeout=60)
        nic_only_evidence["health_on_loopback_same_port"] = {
            "ok": False,
            "note": "expected: binding a single non-loopback address leaves 127.0.0.1 unbound",
            "port_listening_on_loopback": not port_is_free(NIC_ONLY_PORT, "127.0.0.1"),
        }
    finally:
        nic_only.stop()
    result["nic_only_bind"] = nic_only_evidence

    # ---- 3. Real backend on 0.0.0.0:8832 (reachable on BOTH addresses) ------
    backend = RealBackend(DATA_DIR, port=MAIN_PORT, host="0.0.0.0")
    backend.start()
    try:
        health_loop = wait_for_health("127.0.0.1", MAIN_PORT, timeout=120)
        health_nic = wait_for_health(nic_ip, MAIN_PORT, timeout=60)
        result["backend"] = {
            "cmd": [
                ".venv/bin/python", "-m", "primer3.web", "--no-browser",
                "--host", "0.0.0.0", "--port", str(MAIN_PORT),
            ],
            "env": {"PRIMER_DATA_DIR": str(DATA_DIR), "PRIMER_OPEN_BROWSER": "false"},
            "log": str(backend.log_path),
            "health_loopback": health_loop,
            "health_nic": health_nic,
        }
        if not (health_loop.get("ok") and health_nic.get("ok")):
            result["fatal"] = "health check did not return 200; later stages must not run"
            write_raw("stage1-network.json", result)
            return 1

        result["ss_listen"] = subprocess.run(
            ["ss", "-ltn"], capture_output=True, text=True, timeout=10
        ).stdout

        # ---- 4. RTT: loopback vs LAN address --------------------------------
        health_path = "/api/v1/health"
        result["rtt"] = {
            "note": (
                "Both targets are the SAME backend process on the SAME host. "
                "The LAN number is an intra-host RTT (kernel loopback over the "
                "NIC IP), NOT a cross-host RTT."
            ),
            "n": RTT_N,
            "http_health": {
                "loopback_127_0_0_1": rtt_probe(f"http://127.0.0.1:{MAIN_PORT}{health_path}"),
                f"lan_{nic_ip.replace('.', '_')}": rtt_probe(f"http://{nic_ip}:{MAIN_PORT}{health_path}"),
            },
            "tcp_connect": {
                "loopback_127_0_0_1": tcp_connect_rtt("127.0.0.1", MAIN_PORT),
                "lan": tcp_connect_rtt(nic_ip, MAIN_PORT),
            },
        }
    finally:
        backend.stop()

    result["port_residue"] = {
        "port_8832_loopback_listening": not port_is_free(MAIN_PORT, "127.0.0.1"),
        "port_8832_lan_listening": not port_is_free(MAIN_PORT, nic_ip),
        "port_8834_loopback_listening": not port_is_free(NIC_ONLY_PORT, "127.0.0.1"),
    }

    write_raw("stage1-network.json", result)
    print(json.dumps(result["rtt"]["http_health"], indent=2)[:1500])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
