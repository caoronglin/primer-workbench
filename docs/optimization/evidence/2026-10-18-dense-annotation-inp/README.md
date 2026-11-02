# 2026-10-18 注释密集位点 / repeat 轨道 / 键盘 / INP 浏览器验证（部分失败，Lead 复核）

> 状态：**部分完成**。subagent 的完整 driver 因选择器错误未到达提取步骤；Lead 用修正后的单次 eval 完成
> 密集位点与类型筛选验证；键盘可访问性与正式 INP **未取得**。真实 B73 + Chromium，只读，未改产品代码。

## 1. subagent 完整 run 为什么失败（原始证据不看空）

`run.sh` 单次 Bash 调用成功跑完 6 分钟并留下 `events.ndjson`/`raw/`/`screenshots/`/`result.json`，但
`driver.js` 有两个选择器错误：

- 期望 `#design-coordinate-position`，实际输入框是 `#coordinate-position`；
- seqid 等待 `last=false` 的 listbox 逻辑超时；
- 因此「提取区域」按钮从未出现，后续注释面板/类型筛选/键盘/INP 全部在空状态下超时。

`result.json`（由修正后的 `make_report.py` 生成）如实标记 task 1–4 为 FAILED；`errors_in_page` 有 9 条超时。
**这不是产品缺陷**：同页面同数据在 Lead 修正选择器后一次通过（见下）。

## 2. Lead 修正后的密集位点验证（成功）

单次 eval（`#coordinate-position`、DOM 选择模板/坐标/位置，合成点击「提取区域」）：

| 项 | 结果 |
|---|---|
| 位置 | chr1:1,000,000，提取序列 **1,001 bp** |
| 注释元素（过滤前） | **49** 个 `[data-feature-id]` |
| reference 窗口摘要 | 本页 **34** 条（窗口共 34） |
| repeat(TE) 轨道摘要 | 本页 **4** 条（窗口共 4）——repeat 是独立轨道，不是「类型」 |
| 类型筛选控件 | `button[role=combobox][aria-label="注释类型"]`，8 个选项 |
| 选项 | `全部 / exon (68,813) / CDS (61,506) / five_prime_UTR / three_prime_UTR / mRNA / gene (5,892) / chromosome` |
| 选择 `gene (5,892)` 后 | `[data-feature-id]` **49 → 4** |

原始结果：[lead-dense-eval.json](lead-dense-eval.json)；subagent 运行原始日志：[events.ndjson](events.ndjson)、
[result.json](result.json)、截图目录 `screenshots/`。

## 3. repeat 轨道筛选/分页

本窗口 repeat(TE) 只有 **4** 条，少于每页 500，故**没有分页控件**；未在 repeat 记录更多的位点验证分页/翻页。
repeat 不作为「注释类型」出现在筛选中，符合设计（`GenomeContextPanel.jsx` 把 repeat 当轨道）。

## 4. 键盘可访问性（未完成，如实记录）

subagent 的键盘探针：模板 combobox 可通过 Tab 到达（在可 Tab 元素中第 20 个），但 `ArrowDown` 未能打开 listbox
（`expanded=false, optionCount=0`），`Escape` 后焦点停在 `#coordinate-position` 而非 combobox；类型 combobox 因
提取未完成而根本不存在。结论：**键盘可访问性未验证通过**，需要修复 driver 后重跑，不应写成可用。

## 5. 正式 INP（未取得）

Event Timing observer 共 29 条事件、13 个 interaction，但 **`isTrusted` 全为 false**（`trusted=0`），
p50 16 ms / max 64 ms 只是不可信代理值；`longtask` 0 个 ≥50 ms。**不能作为正式 INP 或性能基线**。
提取区域使用合成点击（trusted 点击在该宿主会崩 renderer）。

## 6. 限制 / 后续

- 密集位点只验证了 reference+repeat 摘要与类型筛选一次；repeat 分页、更多类型切换、多轮 INP 未完成。
- 键盘可访问性需要修 driver 后重测（类型 combobox 的 Tab/ArrowDown/Enter/Escape、焦点归还）。
- 浏览器环境仍受宿主 `fork/pthread` EAGAIN 影响；本次完整 run 虽成功但 driver 逻辑错误导致空状态。
- 未改产品代码；工作树另包含 gene CDS/网络测量等改动，由 Lead 统一验收。
