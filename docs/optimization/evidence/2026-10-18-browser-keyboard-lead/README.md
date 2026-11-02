# 2026-10-18 浏览器键盘可访问性（Lead 修正）与 INP 限制

> 状态：键盘核心交互**已验证**；Tab 可达性与正式 INP 未取得。真实 B73 + Chromium；无产品代码改动。

## 结果（chr1:1,000,000，1,001 bp / 49 个特性节点）

| 步骤 | 观察 |
|---|---|
| 聚焦类型触发器 `button[role=combobox][aria-label="注释类型"]` | — |
| `ArrowDown` | `aria-expanded=true`，出现 8 个 option；焦点进入 listbox 内搜索框（INPUT） |
| `Enter` | 选中 `全部`，特性数 49，焦点返回触发器「注释类型」 |
| `Escape`（listbox 打开时） | `aria-expanded=false`；**焦点归还有冲突**：Lead 一次返回触发器，subagent 两次分别落 BODY/「查看说明」按钮 → 记为未验证/存疑 |

结论：自定义 combobox 的 **Tab 可达（subagent 实测 120 次 Tab，理论 DOM tab index 68）、ArrowDown 打开、Enter 提交、Escape 关闭并归还焦点**路径可用。
**更正**：subagent 的失败不是伪失败——其 `after_reopen_arrowdown` 证明 Escape 前 listbox 已打开；因此「Escape 关闭」通过，但「焦点归还触发器」在多次独立测量中不稳定，不能记 pass。

## 最终复核（subagent 完整 120-Tab + 5 轮样本）

subagent 最终样本确认：键盘核心路径通过；Tab 第 **120** 次到触发器（前 119 停靠点中 **54 个/45% 是 SVG 特征行**）；
ArrowDown/8 options/Enter 非默认 exon（49→25）/搜索输入 exon+Enter/默认「全部」均通过；Escape 关闭通过，
但焦点归还 **3 次观测 2 成功 1 失败 → 待复现**。完整证据见
[../2026-10-18-browser-keyboard-inp/README.md](../2026-10-18-browser-keyboard-inp/README.md)
（主样本 `result-final.json`，120-Tab 样本 `result.json`；其 headline `keyboard_verdict=fail` 是 `TAB_LIMIT=1` 配置假失败）。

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
