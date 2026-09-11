#!/usr/bin/env bash
# 云原生开发「仅预览模式」的 stage 脚本：准备运行环境并交给 preview launcher。
#
# 运行环境：CNB 云原生开发（vscode 事件）的 **stages** 容器。
# 平台对 onlyPreview 的支持是「单个 launch 命令」——docs.cnb.cool 的完整示例
# 里 `services[].options.launch` 与 `stages[].script` 是并列的，不存在
# “launch 指向某个 stage”的写法。因此这里用同一份配置声明 launcher、由
# `scripts/cloud-dev-diagnose.sh` 兜底把失败说清楚：
#
#   1. `.cnb.yml` 声明容器 docker.image，使 stages 与 launch 处于同一形态；
#   2. 本 stage 以 `exec` 把当前 shell 交给 `scripts/cloud-dev-start.sh`，
#      由它激活 workspace 里的 .venv 并启动/校验服务；
#   3. 平台的 launch 探测随后直接看到 8686 已就绪，无需再装任何依赖。
#
# 之所以要「先 exec 启动、再单独准备」，是因为平台的 Prepare 阶段不执行
# stages：launch 一旦以非 0 退出，整条流水线立刻失败，连 stages 都不会跑。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "==> [cloud-dev] stages 已就绪，交给 scripts/cloud-dev-start.sh"
echo "==> [cloud-dev] workspace=$ROOT"

# 依赖缺失等异常统一由 launcher 判定并打印诊断。
exec bash scripts/cloud-dev-start.sh
