# 消融 / 审计汇总（Wave 1）

- 日期：2026-09-26
- 状态：Wave 1 审计已闭环；Wave 2/3 修复已实施并通过门禁（2026-09-26 复核：pytest 643、ruff 0、前端 lint 0、vitest 213、build 0）。W2-*.out 为 0 字节空日志，不代表未实施；实施记录见 .ai-memory/20260926/daily.md 与提交 98cc2da 及后续。
- 基线提交：`e203250`
- 机器：Linux HPC20D509（共享/容器化，线程数受 cgroup 限制）
- 方法：5 个只读 subagent 并行审计（A1 后端 / A2 前端 / A3 特异性缺口 / A4 基线 / A5 UI 评审）+ captain 独立复核关键结论。
- 证据：`reports/A1..A5-*.md`、`logs/*`；captain 复核记录见 §4。

> 口径：`已确认` = 有 `path:line` 或命令证据；`环境` = 资源限制非代码缺陷；`待验证` = 需运行时/浏览器/压测。

## 1. 基线（A4 + captain 复核）

| 门禁 | 结果 |
|---|---|
| 后端 pytest | 627 passed / **1 环境失败** / 34 deselected / 0 skipped |
| 后端 ruff | 通过 exit 0 |
| 前端 lint | 通过 exit 0 |
| 前端测试 | 201 passed / 28 files |
| 前端 build | A4 判失败；**captain 复核：`GOMAXPROCS=1` 下 exit 0 通过（环境）** |

- 环境失败根因：cgroup 线程上限 → OpenBLAS/esbuild `pthread_create`/`newosproc` EAGAIN。
  - 证据：`OPENBLAS_NUM_THREADS=1` 下 `test_bowtie_build_serializes_concurrent_processes` 由 fail→pass（captain 复跑 1 passed）；`GOMAXPROCS=1 npm run build` exit 0。
- **34 个 legacy 测试**（`tests/test_web.py`，`pytestmark=pytest.mark.legacy` + `addopts=-m 'not legacy'`）默认不跑，旧 v1 表面不受 CI 保护。

## 2. 发现清单（合并去重，按严重度）

### P0
- **P0-1 「保存为模板」旅程断裂且两端孤立**（A5-1 / A2-P1-1 / A3-b）：
  - `PresetsPage.jsx` 存在、`/api/v1/presets` CRUD 与 hooks 均在，但未注册进 `PAGE_MAP`/`NAV_ITEMS`（`App.jsx:27-39`、`navigation.js:21-78` 无 `presets`）。
  - 粘贴/导入的模板序列**无任何保存端点**：`grep -rn 'from-sequence|save_template'` 空（captain 复核）。

### P1
- **P1-1 设计→特异性无数据衔接**，需手动重贴模板与引物（`SpecificityPage.jsx:306` 无 props；`App.jsx:128-130` 只传 `initialSequence/onSequenceChange`）。
- **P1-2 特异性页「引物对」局部检查无加载反馈**：`SpecificityPage.jsx:503` 已定义 `localPending`，但 `:695/:738` 写死 `specMutation.isPending`（pair 模式恒 false）。
- **P1-3 i18n 缺失键渲染原始 key**：`spec.bowtieScoredPairs`(`:157`)、`spec.bowtieWarningPairs`(`:158`)、`thermo.tmModel`(`ThermoPage.jsx:142`/`QualityReviewPage.jsx:476`，应为 `thermo.model`)。
- **P1-4 自定义 Tabs 缺 WAI-ARIA 键盘交互**（`components/ui/tabs.jsx`：无方向键/Home/End、无 `aria-controls`、无 roving tabindex）。
- **P1-5 错误呈现不一致**（弹窗 vs 行内）+ 硬编码英文文案/内联双语三元绕过 i18n。

### P2
- **P2-1 单引物设计仅最后一个候选计算错配/质量分**（`design_service.py:1264`，`:pair_count==0` 分支 `_apply_pair_score` 在循环外；A1 已复现 `9/10` 候选缺字段）。
- **P2-2 批量设计无单序列长度上限**，绕过单设计 1M 上限（`batch_service.py:144`；`batch.py` 无 `enforce_text_length`）。
- **P2-3 a11y：`FormField` 的 label 与控件未程序化关联**（大量调用点无 `id/htmlFor/aria-label`）。
- **P2-4 跨页死接线**：`QualityReviewPage` 期望 `initialLeft/initialRight` 但 App 从不传。
- **P2-5 死代码/陈旧文件**：`App.jsx.old`、13 个 `*.gz`、未引用 `SequencePrepPage.jsx`/`FeaturePlaceholder.jsx`、死 hooks。
- **P2-6 语义色硬编码绕过 token**；数据指标组件 5+ 处重复；9–10px 超小字号滥用；双栏左宽 340/440/480/520 不一致。

### P3
- `_rank_pairs` 排序键把 `pair_penalty=0` 当 `inf`（`design_service.py:786`）。
- 全基因组扫描左右引物截断标志共用一个布尔（`specificity_service.py:543-544`）。
- `local_data_service` 先全量 `rglob` 再截断（`:51`）。
- `JobService.event_stream` 死代码 + `get_event_loop()` 已弃用（`job_service.py:57-147`）。
- `nav.sequence-prep` 缺失键、Usage 页无侧栏项、原始后端错误透出等。

## 3. 关键覆盖盲区（A4 §5）
- 后端无测试：`job_service.py`（近似死代码）、`local_data_service.py`。
- 前端无测试：`SpecificityPage.jsx`、`QualityReviewPage.jsx`、`PrimerPositionMap.jsx`、`UsagePage.jsx`、`SequencePrepPage.jsx`、`useJobHistory.js`。

## 4. captain 独立复核（未验证即未完成）
| 结论 | 复核方式 | 结果 |
|---|---|---|
| PresetsPage 未注册 | `grep Presets frontend/src/app/*` | 空 → 已确认 |
| 无保存模板端点 | `grep -rn 'from-sequence\|save_template'` | 空 → 已确认 |
| A4 前端 build 失败属环境 | `GOMAXPROCS=1 npm run build` | exit 0 → 环境 |
| A4 bowtie 失败属环境 | `OPENBLAS_NUM_THREADS=1 pytest <case>` | 1 passed → 环境 |
| A1 design_service:1264 | 读源码 + A1 复现 | 已确认（静态+复现） |

## 5. Wave 2 计划（实现）
- **W2-BE1**：粘贴序列 → 模板端点（`POST /api/v1/genomes/from-sequence`）+ schema + 测试。
- **W2-BE2**：后端 P2/P3 修复（design_service 2 项、specificity 截断拆分、batch 限长、job_service 清理）+ 测试。
- **W2-FE1**：特异性/保存模板旅程 + PresetsPage 注册 + 补齐缺失 i18n 键 + pair loading 修复 + 跨页带入。
- **W2-FE2**：组件层 UI/a11y 修复（Tabs 键盘/ARIA、FormField label 关联、语义色、状态提示本地化）。

## 6. 待确认（需 owner）
1. 「保存为模板」落点：序列模板库（本方案）还是参数类型模板（presets）？质粒是否需环状跨 origin 检测？
2. `SequencePrepPage` 是删除还是注册？
3. 错误提示是否统一为行内？
4. 9–10px 超小字号是否有高密度大屏需求？
