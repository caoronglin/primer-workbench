#!/usr/bin/env bash
# Cloud-dev (云原生开发) preview entry point.
#
# In "only preview" mode CNB runs this script as the `launch` command and then
# polls container port 8686 until the business service is reachable, at which
# point it opens the preview page — the developer never has to land in a
# compiler/IDE.
#
# The workbench backend therefore has to listen on 0.0.0.0:8686 (the platform
# proxy cannot reach a loopback-only bind) and be healthy within ~200s.
# `daemon: false` semantics apply, so this script starts the server, waits for
# readiness, prints the externally reachable URL and an SSH-free access hint,
# then exits while leaving the server running in the background.
#
# 健壮性约定（2026-09-11 事故回归）：本脚本被平台当作 launch 命令直接执行。
# 若它在任何一步以非 0 退出，整条流水线会在 Prepare 阶段以
# "Preview launch script execution failed" 失败，而 **stages 会被跳过**，
# 连「准备开发环境」都来不及跑。因此这里必须做到：
#   1. 启动前先自检依赖（python / uvicorn / primer3 可导入），缺失时自己先装；
#   2. 无论最终成功与否，都尝试打印平台日志，便于定位；
#   3. 失败时输出明确可操作的诊断信息（而不是只留一行 ModuleNotFoundError）。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PORT="${PRIMER_PREVIEW_PORT:-8686}"
HOST="${PRIMER_PREVIEW_HOST:-0.0.0.0}"
LOG="${PRIMER_PREVIEW_LOG:-/tmp/primer-workbench-preview.log}"
UVICORN="${PRIMER_UVICORN:-python3 -m uvicorn}"
PID_FILE="${PRIMER_PREVIEW_PID_FILE:-/tmp/primer-workbench-preview.pid}"
# 依赖自愈安装的开关：容器内已是本地开发环境，网络受限时仍可设 0 跳过。
AUTO_INSTALL_DEPS="${PRIMER_PREVIEW_AUTO_INSTALL:-1}"

export PRIMER_DATA_DIR="${PRIMER_DATA_DIR:-$ROOT/primer-data}"
export PRIMER_WEB_HOST="$HOST"
export PRIMER_WEB_PORT="$PORT"
export PRIMER_OPEN_BROWSER=false
mkdir -p "$PRIMER_DATA_DIR"

# Cloud-dev is single-tenant, so a modest worker pool keeps the container
# responsive while the developer is also editing code in it.
export PRIMER_MAX_WORKERS="${PRIMER_MAX_WORKERS:-2}"
export PRIMER_JOB_IO_WORKERS="${PRIMER_JOB_IO_WORKERS:-1}"
export PRIMER_JOB_EXTERNAL_WORKERS="${PRIMER_JOB_EXTERNAL_WORKERS:-1}"

log() { printf '==> %s\n' "$*"; }
warn() { printf '==> [WARN] %s\n' "$*" >&2; }

# ---------------------------------------------------------------- 依赖自检
# uvicorn 是「仅预览」模式的硬依赖：缺了它 python3 -m uvicorn 只会打一行
# "No module named uvicorn" 然后退出。正常情况下 .cnb.yml 的
# `准备开发环境` stage 已经装好，但该 stage 一旦出问题（或被跳过），
# 这里就是最后一道防线。
uvicorn_available() {
  "$@" -c 'import uvicorn' >/dev/null 2>&1
}

ensure_backend_deps() {
  if uvicorn_available python3; then
    return 0
  fi
  if [[ "$AUTO_INSTALL_DEPS" != "1" ]]; then
    warn "uvicorn 不可用，且 PRIMER_PREVIEW_AUTO_INSTALL=0 已关闭自动安装"
    return 1
  fi
  log "uvicorn 不可用（依赖未安装或已损坏），尝试就地安装运行时依赖"
  # 优先用仓库声明的运行时依赖；失败则退化为最小可运行集。
  if ! python3 -m pip install --quiet -r requirements.txt; then
    warn "从 requirements.txt 安装失败，退化为安装最小依赖集"
    python3 -m pip install --quiet 'uvicorn[standard]>=0.52.3' 'fastapi>=0.141.1' || return 1
  fi
  uvicorn_available python3
}

if ! ensure_backend_deps; then
  log "启动失败：后端依赖不可用，请先执行 bash scripts/cloud-dev-setup.sh"
  warn "诊断：$(python3 -V 2>&1 || true)"
  warn "诊断：$(python3 -m pip show uvicorn 2>&1 | head -n 2 || true)"
  exit 1
fi

# ---------------------------------------------------------------- 启动 / 复用
start_backend() {
  log "Starting Primer3 Workbench on $HOST:$PORT"
  nohup $UVICORN primer3.web:create_app --factory --host "$HOST" --port "$PORT" \
    >"$LOG" 2>&1 &
  echo $! >"$PID_FILE"
}

# Reuse a still-running server so re-clicking the cloud-dev button is instant.
if curl -sf "http://127.0.0.1:$PORT/api/v1/health" >/dev/null 2>&1; then
  log "Primer3 Workbench is already serving on port $PORT"
else
  start_backend
fi

# 失败收尾：打印后端日志 + 可操作提示，避免平台只见一行返回码。
fail_with_logs() {
  log "$1"
  if [[ -f "$LOG" ]]; then
    tail -n 40 "$LOG" >&2 || true
  else
    warn "日志文件 $LOG 不存在，后端可能压根没起来"
  fi
  exit 1
}

ready=0
for _ in $(seq 1 120); do
  if curl -sf "http://127.0.0.1:$PORT/api/v1/ready" >/dev/null 2>&1; then
    ready=1
    break
  fi
  if ! kill -0 "$(cat "$PID_FILE" 2>/dev/null)" 2>/dev/null \
     && [[ "$ready" -eq 0 ]] && ! curl -sf "http://127.0.0.1:$PORT/api/v1/health" >/dev/null 2>&1; then
    fail_with_logs "Backend exited early; last log lines:"
  fi
  sleep 1
done

if [[ "$ready" -ne 1 ]]; then
  fail_with_logs "Backend did not become ready in time; last log lines:"
fi

# 仅预览模式（onlyPreview）是 beta 能力，平台**不支持代理**：
# CNB_VSCODE_PROXY_URI 在该模式下不生效，因此不能把它当唯一的访问地址。
# 兼容处理：变量存在且在标准开发模式时用它拼出外部 URL，否则回退本机地址 ——
# 仅预览模式下真正的访问入口由平台在探测到 8686 监听后自动打开。
PROXY_URI="${CNB_VSCODE_PROXY_URI:-}"
if [[ -n "$PROXY_URI" ]]; then
  URL="${PROXY_URI//\{\{port\}\}/$PORT}"
else
  URL="http://127.0.0.1:$PORT/"
  log "CNB_VSCODE_PROXY_URI 未设置（仅预览模式正常现象），平台将自动打开预览页面"
fi

cat <<INFO

========================================================================
 Primer3 Workbench 已就绪
========================================================================
 访问地址   : $URL
 本机地址   : http://127.0.0.1:$PORT/
 数据目录   : $PRIMER_DATA_DIR
 运行日志   : $LOG
 API 文档   : ${URL%/}/docs

 预览页面由平台自动打开；如需 SSH/IDE，请改用标准云开发模式。
 停止服务   : kill \$(cat $PID_FILE)
========================================================================

INFO

log "Preview service is ready"
