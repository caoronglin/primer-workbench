# Brief W2-FE2 — 组件层 UI / a11y 修复

## Context
Repo `/mnt/data02/T25ronglin/code/primer`. Read `AGENTS.md`。不得改科学判据。
依据：`reports/A5-ui-review.md`（P1-4/P1-5/P2-1/P2-2/P2-3）、`reports/A2-frontend.md`（P2-6）。

## 重要：`frontend/src/shared/lib/i18n.jsx` 由 W2-FE1 独占，你**不要改它**。
只消费键。本任务可用/可新增的键已由 FE1 定义（见下）；若你确需新键，先确认清单，仍缺则自行在 i18n.jsx 追加并在报告注明。
FE1 会提供：`common.dismiss`、`thermo.tmModel`、`spec.bowtieScoredPairs`、`spec.bowtieWarningPairs`、`nav.*` 等。

## 允许修改的文件（仅这些）
- `frontend/src/components/ui/tabs.jsx`
- `frontend/src/shared/components/feedback/StatusMessage.jsx`
- `frontend/src/shared/components/forms/FormField.jsx`
- `frontend/src/features/thermo/ThermoPage.jsx`
- `frontend/src/features/results/QualityReviewPage.jsx`
- `frontend/src/features/genome/GenomeWorkspace.jsx`

## 任务
1. **Tabs WAI-ARIA 键盘（P1-4）**：`tabs.jsx` 的 `TabsList`/`TabsTrigger` 增加 `ArrowLeft/ArrowRight/Home/End` 导航、`aria-controls`↔`role="tabpanel"` 关联、roving `tabIndex`（激活项 0，其余 -1）。保持既有受控 API 不变。若可行补一个 `tabs.test.jsx`（新文件，放 `frontend/src/components/ui/`）。
2. **StatusMessage 本地化（P1-5）**：`aria-label="Dismiss"` 改为 `t("common.dismiss")`（用现有 i18n hook 方式）。
3. **FormField label 关联（P2-6）**：`FormField.jsx` 支持并转发 `htmlFor`/`id`；在 `ThermoPage.jsx` 的 `FormField`+控件补 `id`/`htmlFor`（至少可见标签处）。`QualityReviewPage.jsx` 同理择要。
4. **语义色（P2-1，限于你的文件）**：把 `ThermoPage.jsx`/`QualityReviewPage.jsx`/`GenomeWorkspace.jsx` 中硬编码 `emerald/amber/red-*` 浅色改为语义 token（`success/warning/destructive` 或 `border-success/30 bg-success/10 text-success`），与 `theme.css`/`Badge` variant 一致。
5. **`thermo.tmModel` 用法**：确认 `ThermoPage.jsx:142`、`QualityReviewPage.jsx:476` 使用 FE1 定义的 `thermo.tmModel`（键名保持一致），不要自行改名为 `thermo.model`。

## 约束
- 不改 FE1 的文件：`hooks.js`、`SpecificityPage.jsx`、`PrimerDesignPage.jsx`、`navigation.js`、`App.jsx`、`PresetsPage.jsx`、`i18n.jsx`。
- 前端命令：`GOMAXPROCS=1 npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true <file>`；`npm run lint`。
- 不改科学行为。

## 验证（必须）
- `npm run lint` exit 0；相关测试通过（ThermoPage 现有测试 + 新增 tabs 测试）。
- 报告 `docs/optimization/audit-2026-09-26/reports/W2-FE2.md`（中文）：改动文件、命令+结果、a11y 说明、未验证项（浏览器实测仍待）。

## stdout（≤10 行）
改动文件、lint/测试结果、是否需要新增 i18n 键、未完成项。
