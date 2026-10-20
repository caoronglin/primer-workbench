"""Deterministic cancellation through ASGI and real loopback TCP HTTP."""
import socket
import threading
import time
from contextlib import contextmanager

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from primer3.web import create_app
from primer3.web.services.synthesis_service import SynthesisService

PROTEIN = "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ"


@contextmanager
def tcp_client(app):
    # Bind port 0 once, passing the same socket to uvicorn to avoid port races.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(128)
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=port, loop="asyncio", http="h11",
            ws="none", log_level="error", access_log=False,
        ))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and time.monotonic() < deadline:
                assert thread.is_alive(), "HTTP server exited before startup"
                time.sleep(0.01)
            assert server.started, "HTTP server never started"
            # trust_env=False keeps this loopback client independent of the
            # host's proxy environment.  httpx parses the host's `no_proxy`
            # entries as bypass URL patterns, and a bare IPv6 literal such as
            # "[::1]" in that list is not a valid pattern (it is parsed as a
            # port), which makes every sync httpx.Client fail to start.  A
            # loopback test must never be proxied in the first place.
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=5, trust_env=False
            ) as client:
                yield client
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive(), "HTTP server did not stop"


@pytest.mark.parametrize("transport", ["asgi", "tcp"])
def test_running_synthesis_cancel_stops_before_optimization_and_report(monkeypatch, tmp_path, transport):
    monkeypatch.setenv("PRIMER_DATA_DIR", str(tmp_path))
    entered = threading.Event()
    release = threading.Event()
    calls = []
    solve = SynthesisService._solve

    def paused_solve(self, problem, request, *, resolve):
        calls.append(resolve)
        if resolve:
            entered.set()
            assert release.wait(15), "test never released the solver"
        return solve(self, problem, request, resolve=resolve)

    monkeypatch.setattr(SynthesisService, "_solve", paused_solve)
    app = create_app()
    context = TestClient(app) if transport == "asgi" else tcp_client(app)
    with context as client:
        try:
            response = client.post("/api/v1/synthesis/optimize", json={
                "input_kind": "protein", "sequence": PROTEIN, "seed": 7,
            })
            assert response.status_code == 200, response.text
            job_id = response.json()["job_id"]
            assert entered.wait(5), "solver was never entered"
            assert client.cookies.get("primer_job_owner")
            running = client.get(f"/api/v1/jobs/{job_id}")
            assert running.status_code == 200, running.text
            assert running.json()["status"] == "running"
            cancelled = client.post(f"/api/v1/jobs/{job_id}/cancel")
            assert cancelled.status_code == 200, cancelled.text
            assert cancelled.json()["cancelled"] is True
            # A blocked solve is not hard-interrupted; completion awaits a boundary.
            assert client.get(f"/api/v1/jobs/{job_id}").json()["status"] == "running"
            release.set()
            deadline = time.monotonic() + 5
            terminal = {}
            while time.monotonic() < deadline:
                state = client.get(f"/api/v1/jobs/{job_id}")
                assert state.status_code == 200, state.text
                terminal = state.json()
                if terminal["status"] != "running":
                    break
                time.sleep(0.01)
            assert terminal["status"] == "cancelled", terminal
            assert terminal["result"] is None
            assert terminal.get("error_code") is None
            assert calls == [True], "cancelled run still entered the optimization stage"
            saved = client.post(f"/api/v1/synthesis/jobs/{job_id}/save-template", json={"name": "cancelled"})
            assert saved.status_code == 422, saved.text
            assert saved.json()["error"]["code"] == "synthesis_not_savable"
        finally:
            release.set()
            app.state.executor.shutdown(wait=True)
