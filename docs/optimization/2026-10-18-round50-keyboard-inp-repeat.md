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

## 2. 键盘可访问性（最终样本：通过，但 Tab 代价高）

subagent 的 120 次 Tab 试验（理论 DOM tab index 68；两次独立运行均为 120）：

| 检查 | 结果 |
|---|---|
| trusted Tab 到达类型 combobox | ✅（第 120 个停靠点） |
| 前 119 个停靠点构成 | SVG 特征行 **54** 个（45%）、BUTTON 42、INPUT 18、SUMMARY 3、A/textarea/body 各 1 |
| ArrowDown 打开 listbox / 暴露 8 options | ✅（焦点进入搜索框，`aria-activedescendant` 指向「全部」） |
| ArrowDown×2 + Enter 提交非默认类型 | ✅（exon，chip「仅显示 exon」，特性 49→25，焦点回触发器） |
| 搜索框输入 `exon` + Enter | ✅（收敛到 1 条，提交成功） |
| Enter 提交默认项「全部」 | ✅（空值是合法提交） |
| Escape（listbox 打开时）关闭 | ✅ |
| Escape 后焦点归还触发器 | **不稳定**：3 次观测 2 次回触发器、1 次落 BODY/无关按钮；机制未定位，按「待复现」处理 |
| 浏览器 page error | 无 |

**结论**：核心键盘路径通过；**第 120 个 Tab 才到**（45% 停靠点是 SVG 特征行）是最实质的可访问性发现，
建议作为改进候选（例如图谱特征改 roving tabindex / 跳过锚点），本轮未改产品。
注意 `result-final.json` 的 `headline.keyboard_verdict=fail` 是 `TAB_LIMIT=1` 的配置假失败，
有效键盘结论在 `result.json`（120-Tab 样本）与 `keyboard.extra_probes`，不要按 headline 引用。

## 3. 多轮 trusted INP 代理（最终样本 n=5 全部有效切换）

Event Timing（`durationThreshold=16`，只收 trusted）主样本 `result-final.json`：

| 轮 | 目标 | 选中值 | 特征节点 | 本轮最大 duration |
|---:|---|---|---:|---:|
| 1 | exon | exon | 25 | 16 ms |
| 2 | CDS | CDS | 23 | 16 ms |
| 3 | gene | gene | 4 | 16 ms |
| 4 | mRNA | mRNA | 4 | 16 ms |
| 5 | 全部 | 空（取消筛选） | 49 | 24 ms |

- 每轮最大值 **P50 16.0 / P95 22.4 / max 24 ms（n=5）**；
- 全部 trusted 条目 **n=40：P50 16.0 / P95 24.4 / max 32 ms**；
- long task **0**；trusted 点击墙钟（CDP 往返）打开 P50 176 ms、选择 P50 185 ms（上界，不是交互本身）。
- 第二独立样本（`result.json`）3 轮有效：每轮最大 P50 32 / P95 32 / max 32 ms。

限制：`durationThreshold=16` 漏报快交互、Chromium 8ms 量化（数值均为 8 的倍数）、n=5 远低于 web-vitals n≥50、
无 CPU/网络 throttling、无 98th percentile/4s 分组——**不是实验室级 INP，不能当正式基线**。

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
- 键盘：Escape 焦点归还待复现、Shift+Tab/Home/End、其它浏览器、120 次 Tab 的可访问性改进（未改产品）。
- repeat 分页（本窗口无分页，未测）、更密集位点、类型多轮切换。
- 慢盘/冷盘：无 root/cgroup 控制，只有软件冷缓存，未验证。
- 真实跨网 RTT/gzip 墙钟、>500k CDS 真实库未验证。
