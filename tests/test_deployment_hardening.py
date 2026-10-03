"""Batch C deployment hardening contract (compose + Dockerfile).

Docker is not available in every environment, so these checks pin the
hardening settings in the files themselves. They do not replace a real
`docker compose up` smoke test.
"""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _compose() -> dict:
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))


def test_compose_keeps_the_service_loopback_only():
    service = _compose()["services"]["primer-web"]
    assert service["ports"] == ["127.0.0.1:8000:8000"]
    assert service["restart"] == "unless-stopped"


def test_compose_runtime_is_restricted():
    service = _compose()["services"]["primer-web"]
    assert service["init"] is True
    assert service["read_only"] is True
    # /tmp stays a tmpfs but must be explicitly bounded: an unbounded tmpfs
    # silently takes half of the host RAM (2026-09-27 upload-limit work).
    tmp_mounts = [entry for entry in service["tmpfs"] if entry.split(":", 1)[0] == "/tmp"]
    assert len(tmp_mounts) == 1, service["tmpfs"]
    assert "size=" in tmp_mounts[0], tmp_mounts[0]
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert service["cap_drop"] == ["ALL"]
    assert service["pids_limit"] == 512
    assert service["stop_grace_period"] == "30s"
    limits = service["deploy"]["resources"]["limits"]
    assert limits["cpus"] and limits["memory"]


def test_compose_spools_uploads_onto_the_data_volume():
    """Multipart spooling must not consume RAM now that uploads may reach 8 GiB."""
    service = _compose()["services"]["primer-web"]
    env = {item.split("=", 1)[0]: item.split("=", 1)[1] for item in service["environment"]}
    tmpdir = env.get("TMPDIR")
    assert tmpdir, "TMPDIR must be pinned so tempfile does not fall back to the /tmp tmpfs"
    assert tmpdir.startswith("/data/"), tmpdir
    assert env["PRIMER_DATA_DIR"] in tmpdir, (env["PRIMER_DATA_DIR"], tmpdir)


def test_compose_bounds_workers_and_retention():
    env = {item.split("=", 1)[0]: item.split("=", 1)[1] for item in _compose()["services"]["primer-web"]["environment"]}
    assert env["PRIMER_MAX_UPLOAD_SIZE"] == "8589934592"
    assert int(env["PRIMER_MAX_WORKERS"]) >= 1
    assert int(env["PRIMER_JOB_EXTERNAL_WORKERS"]) <= int(env["PRIMER_MAX_WORKERS"])
    assert float(env["PRIMER_CLEANUP_INTERVAL_SECONDS"]) > 0
    assert int(env["PRIMER_BOWTIE_WINDOW_CACHE_LIMIT"]) > 0


def test_compose_healthcheck_matches_the_readiness_endpoint():
    service = _compose()["services"]["primer-web"]
    assert "/api/v1/ready" in " ".join(service["healthcheck"]["test"])


def test_dockerfile_cmd_supports_reverse_proxy_and_bounded_concurrency():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert 'CMD ["uvicorn", "primer3.web:create_app"' in dockerfile
    assert "--factory" in dockerfile
    assert "--proxy-headers" in dockerfile
    assert "--forwarded-allow-ips" in dockerfile
    assert "--limit-concurrency" in dockerfile
    # The container port stays fixed; the host mapping is the deployment knob.
    assert '"--port", "8000"' in dockerfile
