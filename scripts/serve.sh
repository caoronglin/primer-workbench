#!/usr/bin/env bash
# Primer Web 服务的启动 / 停止 / 状态入口。
#
# 默认监听 127.0.0.1:8000：服务没有内建认证（见 SECURITY.md），
# Settings 的 web_host 默认也是 loopback，只绑 loopback 时同网段其它机器会连不上，
# 但那是运维方该显式决定的事。需要局域网/容器/反代访问时设 PRIMER_WEB_HOST=0.0.0.0。
#
# 用法：
#   scripts/serve.sh start      # 后台常驻（setsid + nohup），写 PID 与日志
#   scripts/serve.sh status     # 端口 / PID / health / ready
#   scripts/serve.sh logs [n]   # 打印最后 n 行日志（默认 60）
#   scripts/serve.sh restart
#   scripts/serve.sh stop
#
# 环境变量（调用前覆盖）：
#   PRIMER_WEB_HOST    监听地址，默认沿用 Settings 的 127.0.0.1
#   PRIMER_SERVE_HOST  PRIMER_WEB_HOST 的旧名，优先级更低，仅为兼容旧脚本
#   PRIMER_WEB_PORT    端口，默认沿用 Settings 的 8000
#   PRIMER_SERVE_PORT  PRIMER_WEB_PORT 的旧名，优先级更低，仅为兼容旧脚本
#   PRIMER_DATA_DIR     默认 <repo>/primer-data
#   PRIMER_SERVE_LOG    默认 <repo>/logs/serve.log
#   PRIMER_SERVE_PID    默认 <repo>/.primer-web-nohup.pid
#   PRIMER_BIN          默认 <repo>/.venv/bin/primer
#   PRIMER_SERVE_WAIT   启动后等待健康的秒数，默认 60
#
# 注意：host / port 不再无条件转成 `--host` / `--port`：命令行 flag 的优先级高于
# 环境变量，一旦在这里写死，用户在 .env 里设的 PRIMER_WEB_HOST 就永远不生效。
# 只有显式设置过才传，让 Settings 的默认值和 .env 都能起作用。
#
# 注意：脚本靠 setsid + nohup 让服务脱离调用它的 shell，因此在宿主 shell
# （或 systemd user service）下运行才能得到长期存活的进程。若在命令返回时会
# 回收整个进程组的沙箱里运行，进程会随那次调用一起消失——这不是脚本的问题。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

# 空值视为未设置：.env 里的空行不该悄悄改掉监听地址。
HOST="${PRIMER_WEB_HOST:-${PRIMER_SERVE_HOST:-}}"
PORT="${PRIMER_WEB_PORT:-${PRIMER_SERVE_PORT:-}}"
DATA_DIR="${PRIMER_DATA_DIR:-$ROOT/primer-data}"
LOG_FILE="${PRIMER_SERVE_LOG:-$ROOT/logs/serve.log}"
PID_FILE="${PRIMER_SERVE_PID:-$ROOT/.primer-web-nohup.pid}"
PRIMER_BIN="${PRIMER_BIN:-$ROOT/.venv/bin/primer}"
WAIT_SECONDS="${PRIMER_SERVE_WAIT:-60}"
LOG_DIR="$(dirname "$LOG_FILE")"
# 端口在 shell 侧（占用检查、健康检查）需要具体数字：PORT 留空时用 Settings 的默认。
EFFECTIVE_PORT="${PORT:-8000}"
# 必须在 EFFECTIVE_PORT 赋值之后拼 URL：set -u 下先用会报未绑定变量。
HEALTH_URL="http://127.0.0.1:${EFFECTIVE_PORT}/api/v1/health"
READY_URL="http://127.0.0.1:${EFFECTIVE_PORT}/api/v1/ready"
DISPLAY_HOST="${HOST:-127.0.0.1（Settings 默认）}"
PID_DIR="$(dirname "$PID_FILE")"

log()  { printf '==> %s\n' "$*"; }
fail() { printf 'error: %s\n' "$*" >&2; exit 1; }

# 端口占用者的 PID。`ss -p` 需要权限才能看到别人的进程，取不到时返回空。
port_pid() {
  ss -ltnp 2>/dev/null | awk -v p=":${EFFECTIVE_PORT}" '
    $4 ~ p { if (match($0, /pid=[0-9]+/)) { print substr($0, RSTART + 4, RLENGTH - 4); exit } }'
}

port_listening() { [ -n "$(port_pid)" ] || ss -ltn 2>/dev/null | grep -q ":${EFFECTIVE_PORT}\b"; }

recorded_pid() { [ -f "$PID_FILE" ] && cat "$PID_FILE" 2>/dev/null || true; }

is_running() {
  local pid; pid="$(recorded_pid)"
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}

wait_ready() {
  local deadline=$((SECONDS + WAIT_SECONDS))
  while [ "$SECONDS" -lt "$deadline" ]; do
    curl -fsS -m 3 -o /dev/null "$HEALTH_URL" 2>/dev/null && return 0
    sleep 1
  done
  return 1
}

cmd_status() {
  local pid holder
  pid="$(recorded_pid)"
  holder="$(port_pid)"

  printf '%-10s %s\n' 'bind'    "${DISPLAY_HOST}:${EFFECTIVE_PORT}"
  printf '%-10s %s\n' 'data dir' "${DATA_DIR}"
  printf '%-10s %s\n' 'pid file' "${PID_FILE}$([ -f "$PID_FILE" ] && echo " (pid ${pid:-?})" || echo ' (none)')"
  printf '%-10s %s\n' 'listener' "$(port_listening && echo "LISTEN${holder:+ (pid ${holder})}" || echo 'none')"

  if curl -fsS -m 5 -o /dev/null "$HEALTH_URL" 2>/dev/null; then
    printf '%-10s %s\n' 'health' '200'
    curl -fsS -m 8 "$READY_URL" 2>/dev/null | "$ROOT/.venv/bin/python" -c '
import json, sys
d = json.load(sys.stdin)
checks = " ".join("%s=%s" % (k, "ok" if v else "FAIL") for k, v in (d.get("checks") or {}).items())
print("ready      %s  %s  engine=%s" % (d.get("status"), checks, (d.get("engine") or {}).get("type")))' 2>/dev/null \
      || printf '%-10s %s\n' 'ready' '(无法解析 /api/v1/ready)'
  else
    printf '%-10s %s\n' 'health' 'unreachable'
  fi
}

cmd_start() {
  [ -x "$PRIMER_BIN" ] || fail "找不到可执行入口 $PRIMER_BIN（先按 AGENTS.md 建好 .venv）"

  if is_running; then
    log "已在运行（pid $(recorded_pid)），不重复启动"
    cmd_status
    return 0
  fi

  # 必须按「端口是否在监听」判断，而不是按 PID：容器/沙箱里 `ss -p` 常拿不到
  # 别人的 PID，只看 PID 会漏判占用，接着新进程撞端口退出，而 wait_ready 又会
  # 把旧服务的 200 当成自己的成功（实测：日志 Errno 98 + 误报「就绪」）。
  if port_listening; then
    local holder; holder="$(port_pid)"
    fail "端口 ${EFFECTIVE_PORT} 已在监听${holder:+（pid ${holder}）}；先 stop，或改用 PRIMER_WEB_PORT"
  fi

  mkdir -p "$LOG_DIR" "$DATA_DIR" "$PID_DIR"
  log "启动 primer-web ${DISPLAY_HOST}:${EFFECTIVE_PORT}（数据目录 ${DATA_DIR}）"
  log "日志 ${LOG_FILE}"

  # 用数组而不是 ${HOST:+--host "$HOST"}：后者不会按期望分词，且会在 HOST 含空格
  # 时拼错。数组先放一个必选 flag，保证它在任何 bash 版本下都非空
  # （bash < 4.4 在 set -u 下展开空数组会报 unbound variable）。
  local -a bind_args=(--no-browser)
  [ -n "$HOST" ] && bind_args+=(--host "$HOST")
  [ -n "$PORT" ] && bind_args+=(--port "$PORT")

  PRIMER_DATA_DIR="$DATA_DIR" \
    setsid nohup "$PRIMER_BIN" "${bind_args[@]}" \
    >>"$LOG_FILE" 2>&1 </dev/null &
  local launcher=$!

  # setsid 只在需要时 fork 一次：$! 还活着就说明它就是服务本体，直接记下；
  # 否则（父已退出，或容器里 `ss -p` 看不到别人 PID）做一次很短的兜底反查，
  # 拿不到就留空——stop 时会退化为「按端口提示」，不会误杀。
  local pid='' _
  if kill -0 "$launcher" 2>/dev/null; then
    pid="$launcher"
  else
    for _ in $(seq 1 10); do
      pid="$(port_pid)"
      [ -n "$pid" ] && break
      sleep 0.5
    done
  fi
  if [ -n "$pid" ]; then
    echo "$pid" > "$PID_FILE"
  else
    log "未能确定 PID（本环境看不到监听者），PID 文件留空；停止时请用 stop 或按端口处理"
  fi

  if wait_ready; then
    log "就绪${pid:+（pid $pid）}"
    cmd_status
  else
    fail "${WAIT_SECONDS}s 内未通过健康检查，检查日志：$LOG_FILE"
  fi
}

cmd_stop() {
  local pid; pid="$(recorded_pid)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    log "停止 pid ${pid}"
    kill "$pid" 2>/dev/null || true
    local _
    for _ in $(seq 1 30); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.5
    done
    if kill -0 "$pid" 2>/dev/null; then
      log '优雅退出超时，发送 SIGKILL'
      kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$PID_FILE"
    log '已停止'
    return 0
  fi

  rm -f "$PID_FILE"
  if port_listening; then
    local holder; holder="$(port_pid)"
    log "PID 文件无有效进程；但端口 ${EFFECTIVE_PORT} 仍在监听${holder:+（pid ${holder}）}——非本脚本启动，未动它"
    return 1
  fi
  log '没有在运行的服务'
}

cmd_logs() {
  [ -f "$LOG_FILE" ] || fail "还没有日志：$LOG_FILE"
  tail -n "${1:-60}" "$LOG_FILE"
}

case "${1:-status}" in
  start)   cmd_start ;;
  stop)    cmd_stop ;;
  restart) cmd_stop || true; cmd_start ;;
  status)  cmd_status ;;
  logs)    shift; cmd_logs "${1:-60}" ;;
  *)       fail "未知子命令 '$1'（可用：start | stop | restart | status | logs）" ;;
esac
