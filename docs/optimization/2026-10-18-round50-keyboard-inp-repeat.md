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
| Escape（listbox 打开时）关闭 | ✅（subagent 与 Lead 均观察到 `aria-expanded=false`） |
| Escape 后焦点归还触发器 | **未验证/存疑**：Lead 1 次成功；subagent 两次独立测量失败（一次落 BODY，一次落「查看说明: 区间坐标」按钮） |

**更正（subagent 复核指出）**：subagent 的 Escape 测试不是伪失败——其 `after_reopen_arrowdown`
快照显示 Escape 前 listbox 明确打开（8 options、焦点在搜索框），Escape 后焦点未回触发器；另一次独立复测焦点落 BODY。
因此准确结论是：**Escape 关闭通过、焦点归还存疑，需要复现/修复**；不能记为 pass，也不能把两次相反观察解释成测试顺序问题。

**120 次 Tab 才到**类型 combobox（前约 100 个停靠点是图谱 SVG 特性行）是本轮实质的可访问性发现，是改进候选（未改产品）。

## 3. 多轮 trusted INP 代理（不是实验室级 INP）

Event Timing（`durationThreshold=16`，只收 trusted）在 5 轮类型筛选交互中：

- trusted 条目总数 **163**（其中 132 条来自 Tab/键盘阶段；其余为筛选点击）；
- **有效类型切换只有 n=1**：run3 的 5 轮中第 2–5 轮因 subagent driver 的 option 匹配大小写 bug（`rules["CDS"]` undefined）
  没有切换成功，value/chip 停在 exon；因此 `per_round_max_ms=[24,16,16,24]` **不能**当作 n=5 的分位数；
- 全部 trusted 条目：P50 **16 ms** / P95 **40 ms** / max **56 ms**（包含 Tab 走查，不是类型筛选 INP）；
- `longtask` ≥50ms：**1 个（51 ms）**（最终 run）。

**更正（subagent 复核指出）**：此前文档写「5 轮中 4 轮有条目 / 每轮 max P50 20、P95 24」高估了样本，
应按 **n=1 有效切换**理解；subagent 已用修复后的 driver 重跑；最终 run 仍是 **n=1 有效切换**（rounds 2–4 的 option click 未提交请求类型），因此不能给出 n=5 分位数。

限制：`durationThreshold=16` 漏报快交互、8ms 量化、n=5 远低于 web-vitals 的 50 交互/98th percentile 要求，
无 CPU/网络 throttling，**不能写成正式 INP 或性能基线**；正式 INP 仍开放；当前只有 n=1 有效筛选轮 + 键盘阶段的 trusted 条目，不能给出 n=5 分位数。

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
