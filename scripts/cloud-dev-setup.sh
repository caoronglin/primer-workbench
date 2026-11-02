#!/usr/bin/env bash
# 准备云原生开发工作区：系统包、Python 依赖、原生扩展与前端产物。
#
# 由 `.cnb.yml` 的 `$: vscode: -> stages` 在「进入预览前」执行。
#
# 设计约束（2026-09-11 两次事故的回归结论）：
#   1. 「同一个解释器」原则：依赖只装进 workspace 里的 .venv，之后所有脚本
#      （launch、测试、手动命令）都通过 `scripts/cloud-dev-env.sh` 取用它。
#      绝不把 .venv/bin/python 换成 python3 —— 平台会重建该软链，
#      指向平台自带的、**没有 uvicorn** 的解释器。
#   2. 不往平台托管解释器里 pip install：那台 Python 由 uv 管理，
#      装有 EXTERNALLY-MANAGED 标记，会直接报
#      `error: externally-managed-environment`（PEP 668）并以非 0 退出。
#   3. 环境准备「尽力而为」：前端产物失败只告警，硬依赖缺失必须显式报错。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export PIP_DISABLE_PIP_VERSION_CHECK="${PIP_DISABLE_PIP_VERSION_CHECK:-1}"

# pnpm 是本仓库唯一支持的包管理器（frontend/package.json 固定 packageManager）。
# 共享脚本把 pnpm 的 store 与运行时锁留在检出目录内，避免只读的用户级目录。
# shellcheck source=scripts/pnpm-env.sh
. "$ROOT/scripts/pnpm-env.sh"
primer_pnpm_env "$ROOT"

log() { printf '==> %s\n' "$*"; }
warn() { printf '==> [WARN] %s\n' "$*" >&2; }

# 可选项：失败只告警，不中断环境准备。用于前端产物这类「没了也能跑后端」的部分。
try() {
  if ! "$@"; then
    warn "可选步骤失败，已跳过：$*"
    return 1
  fi
}

log "Installing system packages (git / build toolchain / node / pnpm)"
if command -v apt-get >/dev/null 2>&1; then
  apt-get update -qq
  # 不装发行版的 nodejs/npm：版本过低，满足不了 frontend/package.json 的
  # engines，也装不了 pnpm 12。改用官方 Node 26 LTS 归档。
  apt-get install -y -qq --no-install-recommends \
    build-essential ca-certificates curl git libatomic1 unzip xz-utils \
    >/dev/null
  rm -rf /var/lib/apt/lists/*
fi
NODE_VERSION="${PRIMER_CI_NODE_VERSION:-v26.13.0}"
if ! command -v node >/dev/null 2>&1 || [ "$(node --version 2>/dev/null)" != "$NODE_VERSION" ] || \
   ! command -v pnpm >/dev/null 2>&1 || [ "$(pnpm --version 2>/dev/null)" != "12.14.0" ]; then
  log "Installing Node $NODE_VERSION and pnpm 12.14.0"
  curl -fsSL "https://nodejs.org/dist/${NODE_VERSION}/node-${NODE_VERSION}-linux-x64.tar.xz" -o /tmp/node.tar.xz
  tar -xJf /tmp/node.tar.xz -C /usr/local --strip-components=1
  export PATH="/usr/local/bin:$PATH"
  npm install -g pnpm@12.14.0
fi

log "Creating the workspace virtualenv (.venv)"
python3 -m venv .venv >/dev/null

# shellcheck source=scripts/cloud-dev-env.sh
. "$ROOT/scripts/cloud-dev-env.sh"
PY_ABS="$(detect_venv_python)" || {
  warn "无法定位 .venv 解释器：$(ls -l .venv/bin/python 2>&1 || true)"
  exit 1
}
log "Using interpreter: $PY_ABS ($("$PY_ABS" -V 2>&1))"

log "Building libprimer3 from source"
if [[ ! -x primer3/src/libprimer3/primer3_core ]]; then
  make -C primer3/src/libprimer3 clean all >/dev/null
fi

log "Installing Python dependencies into .venv"
"$PY_ABS" -m pip install --upgrade --quiet pip "setuptools>=84.0.0" "wheel>=0.48.0"
# 先装运行时依赖（含 uvicorn），再装本包：这样即使 -e 安装因原生扩展失败，
# 平台托管解释器也不会被牵连，错误信息也更集中。
"$PY_ABS" -m pip install --quiet -r requirements.txt
"$PY_ABS" -m pip install --quiet -e ".[dev]"

log "Building Cython extensions"
"$PY_ABS" setup.py build_ext --inplace >/dev/null

log "Verifying the backend runtime dependencies"
python3 - <<'PY'
import importlib.util

# 仅预览模式的「硬依赖」：缺任何一个，cloud-dev-start.sh 拉起 uvicorn 都会
# 立刻退出，并让流水线在 Prepare 阶段失败。
REQUIRED = ("uvicorn", "fastapi", "pydantic")
missing = [name for name in REQUIRED if importlib.util.find_spec(name) is None]
if missing:
    raise SystemExit(f"ERROR: 云原生开发缺少后端依赖: {', '.join(missing)}")
print("==> backend runtime dependencies OK:", ", ".join(REQUIRED))
PY

log "Building the frontend bundle"
# 前端产物缺失时后端仍可启动（只是没有静态页面），因此这一步失败只告警。
if [[ ! -f primer3/web_assets/index.html ]]; then
  if try bash -c 'cd frontend && pnpm install --frozen-lockfile && pnpm run build'; then
    try node scripts/sync-web-assets.mjs || true
  else
    warn "前端产物未生成；预览页可能只提供 API 文档"
  fi
fi

log "Cloud-dev workspace is ready (interpreter: $PY_ABS)"
