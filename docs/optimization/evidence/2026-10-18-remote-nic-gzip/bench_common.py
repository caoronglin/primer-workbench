#!/usr/bin/env python3
"""Shared helpers for the 2026-10-18 real-NIC gzip evidence run.

Measurement-only code (NOT product code).  Nothing here is imported by the
application; it exists so every stage of the evidence run uses the *same*
backend start/stop discipline, the *same* percentile definition and the *same*
proxy-free HTTP client.

Two hard-won rules are encoded here:

1.  ``httpx.Client`` must be built with ``trust_env=False``.  This host sets
    ``HTTP_PROXY``/``ALL_PROXY``; with ``trust_env=True`` httpx 0.28 on Python
    3.14 cannot even construct a client (it raises ``InvalidURL`` while parsing
    the proxy URL), and every request would be routed through a proxy that is
    not part of the system under test.  ``NO_PROXY=*`` is exported as well so
    any subprocess that ignores ``trust_env`` still bypasses the proxy.
2.  The backend is started as a child process of the measuring script and is
    always terminated in a ``finally`` block, so a crashed measurement can
    never leave a listener behind on 8832/8841.
"""

from __future__ import annotations

import json
import os
import socket
import statistics
import subprocess
import sys
import time
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
EVIDENCE_DIR = Path(__file__).resolve().parent
RAW_DIR = EVIDENCE_DIR / "raw"

# Environment inherited by every measurement subprocess: never touch a proxy.
CLEAN_ENV_OVERRIDES = {
    "NO_PROXY": "*",
    "no_proxy": "*",
    "HTTP_PROXY": "",
    "http_proxy": "",
    "HTTPS_PROXY": "",
    "https_proxy": "",
    "ALL_PROXY": "",
    "all_proxy": "",
}


def clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Return an environment with every proxy variable neutralised."""
    env = dict(os.environ)
    for key, value in CLEAN_ENV_OVERRIDES.items():
        env[key] = value
    if extra:
        env.update(extra)
    return env


def pct(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile (q in 0..100).  Deterministic, no interpolation."""
    if not values:
        return float("nan")
    ordered = sorted(values)
    if q <= 0:
        return ordered[0]
    if q >= 100:
        return ordered[-1]
    import math

    rank = max(1, math.ceil(q / 100.0 * len(ordered)))
    return ordered[rank - 1]


def stats(values: Sequence[float]) -> dict[str, Any]:
    """P50/P95/min/max/mean/median + the raw samples (so single outliers stay visible)."""
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "p50": round(pct(values, 50), 4),
        "p95": round(pct(values, 95), 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
        "mean": round(statistics.fmean(values), 4),
        "median": round(statistics.median(values), 4),
        "samples": [round(v, 4) for v in values],
    }


def write_raw(name: str, payload: dict[str, Any]) -> Path:
    """Persist one raw stage result immediately (small steps, always on disk)."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / name
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"[raw] wrote {path} ({path.stat().st_size} B)")
    return path


def pick_nic_ip() -> tuple[str, str]:
    """Return (ip, interface) for the first non-loopback IPv4 address.

    Prefers a real ethernet/wireless NIC over a tunnel (tailscale/wireguard),
    because the evidence is about a "host LAN address".  Tunnels are still
    reported by :func:`all_nic_ips` for completeness.
    """
    candidates = all_nic_ips()
    if not candidates:
        raise RuntimeError("no non-loopback IPv4 address found")
    for entry in candidates:
        if entry["iface"].startswith(("en", "wl", "eth")):
            return entry["ip"], entry["iface"]
    return candidates[0]["ip"], candidates[0]["iface"]


def all_nic_ips() -> list[dict[str, Any]]:
    """Enumerate non-loopback IPv4 addresses via `ip -br addr`."""
    out: list[dict[str, Any]] = []
    try:
        raw = subprocess.run(
            ["ip", "-br", "-4", "addr"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return out
    for line in raw.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        iface, state = parts[0], parts[1]
        if iface == "lo" or state.lower() in {"down"}:
            continue
        for cidr in parts[2:]:
            ip = cidr.split("/")[0]
            if ip.startswith("127."):
                continue
            out.append({"ip": ip, "iface": iface, "state": state, "cidr": cidr})
    return out


def can_bind(ip: str, port: int = 0) -> dict[str, Any]:
    """Try to bind+listen a TCP socket on `ip`; report the real outcome."""
    result: dict[str, Any] = {"ip": ip, "port": port}
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((ip, port))
        sock.listen(1)
        result["bind_ok"] = True
        result["bound_to"] = sock.getsockname()
    except OSError as exc:
        result["bind_ok"] = False
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        sock.close()
    return result


def wait_for_health(host: str, port: int, timeout: float = 90.0) -> dict[str, Any]:
    """Poll GET /api/v1/health until it answers 200 (or give up)."""
    import httpx

    url = f"http://{host}:{port}/api/v1/health"
    deadline = time.time() + timeout
    last: dict[str, Any] = {}
    with httpx.Client(trust_env=False, timeout=5.0) as client:
        while time.time() < deadline:
            try:
                response = client.get(url)
                last = {"status": response.status_code, "body": response.text[:400]}
                if response.status_code == 200:
                    return {"ok": True, "url": url, "attempts": last, "body": response.json()}
            except Exception as exc:  # noqa: BLE001 - the server may not be up yet
                last = {"status": None, "error": f"{type(exc).__name__}: {exc}"}
            time.sleep(0.4)
    return {"ok": False, "url": url, "last": last}


class RealBackend:
    """Start the real Primer3 web backend as a child process, stop it cleanly."""

    def __init__(
        self,
        data_dir: Path,
        port: int = 8832,
        host: str = "0.0.0.0",
        log_path: Path | None = None,
        python: str | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.port = port
        self.host = host
        self.log_path = log_path or (EVIDENCE_DIR / "backend.log")
        self.python = python or str(REPO_ROOT / ".venv/bin/python")
        self.proc: subprocess.Popen | None = None
        self._log_handle = None

    def start(self) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_handle = self.log_path.open("wb")
        env = clean_env(
            {
                "PRIMER_DATA_DIR": str(self.data_dir),
                "PRIMER_OPEN_BROWSER": "false",
                "PRIMER_WEB_HOST": self.host,
                "PRIMER_WEB_PORT": str(self.port),
            }
        )
        self.proc = subprocess.Popen(
            [
                self.python,
                "-m",
                "primer3.web",
                "--no-browser",
                "--host",
                self.host,
                "--port",
                str(self.port),
            ],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=self._log_handle,
            stderr=subprocess.STDOUT,
        )

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        if self._log_handle is not None:
            self._log_handle.flush()
            self._log_handle.close()
            self._log_handle = None

    def __enter__(self) -> RealBackend:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()


def port_is_free(port: int, host: str = "127.0.0.1") -> bool:
    """True when nothing accepts on `host:port` (used for the residue check)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1.0)
    try:
        sock.connect((host, port))
        return False
    except OSError:
        return True
    finally:
        sock.close()


def host_info() -> dict[str, Any]:
    """Machine / toolchain fingerprint for the evidence header."""
    import platform

    def _run(cmd: list[str]) -> str:
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:  # noqa: BLE001
            return ""

    cpu = ""
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.lower().startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return {
        "hostname": socket.gethostname(),
        "cpu_model": cpu,
        "nproc": os.cpu_count(),
        "kernel": platform.release(),
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "ip_br_addr": _run(["ip", "-br", "addr"]),
        "ip_route": _run(["ip", "route"]),
        "proxy_env": {
            k: os.environ.get(k)
            for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")
            if os.environ.get(k)
        },
    }


def tool_versions() -> dict[str, str]:
    import httpx
    import starlette

    out = {
        "httpx": httpx.__version__,
        "starlette": starlette.__version__,
    }
    for name in ("fastapi", "uvicorn"):
        try:
            module = __import__(name)
            out[name] = getattr(module, "__version__", "?")
        except Exception:  # noqa: BLE001
            out[name] = "?"
    return out


def dataset_fingerprint(data_dir: Path) -> dict[str, Any]:
    """Describe the genome store actually served by the backend."""
    uploads = Path(data_dir) / "uploads"
    entries = []
    if uploads.is_dir():
        for child in sorted(uploads.iterdir()):
            if child.is_dir() and not child.name.startswith((".", "tmp", "jobs", "local-data", "uploads")):
                entries.append({"name": child.name, "resolved": str(child.resolve())})
    return {
        "data_dir": str(Path(data_dir).resolve()),
        "uploads_dir": str(uploads),
        "uploads_is_symlink": uploads.is_symlink(),
        "uploads_target": str(uploads.resolve()) if uploads.is_symlink() else None,
        "candidate_genome_dirs": entries,
    }


def iter_sorted(values: Iterable[float]) -> list[float]:
    return sorted(values)
