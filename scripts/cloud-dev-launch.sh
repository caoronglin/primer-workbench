#!/usr/bin/env bash
# 云原生开发「仅预览模式」的 launch 入口（Prepare 阶段执行）。
#
# 运行环境（重要，2026-09-12 事故结论）：`options.launch` 在 **Prepare 阶段、
# 且早于 stages** 执行。
#   * 此时 stages 还没跑，workspace 里既没有 .venv、也没有 workspace 的原始
#     代码；build 容器的工作目录是 /workspace，而 stages 的工作目录是
#     $CNB_BUILD_WORKSPACE（形如 /yyds/<sn>/workspace），两者靠 overlay /
#     copy-on-write 同步。
#   * 因此 launch **不能**假设 `scripts/cloud-dev-*.sh` 一定可读（实测会读到
#     空/半成品内容，构建 cnb-578-1k29q9kq8 即因此报
#     `未找到 workspace 虚拟环境` 并让整条流水线在 Prepare 阶段失败），
#     **更不能**在这里启动后端服务：服务进程会随 Prepare 结束而消失，
#     平台随后探测 8686 只会得到 failed to connect，stages 也一并被跳过。
#
# 结论：launch 只做两件事 —— 「可读性探测」+「正常退出」，把环境准备与真正
# 的启动都留给 stages（见 .cnb.yml 的 `$: vscode:` 段落）：
#   1. launch（本脚本）：不依赖任何 workspace 文件，打印诊断并 exit 0；
#   2. stages：cloud-dev-setup.sh 装依赖、cloud-dev-start.sh 启动并自检 8686。
# 这样 Prepare 不再失败，stages 才会被执行。
set -u

ROOT="$(cd "$(dirname "$0")/.." 2>/dev/null && pwd || printf '%s' "${CNB_BUILD_WORKSPACE:-/workspace}")"

log() { printf '==> %s\n' "$*"; }

log "[cloud-dev] launch 阶段（Prepare，早于 stages）：只做可读性探测，不启动服务"

# 诊断性探测，全部允许失败；不建议在这里做任何「必须成功」的动作。
if [ -r "$ROOT/scripts/cloud-dev-setup.sh" ]; then
  log "[cloud-dev] workspace 已可见：$ROOT（剩余准备交给 stages）"
else
  log "[cloud-dev] workspace 尚未同步完成：$ROOT（正常现象，stages 会准备环境）"
fi

log "[cloud-dev] 服务启动与 8686 自检由 stages 的 scripts/cloud-dev-start.sh 负责"
log "[cloud-dev] launch 正常退出，交给 stages"

exit 0
