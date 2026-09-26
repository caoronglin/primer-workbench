# A5 — UI/UX 评审报告（"界面优化没有完成"）

- 日期：2026-09-26
- 状态：已完成（静态评审，未运行浏览器）
- 范围：PrimerDesignPage / SequencePrepPage / GenomeContextPanel / SpecificityPage / GenomeWorkspace / App 与 shell/nav / components/ui/* / shared/styles/theme.css / shared/lib/i18n.jsx / shared/components/*
- 结论：整体设计系统（theme.css + 组件库）是统一且有意的，但**页面层存在明显漂移**；最严重的是「保存为模板」旅程的两端功能都处于孤立状态，以及特异性页与设计结果之间完全断开。

---

## 一、评审范围与方法

- 方法：纯静态代码评审（读取源码，未启动浏览器；无截图）。按 Brief 的 7 个关注点逐项核对。
- 读取文件：
  - `frontend/src/features/primer-design/PrimerDesignPage.jsx`（1805 行）
  - `frontend/src/features/primer-design/SequencePrepPage.jsx`
  - `frontend/src/features/primer-design/GenomeContextPanel.jsx`（1509 行）
  - `frontend/src/features/specificity/SpecificityPage.jsx`
  - `frontend/src/features/genome/GenomeWorkspace.jsx`
  - `frontend/src/app/App.jsx`、`frontend/src/app/navigation.js`
  - `frontend/src/components/ui/*`（button/card/input/label/select/searchable-select/tabs/badge/switch/textarea/dropdown）
  - `frontend/src/shared/styles/theme.css`、`frontend/src/shared/lib/i18n.jsx`、`frontend/src/shared/components/*`
- 证据格式：`path:line` + 短摘录。所有 `path` 均相对仓库根。
- 未验证项：对比度数值（未用工具测量）、真实浏览器渲染/焦点行为（未运行）。

---

## 二、分级问题清单（P0–P3）

### P0

#### P0-1 「参数模板 / 保存为模板」功能完全不可达
- 位置：
  - `frontend/src/features/presets/PresetsPage.jsx`（整页存在）
  - `frontend/src/app/App.jsx:27-39`（`PAGE_MAP` 无 `presets` 键）
  - `frontend/src/app/navigation.js:21-78`（`NAV_ITEMS` 无 `presets` 项）
- 问题：后端已有 `/api/v1/presets` CRUD（`primer3/web/api/v1/presets.py`）、hooks 已有 `usePresets/useCreatePreset/useDeletePreset`（`shared/api/hooks.js:47-76`）、i18n 已有 `presets.*`（`i18n.jsx:713-732`），但 `PresetsPage` 未在 `PAGE_MAP`、`NAV_ITEMS` 注册，也无任何文件 import 它。`grep PresetsPage frontend/src` 仅命中自身文件。
- 影响：owner 标记的「save-as-template」旅程的终点功能在 UI 上不存在。用户粘贴模板 → 设计 → 特异性检查后，没有任何「保存为模板/参数」的入口。
- 建议：把 `PresetsPage` 注册进 `PAGE_MAP` + `NAV_ITEMS`；并在设计结果面板（ResultsPanel）或特异性结果处提供「保存为参数模板」动作，直接调用 `useCreatePreset`，打通旅程。

---

### P1

#### P1-1 设计结果 → 特异性检查之间无数据衔接，需手动重贴引物与模板
- 位置：
  - `frontend/src/features/specificity/SpecificityPage.jsx:306` → `export default function SpecificityPage() {`（无任何 props）
  - `frontend/src/app/App.jsx:122-127` → 所有 `PageComponent` 统一传 `initialSequence` / `onSequenceChange`，但 SpecificityPage 不接收
  - `frontend/src/features/specificity/SpecificityPage.jsx:533-542, 581-586` → Bowtie/BLAST 引物输入框无预填
- 问题：设计完成后产生的候选引物（forward/reverse）、模板序列无法带入特异性页，用户必须在「局部检查 / Bowtie / BLAST」三处手动重新粘贴序列。这是「粘贴模板 → 特异性」旅程的最大摩擦点。
- 影响：步骤多、易错（引物方向/序列抄错）、跨页上下文丢失。
- 建议：让 SpecificityPage 接收 `initialSequence`（或最近一次设计结果），提供「带入上次设计的引物对」动作，或复用 App 的 `usePersistentSequence` 与设计结果的本地存储快照。

#### P1-2 序列准备页孤立，且标题使用缺失的 i18n key
- 位置：
  - `frontend/src/features/primer-design/SequencePrepPage.jsx`（整页孤立，无任何 import）
  - `frontend/src/features/primer-design/SequencePrepPage.jsx:172` → `<CardTitle>{t("nav.sequence-prep")}</CardTitle>`
  - `frontend/src/shared/lib/i18n.jsx`（无 `nav.sequence-prep` 定义）
- 问题：`SequencePrepPage` 未在 `PAGE_MAP` / `NAV_ITEMS` 注册，不可达；且其标题 key `nav.sequence-prep` 不存在，`t()` 兜底会直接渲染原始 key 字符串（`i18n.jsx` 中 `t` 的 fallback 返回 `key` 本身）。
- 影响：死代码 + 用户可见 raw key（若页面被临时挂载）；说明「粘贴/准备序列」功能已被 PrimerDesignPage 内联序列输入取代，但旧页未清理。
- 建议：确认废弃后删除该页与相关测试；或补 `nav.sequence-prep` 并注册。同时建议给 `t()` 增加「开发环境告警缺失 key」的机制，避免 raw key 静默泄漏到 UI。

#### P1-3 错误提示呈现方式不一致（弹窗 vs 行内）
- 位置：
  - `frontend/src/features/primer-design/PrimerDesignPage.jsx:1608` → `{status && status.type !== "error" && (<StatusMessage …>)}`；`:1668` → `<AlertDialog open={status?.type === "error"} …>`
  - `frontend/src/features/genome/GenomeWorkspace.jsx:766`、`:771`（同样的弹窗/行内分流）
  - `frontend/src/features/specificity/SpecificityPage.jsx:709-721`（所有状态一律行内 `StatusMessage`）
- 问题：同一「错误」在 PrimerDesignPage/GenomeWorkspace 是模态 `AlertDialog`，在 SpecificityPage 是行内提示；而 info/warning/success 统一行内。错误被升级为阻断式弹窗，打断表单上下文，且与其他页不一致。
- 影响：心智模型不一致；表单校验错误（如区间格式错误）也弹模态，过重。
- 建议：统一为行内 `StatusMessage`（保留 `role="alert"`），仅对破坏性操作（删除）用确认弹窗；或显式定义「阻断式错误」清单。

#### P1-4 自定义 Tabs 控件缺少 WAI-ARIA 键盘交互
- 位置：`frontend/src/components/ui/tabs.jsx:29-70`（`TabsList`/`TabsTrigger`）
- 问题：`role="tablist"` / `role="tab"` / `aria-selected` 齐备，但无 `onKeyDown` 处理 `ArrowLeft/ArrowRight/Home/End`，无 `aria-controls` 关联到 `role="tabpanel"`，无 roving `tabIndex`（所有 tab 均可 Tab 停留）。按 WAI-ARIA APG 的 tabs 模式不达标。
- 影响：键盘/读屏用户无法在标签间导航；当前唯一使用方为 `ThermoPage`。
- 建议：补方向键/Home/End 导航 + `aria-controls` + roving tabindex（激活项 `tabIndex=0`，其余 `-1`）。

#### P1-5 硬编码英文文案 + 大量内联 `language === "zh"` 三元分支
- 位置：
  - `frontend/src/features/specificity/SpecificityPage.jsx:535,536,540,542,583,586,639` → `placeholder="Forward primer"` / `"Reverse primer"` / `"chr1 (optional)"` / `"optional"` / `"e.g. ATGCGTACGATCGATCGTAGC"`
  - `frontend/src/features/specificity/SpecificityPage.jsx:631-633` → BLAST dust/strand 选项 `no/yes`、`both/plus/minus` 未本地化
  - `frontend/src/features/genome/GenomeWorkspace.jsx:738` → `>Recent<` 硬编码英文
  - `frontend/src/shared/components/feedback/StatusMessage.jsx:55` → `aria-label="Dismiss"` 硬编码
  - 内联三元：SequencePrepPage.jsx（约 13 处，如 `:47,51,85,115,127,184,229-243,275`）、SpecificityPage.jsx（约 15 处，如 `:57,132,168,224,276,360,364,368,398,451,660,683,702,735`）、PrimerDesignPage.jsx（`1467,1479,1597,1774-1776`）
- 问题：本应走 `STRINGS`（`i18n.jsx`）的文案散落在 JSX 三元里，既无法统一维护，也把双语逻辑塞进渲染层。
- 影响：混合语言界面、漏译、后续改文案成本高、与既有的 `t()` 体系冲突。
- 建议：全部收编进 `STRINGS`；为硬编码英文占位符补 key（如 `spec.bowtieLeftPrimerPlaceholder`）。

---

### P2

#### P2-1 硬编码 Tailwind 浅色绕过 design token，暗色模式不协调
- 位置：
  - `frontend/src/features/specificity/SpecificityPage.jsx:27-28` → `mismatchBadge` 用 `bg-emerald-100 text-emerald-800` / `bg-amber-100 text-amber-800`
  - `frontend/src/features/primer-design/PrimerDesignPage.jsx:1354` → 序列校验块 `border-emerald-300 bg-emerald-50 text-emerald-700` / `border-red-300 bg-red-50 text-red-700`
- 问题：`theme.css` 已定义 `--success/--warn/--danger` 语义色（含暗色变量），但上述位置绕过 token 直接写死 Tailwind 浅色，暗色主题下不协调、对比度不可控。
- 影响：暗色模式下文字与背景冲突风险；与 `Badge` 的 `success/warning/destructive` variant 不一致。
- 建议：改用 `Badge variant="success|warning|destructive"` 或 `border-success/30 bg-success/10 text-success` 等语义类。

#### P2-2 数据指标组件重复定义（5+ 个本地 Metric/Stat）
- 位置：
  - `frontend/src/features/specificity/SpecificityPage.jsx:294` → `function Metric`
  - `frontend/src/features/genome/GenomeWorkspace.jsx:30` → `function Metric`（另有 `AssetTile` `:40`、`CapabilityRow` `:53`）
  - `frontend/src/features/primer-design/GenomeContextPanel.jsx:499` → `function Stat`
  - `frontend/src/features/results/ResultsPanel.jsx:771` → `function Metric`
  - `frontend/src/features/results/QualityReviewPage.jsx:117` → `function MetricCard`
  - `frontend/src/shared/components/data-display/SequenceMetrics.jsx:45` → 本地 `Metric`
- 问题：同一「标签 + 数值」元语在各页各自实现，padding（`px-2` vs `px-3` vs `p-2`）、字号、边框、`highlight` 语义各不相同。
- 影响：视觉漂移、后续改样式要改多处。
- 建议：下沉到 `shared/components/data-display/Metric.jsx`，统一 `label/value/detail/highlight/tone` 契约。

#### P2-3 极小字号滥用（9px / 10px / 11px）
- 位置：
  - `frontend/src/features/primer-design/GenomeContextPanel.jsx` → 图例 `text-[10px]`（约 `:1043`）、tooltip 标题 `text-[9px]`、正文 `text-[10px]`、Stat 标签 `text-[10px]`
  - `frontend/src/features/specificity/SpecificityPage.jsx` → 位点表 `text-[10px]`（`:158`）、Metric 标签 `text-[10px]`（`:299`）
  - `frontend/src/features/primer-design/SequencePrepPage.jsx` → 进度 `text-[10px]` / `text-[11px]`（`:214,219`）
- 问题：`theme.css` 将 `--text-xs` 定为 `0.8125rem`（13px），但页面大量用 `< 12px` 的任意值；配合 `text-muted-foreground` 后对比度与可读性风险高。
- 影响：小屏/高 DPI 下难以阅读；与 token 体系冲突。
- 建议：将 `--text-xs` 作为下限，`text-[9/10/11px]` 收敛为语义类（如 `text-xs`）；如确有高密度需求，用注释明确并做对比度校验。

#### P2-4 双栏栅格固定宽度不一致
- 位置：
  - `PrimerDesignPage.jsx:1184` → `lg:grid-cols-[minmax(0,480px)_1fr]`
  - `SpecificityPage.jsx:506` → `lg:grid-cols-[minmax(0,520px)_1fr]`
  - `GenomeWorkspace.jsx:535` → `lg:grid-cols-[minmax(0,440px)_1fr]`
  - `SequencePrepPage.jsx:168` → `lg:grid-cols-[1fr_340px]`
- 问题：四个主页面左栏宽度各不同（340/440/480/520），无统一断点/宽度令牌；`<lg` 时全部堆叠（可用），但右栏结果区在中等宽度下（如 768–1024px）会与表单叠放，长序列表格易溢出。
- 影响：跨页切换时表单宽度跳变；中等宽度体验不一致。
- 建议：定义共享布局 token（如 `form-col` / `result-col`），统一为单一断点与宽度；结果区加 `min-w-0 overflow-x-auto`（表格已部分具备，但局部仍未包裹）。

---

### P3

#### P3-1 折叠/手风琴控件实现混用
- 位置：
  - `<details>/<summary>`：`PrimerDesignPage.jsx` 区域指南、筛选策略（`:1496,1532`）；`SpecificityPage.jsx` BLAST 更多选项（`:599`）
  - `<button aria-expanded>`：`PrimerDesignPage.jsx` 高级参数（`:1580`）；`GenomeContextPanel.jsx` 附近基因/重复片段（`:1174,1220`）
- 问题：两类折叠控件外观（`border-primary/15 bg-primary/5`）接近但键盘/焦点行为不同，`<summary>` 的 marker 样式需 `[&::-webkit-details-marker]:hidden` 逐一处理。
- 建议：收敛为一个 `Collapsible` 组件（基于 `button + aria-expanded + aria-controls`），统一样式与交互。

#### P3-2 Usage 使用说明页不在侧栏导航
- 位置：`frontend/src/app/App.jsx:36`（`PAGE_MAP` 有 `usage`）但 `navigation.js:21-78`（`NAV_ITEMS` 无 `usage`）；入口仅 `Header.jsx:107` 的 `href="#/usage"`。
- 影响：引导页只能从 Header 图标进入，侧栏无对应项，导航不完整。
- 建议：评估是否在 NAV_ITEMS 增加「使用说明」或保持 Header 唯一入口（需与 owner 确认）。

#### P3-3 原始后端错误串直接透出
- 位置：`PrimerDesignPage.jsx`（`catch` 中 `err.message || String(err)`，多处，如 `:1101`）；`SequencePrepPage.jsx:51,155`；`SpecificityPage.jsx`（`runCheck/runBlast/runBowtie` 的 catch）。
- 影响：后端返回的英文/技术性错误直接显示给中文用户，与 i18n 体系割裂。
- 建议：错误消息走 `t()`，或后端返回结构化错误码由前端映射文案。

#### P3-4 序列准备页常驻「等待输入序列」横幅
- 位置：`frontend/src/features/primer-design/SequencePrepPage.jsx:26`（初始 `status` 即 `{type:"info", message: t("status.waiting")}`）与 `:262` 渲染。
- 影响：用户尚未操作就看到一条可关闭的信息横幅，属轻微噪音。
- 建议：初始无状态时不渲染横幅。

---

## 三、一致性矩阵

### 控件

| 控件 | 现状 | 一致性评估 |
| --- | --- | --- |
| 下拉（Select / SearchableSelect） | 统一走 `dropdown.js` 的 `selectTriggerClass` / `DROPDOWN_PANEL_CLASS`，`h-10` | ✅ 一致（设计上已收敛） |
| 按钮 Button | `cva` 统一 variant/size；`sm = h-8`，icon `h-9 w-9` | ✅ 一致；但多处用 `label` 伪装按钮（如 PrimerDesignPage 上传参考，`:1248`） |
| 开关 Switch | `h-6 w-11`，`role=switch` | ✅ 尺寸一致；部分实例缺 aria-label（依赖 htmlFor 关联） |
| 标签 Tabs | 仅 ThermoPage 使用，`h-9` | ⚠️ 交互不达标（见 P1-4） |
| 折叠控件 | `<details>` 与 `<button aria-expanded>` 混用 | ⚠️ 不一致（见 P3-1） |
| 错误提示 | 弹窗 vs 行内混用 | ⚠️ 不一致（见 P1-3） |
| 数据指标 | 5+ 本地 Metric/Stat | ❌ 重复（见 P2-2） |

### 字号

| 场景 | 现状 | 一致性评估 |
| --- | --- | --- |
| 正文/token | `theme.css` 定义 `--text-xs = 0.8125rem`、`--text-sm = 0.9375rem` | ✅ 有 token |
| 实际使用 | 大量 `text-[9px] / [10px] / [11px]` 硬编码 | ❌ 绕过 token（见 P2-3） |
| CardTitle | `text-[15px]`（默认）/ `text-base` / `text-lg` 混用 | ⚠️ 不一致 |
| 表单 Label | `FormField` 用 `text-sm font-medium`，`Label` 默认 `text-[13px]` | ⚠️ 两套基准 |

### 间距

| 场景 | 现状 | 一致性评估 |
| --- | --- | --- |
| 页面外距/栅格 | 各主页面统一 `p-6` + `gap-4` | ✅ 一致 |
| Card 内距 | `CardHeader p-5`、`CardContent p-5 pt-0` | ✅ 组件默认一致，但页内大量 `p-3/p-4/px-2.5` 覆盖 |
| 双栏左宽 | 340 / 440 / 480 / 520 各不同 | ❌ 不一致（见 P2-4） |

---

## 四、优先修复建议（≤5）

1. **打通「保存为模板」旅程（P0-1 + P1-1）**：注册 `PresetsPage` 并在设计/特异性结果提供「保存为参数模板」入口；让 SpecificityPage 接收最近设计结果（序列 + 引物对）一键带入，消除手动重贴。
2. **清理孤立页与缺失 key（P1-2）**：确认 `SequencePrepPage` / `PresetsPage` 去留——要么注册进路由，要么删除；补 `nav.sequence-prep` 等缺失 key，并给 `t()` 加缺失 key 开发告警。
3. **统一错误提示呈现（P1-3）**：错误一律行内 `StatusMessage`（保留 `role="alert"`），仅破坏性操作用确认弹窗；修正 `StatusMessage` 的 `aria-label="Dismiss"` 为本地化文案。
4. **补齐 Tabs 键盘与 ARIA（P1-4）**：方向键/Home/End 导航 + `aria-controls` + roving tabindex。
5. **收编 i18n 与语义色（P1-5 + P2-1）**：清除硬编码英文占位符与内联三元，改用 `STRINGS`；把 `emerald/amber/red-50/100` 等硬编码浅色换成 `success/warning/destructive` 语义 token。

---

## 五、待确认

1. `PresetsPage`（参数模板）是否就是计划中的「保存为模板」载体？若否，需 owner 指明目标交互，避免仅"注册页面"而未打通旅程。
2. `SequencePrepPage` 是否已废弃（PrimerDesignPage 已内联序列输入）？确认后再决定删除还是保留注册。
3. 错误提示：是否应保留阻断式弹窗用于某些错误（如引擎不可用），还是统一行内？涉及产品意图。
4. 极小字号（9–10px）是否有实验室高密度大屏需求？若有，需给出明确的对比度达标方案，而非一刀切放大。
5. 本次为静态评审；是否允许后续运行浏览器做视觉/焦点/对比度实测（可补充截图证据与 WCAG 数值）。
