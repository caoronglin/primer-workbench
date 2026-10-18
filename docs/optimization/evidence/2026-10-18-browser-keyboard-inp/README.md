# 2026-10-18 键盘可访问性 / 多轮 trusted INP 代理（subagent 结果）

> 状态：**主要通过，一项检查是测试顺序伪失败**。真实 B73 + Chromium；无产品代码改动。

## 结果

- 页面：chr1:1,000,000 提取成功，序列 1,001 bp、**49** 个特性节点；类型 combobox 存在（不是原生 select）。
- 键盘：**120 次 Tab 可达**类型触发器（理论 DOM tab index 68）；`ArrowDown` 打开 listbox 并暴露 8 个 option；
  `Enter` 提交选中并归还焦点；`Escape` 关闭 listbox。
  **焦点归还存疑**：subagent 两次独立测量 Escape 后焦点分别落 BODY 与「查看说明」按钮，Lead 一次成功；
  没有定位到机制，不能记 pass，需要复现/修复。
- trusted INP 代理（Event Timing）：**163** 个 trusted 条目（132 条键盘/Tab 阶段）；
  **有效类型切换仍是 n=1**（修复后的 run 中 rounds 2–4 的 option click 仍未提交请求类型；failed_steps 明确记录）（driver 大小写 bug 使 5 轮中仅 1 轮真正切换，此前 n=5/4 轮说法已更正）；
  全部 trusted 条目 P50 **16** / P95 **40** / max **56 ms**（含键盘 Tab 走查，不是筛选 INP），**不能给 n=5 分位数**。
  限制：`durationThreshold=16` 漏报 <16ms、Chromium 8ms 量化、n=1 有效切换，**不是实验室级 INP**；本次另观测到 **1 个 51 ms longtask**。
- repeat：类型 options **不含 repeat**；50 kb 窗口 repeat「本页 25 条 · 窗口共 25 条」，无分页（页大小内）；
  repeat 是独立轨道，不是「注释类型」。

## 文件

`result.json`（完整原始测量）、`flow.sh`/`analyze.py`（driver/汇总）、`shots/`（3 张截图）。
Lead 独立复核见 [../2026-10-18-browser-keyboard-lead/README.md](../2026-10-18-browser-keyboard-lead/README.md)。

## 限制

- n=5 单页面 trusted 交互，不是正式 INP 基线；未做 CPU/网络 throttling、未做 50 次交互/98th percentile grouping。
- Tab 到达需要 120 次，说明 SVG 特性节点在 tab 顺序中较多；这是可访问性改进候选，但本轮未改产品。
- 未测 Shift+Tab/Home/End、其它浏览器。
