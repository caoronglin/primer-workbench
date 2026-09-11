#!/usr/bin/env bash
# Prepare the cloud-dev (云原生开发) workspace: system packages, Python/npm
# dependencies and native extensions, so the preview service can start fast.
#
# Run by `.cnb.yml` (`$: vscode:`) before `scripts/cloud-dev-start.sh`.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export PIP_DISABLE_PIP_VERSION_CHECK="${PIP_DISABLE_PIP_VERSION_CHECK:-1}"
export npm_config_cache="${npm_config_cache:-${NPM_CONFIG_CACHE:-$ROOT/.npm-cache}}"

log() { printf '==> %s\n' "$*"; }

log "Installing system packages (git / build toolchain / node)"
if command -v apt-get >/dev/null 2>&1; then
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends \
    build-essential ca-certificates curl git nodejs npm unzip \
    >/dev/null
  rm -rf /var/lib/apt/lists/*
fi

log "Installing Python dependencies"
python3 -m pip install --upgrade --quiet pip "setuptools>=84.0.0" "wheel>=0.48.0"

log "Building libprimer3 from source"
if [[ ! -x primer3/src/libprimer3/primer3_core ]]; then
  make -C primer3/src/libprimer3 clean all >/dev/null
fi

log "Building Cython extensions"
python3 setup.py build_ext --inplace >/dev/null

log "Installing the package with dev extras"
python3 -m pip install --quiet -e ".[dev]"

log "Building the frontend bundle"
if [[ ! -f primer3/web_assets/index.html ]]; then
  (cd frontend && npm ci --no-audit --no-fund && npm run build)
  node scripts/sync-web-assets.mjs
fi

log "Cloud-dev workspace is ready"
