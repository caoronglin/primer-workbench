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
# 关键：本脚本在 workspace 里落地 .venv 并通过 `scripts/cloud-dev-env.sh`
# 选择解释器，绝不使用平台托管的 python3（uv 管理 + EXTERNALLY-MANAGED，
# pip 会被 PEP 668 拒绝）。
#
# 就绪探测为什么不用 curl / wget（2026-09-12，构建 cnb-578-1k29q9kq8-001）：
#   预览容器镜像 python:3.14-slim 里**既没有 curl 也没有 wget**，原先的
#   `curl -sf` 恒为失败。后果是后端明明已经
#   `Application startup complete` + `Uvicorn running on 0.0.0.0:8686`，
#   脚本仍然空等到 120s 超时，报 "Backend did not become ready in time"
#   并以非 0 退出 —— 整个 stages 随之失败，预览页打不开。
#   现在探测统一走 .venv 解释器的 stdlib（urllib），零额外依赖。
#
# 另外，本脚本必须能被 POSIX shell（dash）执行：平台执行 stages 脚本用的是
#   /bin/sh。bash 专有语法会直接中断：
#     `${VAR//pat/rep}` → `sh: 1: Bad substitution`（退出码 2）
#     `[[ ... ]]`       → `sh: [[: not found`
#   因此地址拼接用 sed、条件判断用 [ ]。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PORT="${PRIMER_PREVIEW_PORT:-8686}"
HOST="${PRIMER_PREVIEW_HOST:-0.0.0.0}"
LOG="${PRIMER_PREVIEW_LOG:-/tmp/primer-workbench-preview.log}"
PID_FILE="${PRIMER_PREVIEW_PID_FILE:-/tmp/primer-workbench-preview.pid}"
READY_TIMEOUT="${PRIMER_PREVIEW_READY_TIMEOUT:-120}"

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

# ------------------------------------------------------- 就绪探测（零外部依赖）
# 镜像里没有 curl / wget，用 .venv 解释器的 stdlib 完成 HTTP 探测。
probe() {
  "$PY" - "$1" "$PORT" <<'PYEOF' >/dev/null 2>&1
import sys
import urllib.request

path, port = sys.argv[1], sys.argv[2]
url = f"http://127.0.0.1:{port}{path}"
with urllib.request.urlopen(url, timeout=5) as response:
    raise SystemExit(0 if response.status == 200 else 1)
PYEOF
}

# ----------------------------------------------------------------- 启动 / 复用
start_backend() {
  log "Starting Primer3 Workbench on $HOST:$PORT (interpreter: $PY)"
  nohup "$PY" -m uvicorn primer3.web:create_app --factory --host "$HOST" --port "$PORT" \
    >"$LOG" 2>&1 &
  echo $! >"$PID_FILE"
}

# Reuse a still-running server so re-clicking the cloud-dev button is instant.
if probe /api/v1/health; then
  log "Primer3 Workbench is already serving on port $PORT"
else
  start_backend
fi

# 失败收尾：打印后端日志 + 可操作提示，避免平台只见一行返回码。
fail_with_logs() {
  log "$1"
  if [ -f "$LOG" ]; then
    tail -n 40 "$LOG" >&2 || true
  else
    warn "日志文件 $LOG 不存在，后端可能压根没起来"
  fi
  exit 1
}

ready=0
i=0
while [ "$i" -lt "$READY_TIMEOUT" ]; do
  i=$((i + 1))
  if probe /api/v1/ready; then
    ready=1
    break
  fi
  # 后端进程已退出、且没有任何实例在服务：立刻失败，不空等超时。
  if ! kill -0 "$(cat "$PID_FILE" 2>/dev/null)" 2>/dev/null && ! probe /api/v1/health; then
    fail_with_logs "Backend exited early; last log lines:"
  fi
  sleep 1
done

if [ "$ready" -ne 1 ]; then
  fail_with_logs "Backend did not become ready in ${READY_TIMEOUT}s; last log lines:"
fi

# 仅预览模式（onlyPreview）是 beta 能力，平台**不支持代理**：
# CNB_VSCODE_PROXY_URI 在该模式下不生效，因此不能把它当唯一的访问地址。
# 兼容处理：变量存在且在标准开发模式时用它拼出外部 URL，否则回退本机地址 ——
# 仅预览模式下真正的访问入口由平台在探测到 8686 监听后自动打开。
PROXY_URI="${CNB_VSCODE_PROXY_URI:-}"
URL="http://127.0.0.1:$PORT/"
if [ -n "$PROXY_URI" ]; then
  # 兼容 dash：不用 bash 专有的 ${var//pat/rep}，改用 sed 替换 {{port}}。
  URL="$(printf '%s' "$PROXY_URI" | sed "s/{{port}}/$PORT/g")"
else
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
