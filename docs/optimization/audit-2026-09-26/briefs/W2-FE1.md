# Brief W2-FE1 — 特异性 / 保存模板旅程 + PresetsPage 注册 + i18n 键

## Context
Repo `/mnt/data02/T25ronglin/code/primer`. Read `AGENTS.md`。不得改科学判据。
依据：`reports/A2-frontend.md`（P1-1/P1-2/P1-3/P2-4）、`reports/A3-specificity.md`、`reports/A5-ui-review.md`（P0-1/P1-1/P1-2）。

## 你是 i18n 的唯一所有者：`frontend/src/shared/lib/i18n.jsx` 只由你修改。
## 冻结契约
- 后端端点（W2-BE1 实现）：`POST /api/v1/genomes/from-sequence`，body `{name, sequence}` → `{genome_id, index_job}`。
- 新增 hook `useSaveTemplate`（放 `frontend/src/shared/api/hooks.js`）：
  `mutationFn: ({ name, sequence }) => apiClient.post("/api/v1/genomes/from-sequence", { name, sequence })`，
  `onSuccess` invalidate `queryKeys.genomes()`（沿用文件内既有写法）。
- 必须新增的 i18n 键（zh+en 都要）：
  `spec.saveAsTemplate`、`design.saveAsTemplate`、`template.saveTitle`、`template.nameLabel`、`template.namePlaceholder`、`template.save`、`template.cancel`、`template.saved`、`template.saveFailed`、`template.nameRequired`、`spec.bringFromDesign`、`spec.bowtieScoredPairs`、`spec.bowtieWarningPairs`、`thermo.tmModel`、`common.dismiss`、`nav.presets`、`nav.sequence-prep`。
  （`thermo.tmModel`/`common.dismiss`/`spec.bowtie*` 供 W2-FE2 消费；`ThermoPage.jsx:142`、`QualityReviewPage.jsx:476` 当前误用 `thermo.tmModel`，你只需定义键，勿改这两个文件。）

## 允许修改的文件（仅这些）
- `frontend/src/shared/api/hooks.js`
- `frontend/src/features/specificity/SpecificityPage.jsx`
- `frontend/src/features/primer-design/PrimerDesignPage.jsx`
- `frontend/src/app/navigation.js`
- `frontend/src/app/App.jsx`
- `frontend/src/features/presets/PresetsPage.jsx`（如需）
- `frontend/src/shared/lib/i18n.jsx`
- 新增测试：`frontend/src/features/specificity/SpecificityPage.test.jsx`（或就近新文件）

## 任务
1. **保存为模板（核心）**：在 `SpecificityPage.jsx` 本地检查模板框（约 `:657`）旁，与 `PrimerDesignPage.jsx` 序列框（约 `:1343`）旁，各加「保存为模板」按钮：弹名称输入（默认如 “Template YYYYMMDD-HHmm”）→ `useSaveTemplate({name, sequence: cleaned})` → 成功提示 + 失效刷新。校验空名/空序列。
2. **pair 模式加载反馈（P1-2）**：`SpecificityPage.jsx:695/738` 把写死的 `specMutation.isPending` 改为已存在的 `localPending`（`:503`）。
3. **注册 PresetsPage（P0-1）**：在 `App.jsx` 的 `PAGE_MAP` 与 `navigation.js` 的 `NAV_ITEMS` 中登记 `presets`（用 `nav.presets` key，icon 选 lucide 现有图标）。确认无重复/无死路由。
4. **跨页带入（P1-1，最小）**：`App.jsx` 向 `SpecificityPage` 传 `initialSequence`（复用现有 shell 传参约定 `App.jsx:128-130`）；SpecificityPage 接收并预填本地模板框（仅当用户未手动改过）。设计页可选加「带入当前序列到特异性页」链接。
5. **i18n**：补齐 §冻结契约 的所有键（zh/en），值语义准确、简洁。
6. `SequencePrepPage`：保留并补 `nav.sequence-prep` 键（不注册路由也可，注明）。

## 约束
- 不改 `tabs.jsx`/`FormField.jsx`/`StatusMessage.jsx`/`ThermoPage.jsx`/`QualityReviewPage.jsx`/`GenomeWorkspace.jsx`（归 W2-FE2）。
- 复用既有 UI 组件（Button/Dialog/Input/Card 等）与既有错误/状态呈现，勿引入新依赖。
- 前端命令统一：`GOMAXPROCS=1 npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true <file>`；`npm run lint`。

## 验证（必须）
- `npm run lint` exit 0。
- 新增/相关测试通过（至少 SpecificityPage 保存按钮 + pair loading 断言；mock `useSaveTemplate`）。
- 报告 `docs/optimization/audit-2026-09-26/reports/W2-FE1.md`（中文）：改动文件、命令+结果、未验证项。

## stdout（≤10 行）
改动文件、测试/lint 结果、契约满足情况、未完成项。
