# 文档索引

> 当前状态：2026-10-09 主线已发布 **v3.9.0**（Linux/Windows/macOS x86_64 三平台、6 个文件且 CI 全绿）；早期文档保留其历史日期，不代表当前状态。本轮新建的简约平台路线图与代码审计处于 **计划/PR 验收中**，不能当作新增功能已完成。
> 状态口径：`参考` 当前有效；`已实施` 已落地并有验证记录；`历史` 保留为证据，不指导施工；
> `已被取代` 由其它文档接替；`开放` 仍有未完成事项。

## 入口

| 文档 | 状态 | 说明 |
|---|---|---|
| [../README.md](../README.md) | 参考 | 安装、配置、API、开发与发布入口 |
| [../plan.md](../plan.md) | 开放 | 第二轮 Batch A/B/C/D 已实施；§10 复核已执行（含区域序列化缺陷修复），§11 完整发布门禁已随 3.8.5 通过；开放项为 §7 真实浏览器/压测/长驻等尚未验证项；旧 CI 计费阻塞已随 v3.9.0 发布解除（历史记录保留） |
| [../AGENTS.md](../AGENTS.md) | 参考 | Agent/贡献者协作约定与门禁命令 |

## 当前演进计划（简约优先）

| 文档 | 状态 | 内容 |
|---|---|---|
| [roadmap/2026-10-09-platform-design.md](roadmap/2026-10-09-platform-design.md) | **设计** | 现有功能复用、科研新功能备选与最小 MVP |
| [roadmap/2026-10-09-PLAN.md](roadmap/2026-10-09-PLAN.md) | **计划** | 硬性约束、分阶段验收、执行边界、回滚、CI/CD 门禁 |
| [optimization/2026-10-09-code-audit-ci-gates.md](optimization/2026-10-09-code-audit-ci-gates.md) | **静态审查 + PR 实施中** | 现有代码问题、真正冒烟/消融定义与验收范围 |
| [agents/primer-workbench-system-prompt.md](agents/primer-workbench-system-prompt.md) | **可用提示词** | PI / Claude Code / Codex 的简约执行规则 |
| [agents/subagent-policy.md](agents/subagent-policy.md) | 约束 | 只读优先、最多两名并行、不可嵌套、写入路径独占与主 Agent 验收 |

## 架构与参考

| 文档 | 状态 | 说明 |
|---|---|---|
| [project-architecture.md](project-architecture.md) | 参考 | 目录职责、FASTA 索引、BLAST/Bowtie 流程 |
| [architecture/overview.md](architecture/overview.md) | 参考 | 总体架构 |
| [architecture/backend.md](architecture/backend.md) | 参考 | 后端分层 |
| [architecture/frontend.md](architecture/frontend.md) | 参考 | 前端结构 |
| [architecture/visual-guide.md](architecture/visual-guide.md) | 当前结构图 | 两份可编辑 Mermaid + SVG 的运行架构和质量门禁示意 |
| [api/openapi.md](api/openapi.md) | 参考 | REST API 摘要；历史字段可能遗漏，以运行时 API 为准 |
| [api/runtime-contract.md](api/runtime-contract.md) | 静态复核 | 基于当前路由和 Schema 的真实 API/前端边界、错误码与已知契约缺口 |
| [api/backend-reference.md](api/backend-reference.md) | 参考 | 后端函数 / v1 端点 / Pydantic 模型 / Settings 参考（AST 生成，逐条 `file:line` 来源）；由 `scripts/docgen_backend_reference.py` 刷新 |
| [bowtie-primer-specificity.md](bowtie-primer-specificity.md) | 参考 | Bowtie 打分规则的文献与案例依据 |
| [repository-cleanup.md](repository-cleanup.md) | 历史 | 2026-09 仓库清理记录 |

## 操作与用户指南

| 文档 | 状态 | 说明 |
|---|---|---|
| [operations/development.md](operations/development.md) | 参考 | 开发环境、配置优先级与测试命令 |
| [operations/ci-cd.md](operations/ci-cd.md) | 参考 | GitHub Actions 与 CNB 流水线 |
| [operations/packaging.md](operations/packaging.md) | 参考 | Docker 与便携包 |
| [operations/large-files.md](operations/large-files.md) | 参考 | 大文件上传与索引 |
| [operations/capacity-and-runtime.md](operations/capacity-and-runtime.md) | 参考 | 单进程约束、并发上限、thermo 锁、磁盘/内存预算与资源经验值 |
| [operations/release-readiness.md](operations/release-readiness.md) | 参考 | 发布门禁与清单 |
| [user-guide/primer-design.md](user-guide/primer-design.md) | 参考 | 引物设计操作 |
| [../frontend/src/features/results/UsagePage.jsx](../frontend/src/features/results/UsagePage.jsx) | 参考 | 内置中英文使用帮助：快速上手、功能检索、科学证据、坐标转换与问题排查（`#/usage`） |
| [user-guide/genome-promoter.md](user-guide/genome-promoter.md) | 参考 | 基因组与启动子 |

## 图标与界面设计

| 文档 | 状态 | 内容 |
|---|---|---|
| [optimization/2026-10-09-caoslab-icon-design.md](optimization/2026-10-09-caoslab-icon-design.md) | **设计/未上线** | 基于曹帅课题组作物驯化、遗传与表观遗传研究的 D509 ICON，含 SVG 概念稿和视觉消融方案 |
| [optimization/2026-10-09-minimal-layout-review.md](optimization/2026-10-09-minimal-layout-review.md) | PR 待验收 | 既有单设计、批量、模板库的最小响应式布局；明确不改变风格 |
| [optimization/2026-10-09-doc-audit.md](optimization/2026-10-09-doc-audit.md) | **已执行静态审查** | 查验架构、API、发布信息、图标应用位置、文档真值和待验证边界 |

## 优化文档（`docs/optimization/`)

| 文档 | 状态 | 说明 |
|---|---|---|
| [2026-10-09-usage-help-refresh.md](optimization/2026-10-09-usage-help-refresh.md) | 已实施，CI 复验中 | 内置使用帮助重写：中英文、搜索/链接、科学证据与坐标、FAQ；源代码测试和资源同步边界 |
| [2026-10-09-core-flow-audit.md](optimization/2026-10-09-core-flow-audit.md) | 待验证 | 默认 BLAST 预期目标坐标丢失、Bowtie 权威回退误报、目录扫描无界修复；新增坐标、特异性、CI/发布和容器回归，最新 CI/真实 BLAST 发布门禁待验收 |
| [2026-09-17-batch-a-verification.md](optimization/2026-09-17-batch-a-verification.md) | 已实施 | 第二轮 CORS / 空目录配置修复：527 passed，3 skipped；真实浏览器未验证 |
| [2026-09-17-batch-b-verification.md](optimization/2026-09-17-batch-b-verification.md) | 已实施 | 第二轮 413 CORS / 导出公式转义 / 请求长度上限：554 passed，3 skipped |
| [2026-09-17-batch-c-verification.md](optimization/2026-09-17-batch-c-verification.md) | 已实施 | 第二轮 保留策略 / 目录权限 / Cookie 与日志 / Compose 加固：576 passed，3 skipped；容器未验证 |
| [2026-09-17-batch-d-gapped-verification.md](optimization/2026-09-17-batch-d-gapped-verification.md) | 已实施 | 第二轮 BLAST/gapped 判据与“以 BLAST 为准”裁决；B1 期望值已更新，真实 Bowtie 1.3.1 与 BLAST+ 2.17.0+ 复测通过 |
| [2026-09-24-blast-only-specificity-scoring.md](optimization/2026-09-24-blast-only-specificity-scoring.md) | 已实施；静态检查、定向测试与真实引擎运行均已接续验证（2026-09-26 更新） | 特异性计分统一由全基因组 BLAST 驱动；Bowtie 与模板内筛查保留为证据，不参与计分 |
| [2026-09-25-upload-index-readability.md](optimization/2026-09-25-upload-index-readability.md) | 已实施，定向验证通过；发布门禁未完成 | 4 MiB 分片、取消清理、BLAST 索引按需策略及页面字体可读性 |
| [2026-09-25-workspace-revalidation.md](optimization/2026-09-25-workspace-revalidation.md) | 已执行 | plan §10 复核：隔离检出 600 passed + 工作区合并 606 passed、真实引擎基准 15 passed、浏览器验收与进程内边界检查；修复设计区域序列化缺陷；Docker/跨源浏览器/429 实压仍未验证 |
| [2026-09-25-release-3.8.0.md](optimization/2026-09-25-release-3.8.0.md) | 已发布 | v3.8.0 发布门禁（606 passed）、提交/标签已推送 origin、本机 loopback:8080 重新部署通过；Docker 镜像与 GitHub Release 便携包未验证 |
| [2026-09-25-release-3.8.1.md](optimization/2026-09-25-release-3.8.1.md) | 已发布 | 甲基化后端测试 22 项补齐 + 侧边栏「历史记录」归档入口；门禁 628 passed / 前端 189 tests；MSP 严格匹配与低复杂度模板性能限制已如实记录 |
| [2026-09-25-release-3.8.2.md](optimization/2026-09-25-release-3.8.2.md) | 已发布 | 改名 D509引物设计平台、下拉框单一风格（18 个 select 实测唯一风格）、基因区默认展开+分页、特异性报告数量告警改为按返回候选判定；门禁 628 passed / 前端 192 tests |
| [2026-09-25-release-3.8.3.md](optimization/2026-09-25-release-3.8.3.md) | 已发布 | 候选卡片默认折叠（只留模板证据+关键热力学）、下拉字体钉死 15px（修「图谱窗口」10px 根因）、截断证据在可判定非特异时给出 fail 裁决；门禁 628 passed / 前端 194 tests；候选列表合并方案待所有者确认 |
| [2026-09-25-release-3.8.4.md](optimization/2026-09-25-release-3.8.4.md) | 已发布（本地） | 方案 B：基因窗口主图绘制全部候选（选中高亮、可点击切换、整行命中区），移除图谱下方候选列表；门禁 628 passed / 前端 193 tests；GitHub 便携包未产出（CI 计费阻塞） |
| [2026-09-25-release-3.8.5.md](optimization/2026-09-25-release-3.8.5.md) | 已发布（本地） | 全站下拉统一为共享 listbox（含 `aria-activedescendant` / 方向键 / Enter 键盘导航修复）、侧边栏默认折叠；门禁 628 passed / 前端 201 tests；GitHub Actions 因计费未运行（便携包/Release 未产出） |
| [current-baseline-2026-09-15.md](optimization/current-baseline-2026-09-15.md) | 参考 | 当前 HEAD 的测试、构建与扫描基线 |
| [2026-09-15-audit-execution.md](optimization/2026-09-15-audit-execution.md) | 已实施 | Batch -1 → 3 执行记录与未验证项 |
| [phase-3-verification.md](optimization/phase-3-verification.md) | 已实施 | 2026-09-10 增量实施与验证记录（C01–C08） |
| [phase-3-closeout-plan.md](optimization/phase-3-closeout-plan.md) | 已实施 | 收尾方案，已由验证记录确认 |
| [phase-2-reliability-and-performance.md](optimization/phase-2-reliability-and-performance.md) | 历史 | 第二阶段设计基线，由 phase-3 接续 |
| [phase-2-verification.md](optimization/phase-2-verification.md) | 历史 | 第二阶段验证记录 |
| [pi-agent-optimization-contract.md](optimization/pi-agent-optimization-contract.md) | 历史 | 原始硬约束（第 3 节红线仍有效），已被 phase-2/3 接续 |
| [gene-preview-interaction-spec.md](optimization/gene-preview-interaction-spec.md) | 已被取代 | 交互规格，轨道合并部分由合并轨道设计与 v3.7.2 取代 |
| [gene-preview-merged-tracks-design.md](optimization/gene-preview-merged-tracks-design.md) | 已实施 | 合并轨道设计，随 v3.7.2 发布 |
| [implementation-plan.md](optimization/implementation-plan.md) | 历史 | v3.6.0 整合施工方案 |
| [full-stack-accuracy-plan.md](optimization/full-stack-accuracy-plan.md) | 开放 | B1/B2/B3 证据链；B2 部分覆盖，B3 未建 |
| [parameter-calibration.md](optimization/parameter-calibration.md) | 参考 | 参数校准依据；改动科学参数前必读 |
| [remaining-gaps.md](optimization/remaining-gaps.md) | 开放 | 已核实未完成项（2026-09-26 复核：gapped/samtools/CI 预算门禁已闭环或已由决策关闭；剩余 k-mer 预筛、B3 湿实验、IMA 连接器、BED 坐标回归） |
| [w8-verification.md](optimization/w8-verification.md) | 历史 | 2026-08-29 本机验证记录 |

## 维护规则

1. 新增优化文档必须在文件头部写明 `日期 / 状态 / 基线提交`，并在此索引登记。
2. 方案完成后先写验证文件，再回写方案状态；不要用"尚未实施"覆盖已完成的验证记录。
3. 被取代的文档保留历史证据，标记 `已被取代` 并说明接替文档；不要直接删除。

- [2026-10-09 前端证据与多并发改进](optimization/2026-10-09-ui-concurrency-evidence.md)：BLAST 权威性、未完成结果展示、错峰轮询、重复提交并发回归。
