# A2 前端正确性 / 未完成 UI 审计报告

- 日期：2026-09-26
- 状态：已完成（只读审计，未改任何源码，仅新增本报告）
- 基线提交：`e203250`（docs: reconcile plan §7/§11 …）
- 范围：`frontend/src/app/*`、`frontend/src/features/*`、`frontend/src/shared/*`（另附带 `frontend/src/components/ui/*` 与 `frontend/src/*.gz|*.old` 陈旧文件核查）
- 约束遵守：全程只读；未运行 `npm ci`（node_modules 已存在）；发现共 8 条（≤12）；每条带 `path:line` 证据并标注「已确认」/「待验证」。

---

## 1. 方法与环境

### 1.1 方法

1. 静态遍历 `frontend/src` 全部 `.js/.jsx`（排除 `*.test.*`、`*.gz`、`*.old`）。
2. 脚本化比对 i18n：提取 `shared/lib/i18n.jsx` 中 `STRINGS` 全部已定义 key（913 个），再提取全仓 `t("…")` 使用（777 个），求差集得到缺失 key。
3. 针对 brief 指定文件手工走查：`PrimerDesignPage.jsx`（粘贴/导入 → 特异性 → 保存为模板）、`SpecificityPage.jsx`（本地模板检查 UX）、`SearchableSelect`/`Select`/`FormField`（a11y）。
4. 运行前端 gate 取证。

### 1.2 命令与结果（exit code）

| 命令 | 结果 | exit |
|---|---|---|
| `npm run lint`（eslint src/**/*.{js,jsx}） | 通过，0 error/0 warning | 0 |
| `npx vitest run --pool=threads --poolOptions.threads.singleThread=true src/features/primer-design/PrimerDesignPage.a11y.test.jsx src/components/ui/searchable-select.test.jsx src/features/primer-design/PrimerDesignPage.test.jsx` | 3 文件 30 测试全通过 | 0 |
| i18n 缺失键脚本（自写 node 脚本） | 缺 4 组静态键，详见 §4 | — |

环境：node v24.19.0，vitest v2.1.9。注：不带 `--pool=threads` 直接跑 vitest 会因 worker 进程 `EAGAIN`（资源耗尽）崩溃，故按 CI 同款线程池参数执行。

> 说明：`npm run lint` 通过并不代表无缺陷——下面的死代码、缺失 i18n key、未接线 props 都不在 ESLint 规则覆盖范围内。

---

## 2. 发现清单（按严重度）

### P1-1 — 设计页「粘贴/导入模板」无「保存为模板」流程（owner 点名的未完成功能）

- **位置**：`frontend/src/features/primer-design/PrimerDesignPage.jsx:1102`（`handleFileUpload`）、`1343`（`id="design-sequence"` 文本框）；全仓检索无 `saveTemplate`/`save_template`/模板保存端点。
- **现象**：粘贴（`1343` Textarea）或导入 FASTA（`1102-1125`）的模板序列，只能进入“设计引物 + 设计后特异性检查”流程，**没有任何「保存为引物/探针模板」的按钮、handler 或 API**。
- **证据（已确认）**：
  - `grep -rn "saveTemplate|save_template|primer_template|/templates" frontend/src` → 无保存模板 UI/API；唯一“模板”是 `presets`（参数模板，`PresetsPage.jsx`）与 `localData.kind.primer-template`（只读目录扫描标签，`i18n.jsx:283`）。
  - `frontend/src/shared/api/hooks.js` / `client.js` 中与“template”相关的只有 `useLocalSpecificity`/`useLocalPairSpecificity`（`hooks.js:469/480`，入参 `templateSeq`），无写回模板库的端点。
  - 序列仅以“草稿”形式存活：App 壳 `usePersistentSequence`（IndexedDB）+ 设计草稿 `useDebouncedStorage`，`resetForm()`（`PrimerDesignPage.jsx:1130`）后即丢弃。
- **影响**：粘贴/导入的模板无法沉淀为可复用资源；重置、换参考、刷新后需重新粘贴。与 A3 brief 的「pasted-template specificity/save flow」重叠，属于 owner 标记的「界面优化没有完成」核心缺口。
- **建议**：新增“保存为引物/探针模板”入口（写入 Genome Workspace 的模板库，或后端新增模板写端点），并复用现有 `localData.kind.primer-template` 目录约定。

### P1-2 — 特异性页「引物对」模式局部检查无加载反馈

- **位置**：`frontend/src/features/specificity/SpecificityPage.jsx:503`（`localPending`）、`693`（按钮 `disabled={localPending}`）、`695`（按钮文案用 `specMutation.isPending`）、`738`（结果区 loading 用 `specMutation.isPending`）。
- **现象**：`localMode === "pair"` 时 `localPending = localPairMutation.isPending`，但按钮 spinner 与结果区 loading 判定仍写死 `specMutation.isPending`。引物对检查运行时 `specMutation.isPending` 恒为 `false`，于是按钮显示“运行检查”而非“检查中…”，结果区显示空态“输入引物和模板序列…”而非 loading。
- **证据（已确认，静态）**：`693/695/738` 三处判定不一致，`503` 已定义 `localPending` 却未在 `695/738` 使用。
- **影响**：引物对模式运行时界面看似无响应/未触发，属典型未完成 UX。
- **建议**：`695` 与 `738` 改用 `localPending`。

### P1-3 — i18n 缺失键直接渲染原始 key

- **位置**：
  - `spec.bowtieScoredPairs` / `spec.bowtieWarningPairs`：`SpecificityPage.jsx:157-158`（`BowtieJobSummary` 的两个 Metric label）。
  - `thermo.tmModel`：`ThermoPage.jsx:142`、`QualityReviewPage.jsx:476`；已定义键实为 `thermo.model`（`i18n.jsx:703`）。
- **现象**：`t()` 对缺失 key 回退返回 key 本身（`i18n.jsx` 末尾 `return entry ? … : key`），因此 zh/en 下界面都会显示 `spec.bowtieScoredPairs`、`spec.bowtieWarningPairs`、`thermo.tmModel` 这样的原始字符串。
- **证据（已确认，脚本 + 代码）**：i18n 键差集脚本输出 4 组缺失静态键，其中这 3 个为真缺失（另 1 组为动态拼接键，见 §4）。
- **影响**：用户看到原始 key，破坏界面可读性。
- **建议**：`i18n.jsx` 补 `spec.bowtieScoredPairs`/`spec.bowtieWarningPairs`（“已评分引物对/需关注引物对”），`thermo.tmModel` 改为 `thermo.model` 或新增别名。

### P2-4 — 跨页面序列/引物交接接线失效（陈旧 props）

- **位置**：`frontend/src/app/App.jsx:128-130`（只传 `initialSequence`/`onSequenceChange`）；`frontend/src/features/results/QualityReviewPage.jsx:281`（期望 `initialLeft`/`initialRight`）；`SpecificityPage.jsx:306`、`ThermoPage.jsx:193`、`GenomeWorkspace.jsx:243`、`BatchPage.jsx:154`（均无 props）。
- **现象**：
  1. 质量复核页声明 `initialLeft/initialRight` 用于回填引物（`QualityReviewPage.jsx:284-285,328-329`），但 App 从未传这两个 prop → **设计结果无法一键送入质量复核**。
  2. 特异性页/热力学页/模板库/批量页不接受 `initialSequence` → **设计页当前模板无法带入特异性页的“本地模板检查”**，用户必须手动重贴模板（`SpecificityPage.jsx:657-668` 是独立 Textarea，与工作区序列无连接）。
- **证据（已确认，静态）**：逐页 `export default function` 签名比对 + `App.jsx:128-130` 传参列表。
- **影响**：owner 关注的「粘贴模板 → 特异性」在跨页面维度断裂；设计→质量复核的引物交接为死接线。
- **建议**：统一 shell 传参契约（如传 `initialSequence` + 可选 `initialPrimers`），让 SpecificityPage/QualityReviewPage 消费。

### P2-5 — 死代码与陈旧文件

- **位置**：见 §5 死代码清单。
- **现象/证据（已确认）**：
  - `frontend/src/App.jsx.old`（105 KB，旧单体 App）+ `frontend/src/App.jsx.gz` 及 `src/`、`src/components/ui/` 下 13 个 `*.gz` 源文件备份；其中 `primer3-api-params.js.gz` 已无对应 `.js` 且无任何 import（`grep -rn "primer3-api-params"` → 无）。
  - `frontend/src/features/primer-design/SequencePrepPage.jsx` 从未被 import（仅 `:20` 自声明），其 `:172` 仍引用已不存在的 `nav.sequence-prep` 键（navigation.js 已无 `sequence-prep` 项）。
  - `frontend/src/shared/components/feedback/FeaturePlaceholder.jsx` 从未被 import。
  - `frontend/src/shared/hooks/index.js:1,3` 导出的 `useAbortableRequest`、`useJobEvents` 全仓 0 使用。
- **影响**：误导维护者、增大包体扫描噪音；`.old/.gz` 被 `.gitignore`（`*.old`、`*.gz`）忽略，永远不参与 CI，无法被自动清理。
- **建议**：删除 `.old/.gz` 与未引用的 `SequencePrepPage.jsx`、`FeaturePlaceholder.jsx`、两个死 hook。

### P2-6 — a11y：`FormField` 标签与控件未程序化关联

- **位置**：`frontend/src/shared/components/forms/FormField.jsx:18-27`（`Label htmlFor={htmlFor}`）；大量调用点未传 `htmlFor`/`id`/`aria-label`，如 `SpecificityPage.jsx:485`（`<FormField label={t("spec.blastGenome")}><Select …>`，无 id/aria-label）、`504`（正向引物 `<Input>` 无 id）；`ThermoPage.jsx:132-142` 全部 `FormField label=… + Input` 无 id。
- **现象**：可见的 `<label>` 与控件（原生 Input/Textarea 或自定义 combobox）没有 `htmlFor`→`id` 或 `aria-label` 关联；自定义 combobox（`SearchableSelect` 的 `<button role="combobox">`）只能从其文本内容取可访问名，读屏器无法把上方可见标签读给控件。
- **证据（已确认，静态）**：`FormField.jsx` 仅在传入 `htmlFor` 时关联；上述调用点均未传。
- **正面确认**：自定义 listbox/select 的**键盘导航已实现且较完整**——`SearchableSelect.jsx` 的 `handleTriggerKeyDown`/`handleSearchKeyDown`、`role="combobox|listbox|option"`、`aria-activedescendant`、`aria-selected`、`tabIndex=-1` 均齐备；`searchable-select.test.jsx` 8 测试通过。
- **建议**：给 `FormField` 包裹的控件补 `id`+`htmlFor`（或 `aria-label`），至少覆盖特异性页与热力学页。

### P3-7 — 特异性页局部对结果未本地化

- **位置**：`frontend/src/features/specificity/SpecificityPage.jsx:277`（`<Badge>{report.status}</Badge>` 直接输出 `pass`/`warning` 原始英文）、`278`（后端 `report.warnings` 原样渲染）、`185/223`（“引物对/Pair”硬编码三元）。
- **现象**：局部引物对结果的状态徽标与告警列表不经过 `t()`，zh 界面显示英文 `pass/warning` 及后端英文告警。
- **证据（已确认，静态）**。
- **建议**：`report.status` 映射到 `spec.localPairPass`/`spec.localPairWarnings`，warnings 走 i18n 或加翻译表。

### P3-8 — 内联硬编码双语字符串绕过 i18n（维护性）

- **位置**：`SpecificityPage.jsx:185,223,642,653,701` 等多处 `language === "zh" ? "…" : "…"`（示例按钮“示例/Example”、占位符“粘贴模板 DNA 序列…”、`(0 = 完全匹配)` 等）。
- **现象**：功能正确，但文案散落于组件，与 `STRINGS` 体系不一致，后续翻译/校对需多处改动。
- **证据（已确认，静态）**；另有若干同款内联文案在 `PrimerDesignPage.jsx`（如“已启用/Enabled”“使用默认值/Use engine default”）。
- **建议**：收敛进 `STRINGS`，作为 polish 项。

---

## 3. 未完成功能

| 功能 | 现状 | 证据 |
|---|---|---|
| 粘贴/导入模板 → **保存为模板** | 缺失，无 UI/API | P1-1 |
| 设计结果 → **质量复核**（引物回填） | props 未接线 | P2-4 |
| 设计页模板 → **特异性页本地检查**（自动带入） | 未接线，需手动重贴 | P2-4 + `SpecificityPage.jsx:306` 无 props |
| 特异性页引物对模式加载反馈 | 按钮/结果区判定不一致 | P1-2 |

---

## 4. i18n 覆盖（键比对）

已定义键 913 个，全仓 `t("…")` 使用 777 个；差集得 4 组缺失：

| 缺失键 | 使用位置 | 判定 |
|---|---|---|
| `spec.bowtieScoredPairs` | `SpecificityPage.jsx:157` | 真缺失，渲染原始 key |
| `spec.bowtieWarningPairs` | `SpecificityPage.jsx:158` | 真缺失，渲染原始 key |
| `thermo.tmModel` | `ThermoPage.jsx:142`、`QualityReviewPage.jsx:476` | 真缺失（应为 `thermo.model`） |
| `localData.kind.` / `quality.` / `status.` 前缀 | 动态拼接 `t("localData.kind."+kind)`、`t(\`quality.${status}\`)` 等 | 非缺陷（运行时拼接，对应子键基本齐全） |

另 `SequencePrepPage.jsx:172` 的 `nav.sequence-prep` 是**死代码内的陈旧键**（该页未被引用，navigation 也无此项），随死代码一并处理（P2-5）。

---

## 5. 死代码与陈旧文件清单

| 文件/符号 | 类型 | 证据 |
|---|---|---|
| `frontend/src/App.jsx.old`（105 KB） | 旧单体 App | 文件存在，gitignore `*.old` |
| `frontend/src/App.jsx.gz` + `src/components/ui/*.jsx.gz`（13 个）+ `src/index.css.gz`、`main.jsx.gz`、`primer3-design-params.js.gz` | gzip 源备份 | 文件存在，gitignore `*.gz` |
| `frontend/src/primer3-api-params.js.gz` | 孤儿备份 | 无对应 `.js`，无 import |
| `frontend/src/features/primer-design/SequencePrepPage.jsx` | 未引用组件 | 仅自声明 `:20`；`nav.sequence-prep` 陈旧键 `:172` |
| `frontend/src/shared/components/feedback/FeaturePlaceholder.jsx` | 未引用组件 | 0 引用 |
| `useAbortableRequest`、`useJobEvents`（`shared/hooks/index.js:1,3`） | 死导出 | 0 使用 |

---

## 6. 待确认（未运行时验证）

- P1-3 的 3 个缺失键「渲染原始 key」为**静态确认**（`t()` 回退逻辑明确），但未在浏览器实跑截图验证 → 建议运行时复核为「已确认」。
- P1-2 的引物对加载反馈缺陷为静态判定，未用 e2e 实跑 pair 模式；可在 `SpecificityPage` 补一个 pair 模式 loading 断言测试闭环。
- P1-1「保存为模板」是否曾在产品计划中、期望落点是参数模板（presets）还是引物/探针模板库，需与 owner 确认后再实施。
- P2-6 的 label 关联未用 axe/读屏器实测，`PrimerDesignPage.a11y.test.jsx`（1 个测试）只覆盖设计页；特异性页/热力学页无 a11y 测试。

---

## 7. 回滚与合规

- 本次仅新增本报告文件，无代码改动；回滚单元 = 删除本报告文件。
- 未改动任何科学判据（Tm 模型、3′ 规则、打分常量），未触碰坐标换算逻辑。
