# 页面布局最小化复核（维持 v3.9.0 风格）

- 日期：2026-10-09
- 状态：**已提交轻量布局修改 / 自动化 CI 待最新 HEAD 验收**
- 基线：`main@d68bf24558dc74781a713f87217354d68ef6c331`
- 范围：`App.jsx`、`PrimerDesignPage.jsx`、`BatchPage.jsx`、`GenomeWorkspace.jsx`、`App.test.jsx`、现有 i18n

## 发现的 UI 局限

1. 单设计、批量和模板库在 `lg`（1024px）开始 420–480px 左侧表单分栏，中等宽度显示结果区偏窄；手机统一 `p-6` 容易占用有限视口。
2. 模板库的“本地目录扫描”输入和按钮强制同排，小屏容易挤压输入。
3. 左侧栏+顶部导航的键盘用户需要逐个穿过导航才能进入主要工作内容；现有 Hash 路由会误判普通 `#id` 作为页面路由。
4. 已有主题 CSS（`shared/styles/theme.css`）提供完整语义 Token 和明暗模式，正确方向是沿用而非引入新设计系统。

## 本次实施（刻意限定为布局/可访问性）

- 三大工作页改为 `xl` 才双栏：窄屏/平板纵向排列输入和结果；桌面左栏 400–420px，右侧 `minmax(0,1fr)`；增加页面最大宽度并用 `p-3 / sm:p-5 / xl:p-6` 平滑缩小空白。
- 单设计卡片标题操作区允许自动换行，不再在窄屏强制挤一行。
- 模板库目录扫描在手机纵向、较宽屏横向排列；无新入口和状态机。
- 主内容区域加 `min-w-0` / `min-h-0`；首个键盘聚焦位置添加“跳转到主要内容”链接，点击 `preventDefault` 并聚焦 `main`，不修改 SPA Hash 路由；测试该聚焦过程、主题与菜单保留。
- **不修改**：组件库、颜色、字体、图标、结果评分/状态、算法、后端、URL、排序、数据来源、表单字段、业务提示和图谱。调色盘在独立 PR #17，避免冲突。

## 响应式验收

| 视口 | 预期 | 自动化状态 |
|---|---|---|
| 320–480px | 单列、合理间距、目录输入/按钮上下排列、无新增横向截断 | JSX/样式规则已调整；真机视觉未验证 |
| 768–1199px | 单列结果完整显示，避免分栏压缩 | CSS 断点合约；浏览器未验证 |
| >=1280px | 双栏输入和结果并列，内容宽度受控 | CSS 断点合约；浏览器未验证 |
| 键盘/屏幕阅读器 | 跳过重复导航，焦点进入 main；保留当前 Hash 页面 | `App.test.jsx` 新增交互回归；CI 待验收 |

现有前端 Vitest/axe、lint、build、bundle budget、Docker、wheel、真实 Bowtie 与 PR gate 继续作为合并条件。jsdom/axe 不能替代真实浏览器在不同 viewport 的人工/Playwright 验收；未运行时明确标**未验证**。不为一次小幅布局优化安装 Playwright 或新增昂贵 CI job。

## 后续可选（不在本 PR）

- 对实际收集到的 320/768/1280px 截图和键盘焦点体验做一次浏览器验证；发现真实缺陷才新增针对性 Playwright。
- 如需压缩复杂参数，优先复用现有“高级参数”折叠区；避免增加新页面、浮层和装饰图。
- 静态架构图位于 `docs/architecture/visual-guide.md`，**不是**前端科研结果图表，禁止使用无真实数据的性能柱状图/准确率饼图。

## 依据

- [Tailwind v4 主题变量](https://tailwindcss.com/docs/theme)
- [W3C 跳转主内容技术 G1](https://www.w3.org/WAI/WCAG21/Techniques/general/G1)
- [Playwright ARIA 快照](https://playwright.dev/docs/aria-snapshots)