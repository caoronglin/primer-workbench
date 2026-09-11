#!/usr/bin/env bash
# Prepare the cloud-dev (云原生开发) workspace: system packages, Python/npm
# dependencies and native extensions, so the preview service can start fast.
#
# Run by `.cnb.yml` (`$: vscode:`) before `scripts/cloud-dev-start.sh`.
#
# 健壮性约定（2026-09-11 事故回归）：
#   1. 环境准备工作必须「尽力而为」——单个可选项（如前端产物）失败时不应让
#      整条流水线在 Prepare 阶段炸掉，从而连一步都跑不到。
#   2. 硬依赖（uvicorn / fastapi / 原生扩展）必须显式断言，缺失时明确报错，
#      而不是让用户在启动阶段看到一行 "No module named uvicorn"。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export PIP_DISABLE_PIP_VERSION_CHECK="${PIP_DISABLE_PIP_VERSION_CHECK:-1}"
export npm_config_cache="${npm_config_cache:-${NPM_CONFIG_CACHE:-$ROOT/.npm-cache}}"

log() { printf '==> %s\n' "$*"; }
warn() { printf '==> [WARN] %s\n' "$*" >&2; }

# 可选项：失败只告警，不中断环境准备。用于前端产物这类「没了也能跑后端」的部分。
try() {
  if ! "$@"; then
    warn "可选步骤失败，已跳过：$*"
    return 1
  fi
}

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
# `-e .[dev]` 会把 pyproject.toml 的 dependencies 一并装上（含 uvicorn）。
# 这里显式断言，确保安装真的生效，而不是被缓存 / 别名静默跳过。
python3 -m pip install --quiet -e ".[dev]"

log "Verifying the backend runtime dependencies"
if ! python3 -c 'import uvicorn, fastapi, pydantic' >/dev/null 2>&1; then
  warn "声明式依赖未生效，就地补装运行时依赖"
  python3 -m pip install --quiet -r requirements.txt
fi
python3 - <<'PY'
import importlib.util

# 仅预览模式的「硬依赖」：缺任何一个，cloud-dev-start.sh 的
# `python3 -m uvicorn` 都会立刻退出，并让流水线在 Prepare 阶段失败。
REQUIRED = ("uvicorn", "fastapi", "pydantic")
missing = [name for name in REQUIRED if importlib.util.find_spec(name) is None]
if missing:
    raise SystemExit(f"ERROR: 云原生开发缺少后端依赖: {', '.join(missing)}")
print("==> backend runtime dependencies OK:", ", ".join(REQUIRED))
PY

log "Building the frontend bundle"
# 前端产物缺失时后端仍可启动（只是没有静态页面），因此这一步失败只告警。
if [[ ! -f primer3/web_assets/index.html ]]; then
  if try bash -c 'cd frontend && npm ci --no-audit --no-fund && npm run build'; then
    try node scripts/sync-web-assets.mjs || true
  else
    warn "前端产物未生成；预览页可能只提供 API 文档"
  fi
fi

log "Cloud-dev workspace is ready"
