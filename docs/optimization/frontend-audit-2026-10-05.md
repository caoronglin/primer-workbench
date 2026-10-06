# 前端审计：三条发现，两条改了，一条报告不改

> 日期：2026-10-05
> 状态：**完成**。审计覆盖无障碍、响应式、设计系统一致性。实际改动 2 项（3 处 spinner + 1 条 CSS 规则），另记录 1 项不改的发现。
> 基线提交：`2e7cd45`
> 方法：按 `frontend-design-pro` 规范审计，但**规范只用来生成假设，每条结论都要实测**。

## 审计前的前提

先读了 `frontend/src/shared/styles/theme.css`（678 行）。结论是**这个项目已经按那套规范做过了**：HarmonyOS Sans（不是 Inter/Arial）、带色调的 slate/teal/amber 调色板、暗色背景 `#101827` 而非纯黑、1px 边框、focus ring、`prefers-reduced-motion` 降级、文件头注释明写「No AI-template purple/blue gradients」。

**所以「套用通用规范」这件事本身没有增量。** 剩下的工作只能是找真实反模式。

## 改动一：装饰性 spinner 的无障碍不一致

18 处 `<Loader2>` 里只有 5 处带 `aria-hidden`。逐个看下来分两类：单独出现的 spinner 是内容的唯一载体，**必须**留在无障碍树里；旁边有文字标签的（`<Loader2/>{t("genome.installingResource")}`）是纯装饰，图标不该被辅助技术遍历。

**是第二类且漏掉的，共 3 处**：

| 位置 | 场景 |
|---|---|
| `SequencePrepPage.jsx:238` | 读取文件进度 |
| `PrimerDesignPage.jsx:1551` | 参考基因组上传/索引进度 |
| `GenomeWorkspace.jsx:765` | 安装预制资源 |

同一个组件里 5 处加了、3 处没加，同一个控件被读成两种东西——这是不一致，不是有意设计。

新增 `frontend/src/shared/lib/decorativeIndicators.test.js` 做守卫。它遍历 `src/features` 下的 `.jsx`，把「含 `<Loader2`、同行有 `aria-hidden` 之外、又渲染了文字标签」的调用点列出来，断言为空。

**验证它有牙**：回退 `GenomeWorkspace.jsx:765` 那一处，测试失败并精确指到该行号；恢复后通过。断言不是摆设。

## 改动二：表格数字等宽——以及它其实没用

`.table-wrap td` 原本没有 `font-variant-numeric`，只有 `.stat-value` 有。对引物设计工具来说 Tm、GC%、坐标、长度全是数字，比例数字会让列视觉抖动，所以按规范加上了。

**然后实测把这个改动否掉了。** 浏览器里量同一串文字在 `tabular-nums` 与 `normal` 下的宽度：

| 字符串 | tabular-nums | normal |
|---|---|---|
| `111` | 22.88 | 22.88 |
| `888` | 22.88 | 22.88 |
| `1.0` | 18.47 | 18.47 |
| `60.5` | 26.09 | 26.09 |

**完全相同。HarmonyOS Sans 的数字字形本身就是等宽的。** `getComputedStyle` 确认规则已应用（`tabular-nums`），但像素宽度一个都没变——这条 CSS 对当前字体**零视觉影响**。

保留它的理由只剩一个，且是防御性的：字体栈是 `"HarmonyOS Sans", …, ui-sans-serif, system-ui, …`，一旦 HarmonyOS 字体不可用（Linux 容器、字体未打包）而回退到某个比例数字字体，等宽属性不会跟着丢。成本为零，收益是「不会在未来某次字体回退时静默丢失」。

**不把它记成「改善了可读性」。** 它现在只是保险。

这条也记下了一个通用教训：**声明生效 ≠ 用户看得见变化**。`getComputedStyle` 返回新值只能证明规则被解析，不能证明像素动了。两者之间必须量一次实际尺寸。

## 发现三：僵尸依赖（报告，不改）

`package.json` 声明了 `@tanstack/react-virtual: ^3.14.5`，`src/` 下**零引用**（`grep -rn "react-virtual" src/` 空）。Vite 会 tree-shake 掉，所以不进 bundle，改动前后体积差 15 B 全部来自 CSS 与测试。

**没删**，两个理由：一是当前环境里 `npm ci` 无法验证（见下），删依赖改 lockfile 而不验证等于把风险留给下一个人；二是它对用户可见的前端没有任何影响，属于清理而非优化，不该混在这一轮里。

顺带查过结果表格要不要虚拟化：`ResultsPanel.jsx:456/993` 对 `pairs` 直接 `.map()`，无分页。但 `pairs` 是后端按 `opt_size` 返回的最优对数（默认 3），不是万级列表——**这不是虚拟化场景**，P1 库规模那类问题在那里已经用 50 行分页解决了。

## 门禁

| 命令 | 结果 |
|---|---|
| `npm run lint` | exit 0 |
| `npm run test:run -- …singleThread=true` | **67 files / 500 tests passed**（exit 0，新增 1 文件 1 测试） |
| `npm run build` | exit 0 |
| `node scripts/sync-web-assets.mjs` | 35 assets |
| `node scripts/check-frontend-budget.mjs` | +5,021 B（限 15,360 B，未重新基线） |

**后端无改动**，后端门禁未重跑。

## 未验证

- **本轮一度撞上环境退化**：node 进程无法创建线程（`pthread_create: Resource temporarily unavailable`），`vitest` 与 `node -e` 全部卡死。改用 Python 做同样的文件扫描完成了修复，之后 node 自行恢复。**这不是系统限制**——机器 1 TB 内存、976 GB 可用、`ulimit -u` 380 万、进程数 2421。是 harness 的 bash bootstrap 层，本项目此前已记录过两次。
- **CSS 改动的视觉对比**只在计算样式与测量宽度层面做了，**没有像素级 diff**（改动前后各截一张同一表格区域）。结论「零视觉影响」来自宽度测量，不来自截图比对。
- **表格只测了注入的 `.table-wrap`**。项目里没有统一的表格组件，各页面各写各的，真实表格的 class 是否全部命中未逐一确认。
- **窄屏、主题切换、键盘导航**仍未查（本项目连续三轮缺失）。
- **浏览器版本与窗口尺寸未记录**（连续三轮缺失）。
- **响应式只统计了断点使用次数**（`sm:` 71 次、`lg:` 15 次），没有在 375/768 宽度下实测布局。截图里 1280 宽下右侧存在空白，**未查是布局意图还是浪费**。
- **大列表虚拟化的判断只看了 `pairs` 一处**，其他页面的长列表未扫。
