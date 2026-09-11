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
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PORT="${PRIMER_PREVIEW_PORT:-8686}"
HOST="${PRIMER_PREVIEW_HOST:-0.0.0.0}"
LOG="${PRIMER_PREVIEW_LOG:-/tmp/primer-workbench-preview.log}"
UVICORN="${PRIMER_UVICORN:-python3 -m uvicorn}"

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

# Reuse a still-running server so re-clicking the cloud-dev button is instant.
if curl -sf "http://127.0.0.1:$PORT/api/v1/health" >/dev/null 2>&1; then
  log "Primer3 Workbench is already serving on port $PORT"
else
  log "Starting Primer3 Workbench on $HOST:$PORT"
  nohup $UVICORN primer3.web:create_app --factory --host "$HOST" --port "$PORT" \
    >"$LOG" 2>&1 &
  echo $! >/tmp/primer-workbench-preview.pid
fi

ready=0
for _ in $(seq 1 120); do
  if curl -sf "http://127.0.0.1:$PORT/api/v1/ready" >/dev/null 2>&1; then
    ready=1
    break
  fi
  if ! kill -0 "$(cat /tmp/primer-workbench-preview.pid 2>/dev/null)" 2>/dev/null \
     && [[ "$ready" -eq 0 ]] && ! curl -sf "http://127.0.0.1:$PORT/api/v1/health" >/dev/null 2>&1; then
    log "Backend exited early; last log lines:"
    tail -n 40 "$LOG" >&2 || true
    exit 1
  fi
  sleep 1
done

if [[ "$ready" -ne 1 ]]; then
  log "Backend did not become ready in time; last log lines:"
  tail -n 40 "$LOG" >&2 || true
  exit 1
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
 停止服务   : kill \$(cat /tmp/primer-workbench-preview.pid)
========================================================================

INFO

log "Preview service is ready"
