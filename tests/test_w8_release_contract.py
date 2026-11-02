"""Static W8 release contracts; Docker execution remains an explicit external gate."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_w8_python_distribution_includes_web_assets_and_runtime_config():
    manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
    metadata = (ROOT / "pyproject.toml").read_text(encoding="utf-8")

    assert "web_assets/assets/*" in metadata
    assert "web_assets/*.html" in metadata
    assert "primer3_config/*" in metadata
    assert "recursive-include primer3 *.py" in manifest
    assert "recursive-include primer3/src/libprimer3/primer3_config *" in manifest
    assert "prune tests" in manifest


def test_w8_dockerfile_declares_build_assets_nonroot_runtime_and_api_healthcheck():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")

    assert "FROM node:26.13.0-alpine AS node-builder" in dockerfile
    for required in ("scripts/prepare_tools.py", "scripts/tool_archive.py", "scripts/tool_checksums.json"):
        assert required in dockerfile, required
    # pnpm is the only supported package manager: the image must install the
    # pinned version and build through it, never through npm.
    assert "RUN npm install -g pnpm@12.14.0" in dockerfile
    assert "COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./" in dockerfile
    assert "RUN pnpm install --frozen-lockfile" in dockerfile
    assert "RUN pnpm run build" in dockerfile
    assert "package-lock.json" not in dockerfile
    assert "npm ci" not in dockerfile
    assert "COPY --from=node-builder /app/frontend/dist/ /app/primer3/web_assets/" in dockerfile
    assert "FROM python:3.14-slim AS runtime" in dockerfile
    assert "USER primer" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "/api/v1/ready" in dockerfile
    assert "CMD [\"uvicorn\", \"primer3.web:create_app\"" in dockerfile


def test_w8_portable_entry_and_spec_keep_api_and_static_payloads_together():
    entry = (ROOT / "packaging/primer-backend-entry.py").read_text(encoding="utf-8")
    spec = (ROOT / "packaging/primer-backend.spec").read_text(encoding="utf-8")

    assert "primer3.web.app:create_app" in entry
    assert "PRIMER_DATA_DIR" in entry
    assert '"primer3/web_assets"' in spec
    assert '"primer3_config"' in spec
