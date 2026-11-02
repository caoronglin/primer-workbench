"""Guards for the ``scripts/serve.sh`` startup contract.

The script runs under ``set -euo pipefail``. Every URL it polls is built from
``EFFECTIVE_PORT``, so that variable has to be assigned before the first URL
references it; referencing it first aborts the whole entry point with
``EFFECTIVE_PORT: unbound variable`` before any argument is even parsed.

Only the variable-initialisation prologue is executed, so the test never binds a
port, starts a server or writes a pid file.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

SERVE_SCRIPT = Path("scripts/serve.sh")


def _prologue(source: str) -> str:
    """Return the variable-setup block, i.e. everything before the first function."""
    marker = "\nlog()  {"
    assert marker in source, "serve.sh no longer defines log() where the prologue ends"
    return source[: source.index(marker)]


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is required")
def test_serve_prologue_expands_under_strict_mode(tmp_path: Path) -> None:
    """The prologue must expand with `set -u` even when PORT is unset."""
    source = _prologue(SERVE_SCRIPT.read_text(encoding="utf-8"))
    # Keep the prologue side-effect free: a throwaway root and no repo writes.
    script = f'ROOT="{tmp_path}"\n' + source.split('ROOT="$(cd', 1)[-1].split("\n", 1)[-1]
    result = subprocess.run(
        ["bash", "-c", "set -euo pipefail\n" + script + '\nprintf "%s" "${HEALTH_URL}"'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "http://127.0.0.1:8000/api/v1/health", result.stdout


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is required")
def test_serve_prologue_honours_explicit_port(tmp_path: Path) -> None:
    """An explicit port still wins over the 8000 default."""
    source = _prologue(SERVE_SCRIPT.read_text(encoding="utf-8"))
    script = f'ROOT="{tmp_path}"\n' + source.split('ROOT="$(cd', 1)[-1].split("\n", 1)[-1]
    result = subprocess.run(
        ["bash", "-c", "set -euo pipefail\nexport PRIMER_WEB_PORT=9100\n" + script + '\nprintf "%s" "$READY_URL"'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "http://127.0.0.1:9100/api/v1/ready", result.stdout


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is required")
def test_serve_prologue_assigns_port_before_first_url_reference() -> None:
    """Guard the ordering itself, so the failure names the real cause."""
    source = SERVE_SCRIPT.read_text(encoding="utf-8")
    assign_at = source.index("EFFECTIVE_PORT=")
    for url in ("HEALTH_URL=", "READY_URL="):
        reference_at = source.index(url)
        assert assign_at < reference_at, (
            f"{url} is built before EFFECTIVE_PORT is assigned; "
            "set -u aborts the script before arguments are parsed"
        )
