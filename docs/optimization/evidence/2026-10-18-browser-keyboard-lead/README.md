# 2026-10-18 浏览器键盘可访问性（Lead 修正）与 INP 限制

> 状态：键盘核心交互**已验证**；Tab 可达性与正式 INP 未取得。真实 B73 + Chromium；无产品代码改动。

## 结果（chr1:1,000,000，1,001 bp / 49 个特性节点）

| 步骤 | 观察 |
|---|---|
| 聚焦类型触发器 `button[role=combobox][aria-label="注释类型"]` | — |
| `ArrowDown` | `aria-expanded=true`，出现 8 个 option；焦点进入 listbox 内搜索框（INPUT） |
| `Enter` | 选中 `全部`，特性数 49，焦点返回触发器「注释类型」 |
| `Escape`（listbox 打开时） | `aria-expanded=false`，焦点**返回触发器「注释类型」** |

结论：自定义 combobox 的 **Tab 可达（subagent 实测 120 次 Tab，理论 DOM tab index 68）、ArrowDown 打开、Enter 提交、Escape 关闭并归还焦点**路径可用。
subagent 报的 `escape_returns_focus_to_trigger=false` 发生在 Enter 已关闭 listbox 之后，不是有效的 Escape-while-open 测试；Lead 复测打开状态 Escape 焦点正确回到触发器。

## INP

安装了 `PerformanceObserver({type:'event', durationThreshold:16, buffered:true})`，但在本次 trusted `press`/`focus` 交互后
**没有捕获到任何 event timing 条目**（`window.__ev` 长度 0），因此 **正式 INP 未取得**。
不要用 subagent 早前 `isTrusted=false` 的 24–32 ms 代理值当性能基线。

## repeat 轨道

类型 options 不含 repeat；本窗口 repeat 摘要「本页 4 条 · 窗口共 4 条」，小于 page size，**没有分页可测**。
repeat 是独立轨道，不是「注释类型」，符合设计。

## 限制

- 只做一次键盘序列；未做 Tab 步数、Shift+Tab、Home/End、多浏览器。
- 未取得可信 Event Timing；需要更早安装 observer/避免页面重载后再测。
