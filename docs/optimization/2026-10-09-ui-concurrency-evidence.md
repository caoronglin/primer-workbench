# 前端证据与多并发改进 — 2026-10-09

> 2026-10-16 状态复核：相关 PR #1/#14/#17 已于 2026-10-09 合并（GitHub API 已核实）；下文未合并/待验收措辞保留为历史过程。当前工作树验证见 `2026-10-16-closeout-and-gene-cds-verification.md`，历史 CI 不替代本轮门禁。

## 本次实查

- `screeningSummary.js` 原本将 Bowtie-only 当作已完成检测且接受 `failed` 等 BLAST 状态，可能误导结果展示。
- `ResultsPanel.jsx` 在 `isSpecificityPending` 时直接 `return null`，整个设计结果消失。
- 单任务及 batch 固定每 1500ms 查询，batch 请求不传 Query 的 AbortSignal；用户高速双击设计可在 React 状态更新前重复提交。
- 后端 `JobExecutor` 已有有界容量、资源类别、优先级、去重及取消，本轮保留已有调度方案，不擅自改变科学/资源参数。

## 变更

1. 全基因组“无脱靶”摘要仅在 BLAST+ 提供完整可评分证据时出现；Bowtie、仅本地模板、失败、队列、截断均有独立文案，截断但观测到脱靶时仅报告观测值。
2. BLAST 异步期间仍显示已生成候选；仅在 UI 显示层清除未验证候选的验证分数与推荐资格，不污染持久化原始结果。
3. job ID 稳定错峰；排队 4s、运行 2s，查询失败上限 20s 退避；batch fetch 支持 AbortSignal；取消后刷新队列状态。
4. 前端同步 ref 阻止同页面极速重复设计请求，finally 释放；**不构成跨会话/跨实例服务端幂等**。
5. 新增 Vitest 回归：BLAST 证据边界、候选预览与并发轮询。

## 验收和限制

- 提交后由 GitHub Actions 全量后端/前端/打包/Docker 质量门禁复核，CI 结果需另行记录。
- 待真实浏览器 Playwright 操作链、多用户真实压力、慢消费者、参考基因组 BLAST 科学 E2E、跨进程任务恢复与 P50/P95 测量。
- TanStack Query 文档：<https://tanstack.com/query/latest/docs/framework/react/guides/polling>；
  <https://tanstack.com/query/latest/docs/framework/react/guides/query-cancellation>。

## 并发重复提交回归

`test_concurrent_duplicate_submissions_share_one_slot` 使用 16 个同时进入的客户端线程对同 owner、同 dedupe key 进行请求；单 worker、零排队槽条件下期望只接受一个执行，其余共用任务。此测试验证单进程并发准入，不等于分布式压测。

## CI 纠错记录

- 首轮前端测试误将 `specific: false` 但计数不足的 BLAST 报告期望为 `incomplete`；已细分证据不足与纯未检测。
- 结果面板集成测试的数据样本本身含 Bowtie 报告；BLAST 排队时正确状态为 `auxiliary_only`，不能错误期待没有辅助证据的 `not_screened`。
- 16 线程队列回归导入顺序不符合 Ruff I001，已调整。
- 前端构建后生成的 `web_assets` 与仓库旧哈希文件不同，故增加隔离的受限资产同步 job：只允许仓库内特定 PR 分支，测试/build 持只读权限，写权限仅在不运行仓库脚本的下载/提交 job，且 PR head 变动即拒绝写入。CI 验收仍以最新提交结果为准。

## 运行证据（2026-10-09）

- `quality-baseline.yml`：<https://github.com/caoronglin/primer-workbench/actions/runs/37910396513>，源代码提交 `7010b87b4b16c6eff7b79e7d76967006ebe1677a`，完整 PR quality gate **success**。
- 后端 pytest `685 passed, 2 skipped, 1 warning`；真实 Bowtie 1.3.1 基准 `4 passed`，Ruff/版本/原生扩展通过。
- 前端 lint + `220 passed` / 32 test files，Vite build、bundle budget 通过；wheel/sdist 及 Docker 构建、health/ready/engine/design smoke 通过。
- 分离的 `Sync reviewed PR web assets` 成功，仅将 32 个资产中的变动提交到本 PR 分支：`bb4c4d1ab662d400f887e5a3cea6bdf128cb3a76`。该 GITHUB_TOKEN 自动提交本身不触发新 CI；需以后续人类文档提交触发的完整 run 证明包括静态资产的新 HEAD。
- 此记录只证明单进程并发逻辑及 CI 运行时冒烟；多用户长期负载、真实浏览器和全基因组 BLAST 仍**未验证**。
