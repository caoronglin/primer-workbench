#!/usr/bin/env bash
# 云原生开发失败诊断：在 Prepare 阶段的 failStages 里跑，只负责「把话说清楚」。
#
# 独立成一个无依赖脚本的原因：launch 失败时往往正是「依赖没装好」的时刻，
# 此时任何依赖（python / node / pip）都可能不可用，诊断脚本自身必须只用
# shell 内建 + coreutils 就能跑完。
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 0

echo "==> [cloud-dev] 云原生开发失败诊断（$CNB_BUILD_WEB_URL）"

if [ -s /tmp/primer-workbench-preview.log ]; then
  echo "--- 预览服务日志（/tmp/primer-workbench-preview.log 末 60 行）"
  tail -n 60 /tmp/primer-workbench-preview.log
else
  echo "--- 未发现 /tmp/primer-workbench-preview.log：后端进程可能根本没被拉起"
fi

echo "--- 解释器与依赖"
for py in "$ROOT/.venv/bin/python" python3 python; do
  if command -v "$py" >/dev/null 2>&1; then
    printf '%-32s %s\n' "$py" "$("$py" -V 2>&1)"
    "$py" -c 'import uvicorn, fastapi; print("   uvicorn/fastapi: OK")' 2>&1 | sed 's/^/   /'
    break
  fi
done

cat <<'HINT'

--- 常见原因与处理
1. `error: externally-managed-environment`（PEP 668）
   说明 pip 正在往平台托管的 Python 里写包。本仓库的依赖必须装进
   workspace 的 .venv，禁止使用 --break-system-packages 绕过。
2. `/usr/local/bin/python3: No module named uvicorn`
   说明 launch 容器里看不到 stages 装好的 .venv。请确认云原生开发段落
   声明了 `docker.image`，且 scripts/cloud-dev-setup.sh 与
   scripts/cloud-dev-start.sh 使用同一个解释器（.venv）。
3. 端口未就绪
   `options.launch` 要求业务服务监听 0.0.0.0:8686，且脚本必须自行退出。
4. `Preview startup detection timed out: ... port 8686`（Prepare 超时）
   说明平台在 8686 还没起来时就开始轮询了：仅预览模式的探测属于 Prepare
   阶段，而 stages 异步执行。必须确保 `$: vscode:` 的 stages **最后一项**
   是 `type: vscode:go`，用于把探测推迟到环境就绪之后。
   若 stages 显示 0ms / skipped，通常是探测超时后 stages 被取消所致。
HINT

exit 0
