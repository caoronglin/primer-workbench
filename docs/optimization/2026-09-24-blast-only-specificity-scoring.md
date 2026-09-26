# BLAST-only 特异性评分

> 日期：2026-09-24（2026-09-26 状态复核）
> 状态：**已实施；静态检查、定向测试与真实引擎运行均已接续验证**（见下方“验证与限制”的 2026-09-26 更新；证据：后端 628 passed、`tests/benchmark` 15 passed、前端 201 tests）
> 基线提交：`f0e6c7b`

## 目标与范围

自动设计的特异性分数、验证状态和候选重排只由全基因组 BLAST 报告决定。Bowtie 命中、Bowtie pair score 和局部模板筛查可以继续作为独立证据展示或导出，但不参与分数、通过/失败判定或候选资格。Primer3、Tm、GC、产物大小和热力学等既有综合评分分量保持不变。

此处的分数是排序启发式，不代表 PCR 成功概率，也没有通过实验数据校准。

## 评分规则

- 先要求 BLAST 报告有左右引物和扩增子计数证据。
- BLAST 报告缺失、失败、不可用、仍在运行、计数缺失或命中/产物被截断时，特异性分数为 `null`，验证状态保持未检测或待验证。
- 已完成报告中，任一侧无结合命中或没有有效成对扩增子时分数为 `0`。
- 若报告指定了期望目标但没有期望目标扩增子，分数为 `0`。
- 若报告指定了期望目标，但缺少完整且一致的 on/off-target 分类计数，分数为 `null`，避免把未分类产物错算成非目标产物。
- 其余报告统一使用：

  `unpaired_extra_binding_sites = max(0, left_hits - 1 - off_target_amplicons) + max(0, right_hits - 1 - off_target_amplicons)`

  `score = 100 / (1 + 2 × off_target_amplicons + 0.25 × unpaired_extra_binding_sites)`

  每个非目标产物最多抵扣左右各一个额外结合位点，避免产物和其配对命中重复扣分；剩余额外结合位点计入轻罚。

- 提供期望目标时，非目标扩增子数使用 BLAST 报告的 `off_target_amplicon_count`；未提供期望目标时，把唯一扩增子作为唯一性基准，额外产物按非目标产物扣分，不伪造 on-target 结论。
- 多个扩增子仍触发现有硬失败规则。报告的 `specific=false` 与唯一命中计数矛盾时不计分，避免旧数据矛盾被判成通过。
- BLAST 分数低于 45 时标记失败；45 至低于 70 时标记需复核；70 及以上才可按其它既有检查决定是否通过。
- 前端和后端使用相同公式、缺失状态和截断字段；BLAST 是唯一参与特异性分数的引擎。

## 影响文件

- `primer3/web/services/design_service.py`：BLAST 计分、后端综合分与验证状态。
- `frontend/src/features/primer-design/specificityRanking.js`：BLAST 报告解析、单引擎/合并报告重排。
- `docs/bowtie-primer-specificity.md`、`docs/project-architecture.md`、`docs/user-guide/primer-design.md`：更新自动评分的数据来源说明。
- `docs/README.md`：登记本记录。

## 验证与限制

- `python3 -m ruff check primer3/web/services/design_service.py` → exit 0（All checks passed）。
- `python3 -m py_compile primer3/web/services/design_service.py` → exit 0。
- 在 `frontend/` 执行 `node node_modules/eslint/bin/eslint.js 'src/**/*.{js,jsx}'` → exit 0。
- 在 `frontend/` 执行 `ESBUILD_BINARY_PATH=/tmp/primer-workbench-esbuild node node_modules/vite/bin/vite.js build` → exit 0（Vite 5.4.21，1677 modules）。构建使用复制到 `/tmp` 且可执行的 esbuild 文件，以适配 SMB 工作区权限。
- `node scripts/sync-web-assets.mjs` → exit 0，已同步 30 个资源。
- 资源一致性核对 → exit 0，`frontend/dist` 与 `primer3/web_assets` 的 32 个文件全部相同。
- `git diff --check` → exit 0。
- （记录当时）pytest、Vitest 与真实 BLAST 基因组运行未执行；因此当时没有声称测试套件通过或经验评分质量已校准。
- **2026-09-26 状态更新**：上述后续验证已执行。全量后端 628 passed（含 `tests/benchmark` 15 passed，真实 Bowtie 1.3.1 与 `scripts/prepare_tools.py` 准备的 BLAST+，0 skip），前端 28 files / 201 tests passed，3.8.5 发布门禁 exit 0。证据：[2026-09-25 复核记录](2026-09-25-workspace-revalidation.md)、[3.8.5 发布记录](2026-09-25-release-3.8.5.md)。经验评分质量仍未经湿实验校准，不得声称已校准。
- 回滚单元：本记录列出的 BLAST 计分代码和文档改动；不回退工作树中其它既有用户修改。
