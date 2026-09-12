#!/usr/bin/env bash
# 云原生开发（仅预览）的 stages 入口：先准备环境，再启动服务并自检 8686。
#
# 为什么把 setup 与 start 合并成一个 stages 项：
#   1. 保证「先装依赖、后起服务」的顺序，不必依赖 CI 的 stage 顺序语义；
#   2. launch 位于 Prepare（早于 stages）且不可靠，环境准备只能在 stages 做；
#   3. `|| exit 1` 使 stages 失败仍然抛出真实错误码，failStages 诊断照常触发。
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1

echo "==> [cloud-dev] stages: 准备环境（scripts/cloud-dev-setup.sh）"
bash scripts/cloud-dev-setup.sh || exit 1

echo "==> [cloud-dev] stages: 启动服务并自检 8686（scripts/cloud-dev-start.sh）"
exec bash scripts/cloud-dev-start.sh
