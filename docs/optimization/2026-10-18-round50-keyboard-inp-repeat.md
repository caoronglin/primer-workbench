# 2026-10-18（第 50 轮）注释密集位点 / 键盘可访问性 / 多轮 trusted INP 代理 / repeat 轨道

> 日期：2026-10-18（第 50 轮，浏览器验证）
> 状态：**验证完成（部分为代理指标）**；无产品代码变更。基线提交 `e9fe0e8`（第 49 轮已提交）。
> 用户指示：继续用 subagent，Lead 决策；Docker/跨平台不做；不改科学判据。

## 1. 注释密集位点（B73 chr1:1,000,000）

- 提取序列 **1,001 bp**，`[data-feature-id]` **49** 个；
- reference 窗口「本页 34 条 · 窗口共 34 条」；repeat(TE) 轨道「本页 4 条 · 窗口共 4 条」；
- 注释类型 combobox：8 个选项（全部 / exon 68,813 / CDS 61,506 / five_prime_UTR / three_prime_UTR / mRNA / gene 5,892 / chromosome）；
  选择 `gene (5,892)` 后 `[data-feature-id]` **49 → 4**。
- subagent 的完整 driver 曾因 `#design-coordinate-position`（实际 `#coordinate-position`）选择器错误未提取成功，
  `result.json` 标记 FAILED；Lead 修正后单次 eval 复测成功（见证据）。

## 2. 键盘可访问性

subagent 的 120 次 Tab 试验（理论 DOM tab index 68）：

| 检查 | 结果 |
|---|---|
| Tab 到达类型 combobox | ✅（120 次 Tab） |
| ArrowDown 打开 listbox / 暴露 options | ✅（8 个 option，焦点进入搜索框） |
| Enter 提交选中 / 关闭 / 焦点归还触发器 | ✅ |
| Escape（listbox 打开时）关闭并焦点归还 | ✅（Lead 复测） |
| subagent 的 `escape_returns_focus=false` | 伪失败：其 Enter 已先关闭 listbox，再按 Escape 不是有效测试 |

结论：自定义 combobox 的核心键盘路径可用；**120 次 Tab 才到**说明大量 SVG 特性节点占据 tab 顺序，
是可访问性改进候选（未改产品）。

## 3. 多轮 trusted INP 代理（不是实验室级 INP）

Event Timing（`durationThreshold=16`，只收 trusted）在 5 轮类型筛选交互中：

- trusted 条目总数 **160**；5 轮中 4 轮有上报（1 轮交互 <16ms 未上报）；
- 每轮最大值：**P50 20 ms / P95 24 ms / max 24 ms**；
- 全部条目：**P50 24 ms / P95 48 ms / max 72 ms**；
- `longtask` ≥50ms：0 个（本次测量内）。

限制：`durationThreshold=16` 漏报快交互、8ms 量化、n=5 远低于 web-vitals 的 50 交互/98th percentile 要求，
无 CPU/网络 throttling，**不能写成正式 INP 或性能基线**；正式 INP 仍开放。

## 4. repeat 轨道

- 类型 options **不含 repeat**（repeat 是独立轨道，不是类型）；
- 50 kb 窗口 repeat「本页 25 条 · 窗口共 25 条」，小于页大小，**无分页可测**；更密集位点未测。

## 5. 门禁

本轮无产品/测试代码变更；沿用第 49 轮：
- 后端全量 **1950 passed / 1 skipped / 34 deselected, exit 0（542.79 s）**；
- 前端沿用第 45 轮 **627 tests / 87 files**（lint/build/资源同步/预算通过）；
- Ruff/版本同步/资源对账/文档链接在归档时复核。

## 6. 回滚单元

- 无代码变更；回滚 = 删除本文件与 `2026-10-18-browser-keyboard-inp/`、`2026-10-18-browser-keyboard-lead/`、
  `2026-10-18-dense-annotation-inp/` 新增证据。

## 7. 未验证 / 仍开放

- **正式 INP**：需要可信输入、≥50 交互/98th percentile、CPU/网络 throttling 的实验室测量；当前只有 n=5 trusted 代理。
- 键盘：Shift+Tab/Home/End、其它浏览器、120 次 Tab 的可访问性改进（未改产品）。
- repeat 分页/更密集位点、类型多轮切换。
- 慢盘/冷盘：无 root/cgroup 控制，只有软件冷缓存，未验证。
- 真实跨网 RTT/gzip 墙钟、>500k CDS 真实库未验证。
