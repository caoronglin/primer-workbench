# 2026-10-18 键盘可访问性 / 多轮 trusted INP 代理（subagent 结果）

> 状态：**主要通过，一项检查是测试顺序伪失败**。真实 B73 + Chromium；无产品代码改动。

## 结果

- 页面：chr1:1,000,000 提取成功，序列 1,001 bp、**49** 个特性节点；类型 combobox 存在（不是原生 select）。
- 键盘：**120 次 Tab 可达**类型触发器（理论 DOM tab index 68）；`ArrowDown` 打开 listbox 并暴露 8 个 option；
  `Enter` 提交选中并归还焦点；`Escape` 关闭。
  subagent 的 `escape_returns_focus_to_trigger=false` 出现在 `Enter` 已关闭 listbox 之后，**不是有效的 Escape-while-open 测试**；
  Lead 复测打开状态 Escape：`aria-expanded=false`、焦点正确回到触发器。
- 多轮 trusted INP 代理（Event Timing）：**160** 个 trusted 条目，n=5 轮中 4 轮有条目；
  每轮最大值 P50 **20 ms** / P95 **24 ms** / max **24 ms**；全部条目 P50 24 / P95 48 / max 72 ms。
  限制：`durationThreshold=16` 漏报 <16ms、Chromium 8ms 量化、n=5 远低于 web-vitals n>=50 要求，**不是实验室级 INP**。
- repeat：类型 options **不含 repeat**；50 kb 窗口 repeat「本页 25 条 · 窗口共 25 条」，无分页（页大小内）；
  repeat 是独立轨道，不是「注释类型」。

## 文件

`result.json`（完整原始测量）、`flow.sh`/`analyze.py`（driver/汇总）、`shots/`（3 张截图）。
Lead 独立复核见 [../2026-10-18-browser-keyboard-lead/README.md](../2026-10-18-browser-keyboard-lead/README.md)。

## 限制

- n=5 单页面 trusted 交互，不是正式 INP 基线；未做 CPU/网络 throttling、未做 50 次交互/98th percentile grouping。
- Tab 到达需要 120 次，说明 SVG 特性节点在 tab 顺序中较多；这是可访问性改进候选，但本轮未改产品。
- 未测 Shift+Tab/Home/End、其它浏览器。
