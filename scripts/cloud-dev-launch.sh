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
#   2. stages：cloud-dev-serve.sh（setup 装依赖 → start 启动并自检 8686）；
#   3. stages 最后一项 `type: vscode:go`：把「进入开发环境」推迟到 stages 之后，
#      平台的 8686 探测才会等 stages 跑完再开始。
#
# 为什么第 3 条是必须的（2026-09-12 事故，构建 cnb-ef8-1k29qvmlm）：
#   仅预览模式下 8686 探测属于 **Prepare 阶段**，stages 是**异步**跑的。
#   不加 `vscode:go` 时，平台「进入开发环境」的时机是「prepare 完成后、
#   stages 执行前」，于是 launch 一退出就开始轮询 8686，而 stages 才刚开
#   始装依赖；准备耗时超过 ~200s 就会报
#     `Preview startup detection timed out: no service listening on port 8686`
#   并把 stages 一并取消（日志里 stages 全为 0ms/skipped）。
set -u

log() { printf '==> %s\n' "$*"; }

log "[cloud-dev] launch 阶段（Prepare，早于 stages）：只做可读性探测，不启动服务"
log "[cloud-dev] 环境准备与 8686 自检由 stages 的 scripts/cloud-dev-serve.sh 负责"
log "[cloud-dev] 8686 探测由 stages 末尾的 vscode:go 推迟到环境就绪之后"
log "[cloud-dev] launch 正常退出，交给 stages"

exit 0
