#!/usr/bin/env bash
# 云原生开发「仅预览模式」的 launch 入口（也用于手动验证）。
#
# 在 only-preview 模式下 CNB 把本脚本当作 `launch` 命令、以非守护（daemon:
# false）方式执行，随后轮询容器 8686 端口，就绪即打开预览页。因此：
#   * 业务服务必须监听 0.0.0.0:8686；
#   * 脚本自己确认端口就绪后要**主动退出**（业务转后台），否则平台超时失败；
#   * 任何一步非 0 退出都会让整条流水线在 Prepare 阶段报
#     "Preview launch script execution failed"，且 stages 被跳过。
#
# 关键：launch 是「执行于 stages 之后、但运行在平台自己的 shell 里」的进程。
# 它看不到 stages 的虚拟环境，只能靠 workspace 里落地的 .venv。因此这里
# 统一通过 `scripts/cloud-dev-env.sh` 选择解释器并修复 .venv 软链，绝不
# 使用平台托管的 python3（uv 管理 + EXTERNALLY-MANAGED，pip 会被 PEP 668 拒绝）。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PORT="${PRIMER_PREVIEW_PORT:-8686}"
HOST="${PRIMER_PREVIEW_HOST:-0.0.0.0}"
LOG="${PRIMER_PREVIEW_LOG:-/tmp/primer-workbench-preview.log}"
PID_FILE="${PRIMER_PREVIEW_PID_FILE:-/tmp/primer-workbench-preview.pid}"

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

# shellcheck source=scripts/cloud-dev-env.sh
. "$ROOT/scripts/cloud-dev-env.sh"

# ----------------------------------------------------------------- 解释器
# 1) 修复/导出 .venv（stages 可能在同一容器里建好；平台冷启动时不存在）；
# 2) 自检查不到 uvicorn 就明确失败，并把诊断交给 failStages。
if ! activate_venv; then
  warn "未找到 workspace 虚拟环境（预期 $ROOT/.venv）"
  warn "依赖由 stages 的 scripts/cloud-dev-setup.sh 安装；launch 无法写平台 Python（PEP 668）"
  printf '==> 启动失败：后端依赖不可用，请先执行 bash scripts/cloud-dev-setup.sh\n'
  warn "诊断：$(python3 -V 2>&1 || true)"
  exit 1
fi

PY="$(venv_python)"
if ! "$PY" -c 'import uvicorn, fastapi, pydantic' >/dev/null 2>&1; then
  warn "虚拟环境缺后端依赖：$PY"
  "$PY" -c 'import uvicorn' 2>&1 | head -n 2 >&2 || true
  printf '==> 启动失败：后端依赖不可用，请先执行 bash scripts/cloud-dev-setup.sh\n'
  exit 1
fi

# ----------------------------------------------------------------- 启动 / 复用
start_backend() {
  log "Starting Primer3 Workbench on $HOST:$PORT (interpreter: $PY)"
  nohup "$PY" -m uvicorn primer3.web:create_app --factory --host "$HOST" --port "$PORT" \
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
 解释器     : $PY
 数据目录   : $PRIMER_DATA_DIR
 运行日志   : $LOG
 API 文档   : ${URL%/}/docs

 预览页面由平台自动打开；如需 SSH/IDE，请改用标准云开发模式。
 停止服务   : kill \$(cat $PID_FILE)
========================================================================

INFO

log "Preview service is ready"
