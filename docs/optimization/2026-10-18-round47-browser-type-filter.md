# 2026-10-18（第 47 轮）真实浏览器注释类型筛选验证（纠正 subagent 误判）

> 日期：2026-10-18（第 47 轮，验证；subagent 尝试 + Lead 纠正）
> 状态：**验证成功，无产品代码变更**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示：配额恢复后继续 dispatch subagent；Docker/跨平台项不做

## 1. subagent 尝试与误判

派出的浏览器 subagent 成功驱动页面：B73 模板选择、坐标模式、提取区域（1,001 bp，201 ms）、
6 个特性渲染；但把「注释类型」筛选当成原生 `<select aria-label="注释类型">`，等待 30 s 超时并记录为失败。
复核前端源码发现 `Select` 实为 `SearchableSelect` 自定义 combobox（`button[role=combobox]` + `[role=option]`），
subagent 的失败是**选择器假设错误**，不是产品缺陷。

## 2. Lead 纠正验证（真实 B73 + Chromium）

| 项 | 值 |
|---|---|
| 特性元素（过滤前） | **6** |
| 控件 | `button[role=combobox][aria-label="注释类型"]` |
| 选项 | `全部`、`exon (68,813)`、`CDS (61,506)`、`five_prime_UTR (14,313)`、`three_prime_UTR (12,482)`、`mRNA (10,967)`、`gene (5,892)`、`chromosome (1)` |
| 选择 `exon (68,813)` 后 | 特性元素 **5**（筛选生效） |

补充解释（subagent README §5）：该窗口内参考注释只有 1 条且没有 exon，筛选后参考注释被正确过滤（后端直连 `type=exon` total=0）；剩下的 5 个元素全部来自**重复序列轨道**——repeat 是独立轨道，不受「类型」筛选影响，因此计数 6→5 是预期行为，不是筛选只过滤了一部分。

subagent 随后自我纠正 driver（`stage2-filter.js`）并独立复现同一结果：filter found、选项一致、
featureCount 6→5、chip「仅显示 exon」、API 中位 20.5 ms / P95 42.1 ms（无 >200 ms）。
证据：[Lead 复核](evidence/2026-10-18-browser-type-filter-lead/README.md)（含截图） +
[subagent 证据目录](evidence/2026-10-18-browser-annotation-filter/)（README、`result.json`、`events.ndjson`、截图均已归档）。
第 23/29 轮遗留的「浏览器注释类型筛选 UI 未确认」由此关闭；B73 旧存储经第 33 轮惰性类型目录后可正常筛选。

## 3. INP 说明（不冒充）

subagent 的 event timing 条目 `isTrusted=false`（DOM 合成事件），`eventTimingTrusted=0`；尽管其脚本标了 `inpObtained`，不能作为正式 INP；
本轮未取得正式 INP。长任务观测 0 个 ≥50 ms 仅作代理参考。

## 3b. 第二次独立运行（8823，第 48 轮）

另一个 subagent 在 8823 端口独立复跑，结论一致（8 个选项、6→5、chip「仅显示 exon」）；
其筛选交互是 trusted click，取得代理 INP **32 ms（n=1）**，但提取区域为合成点击、`durationThreshold=16` 有漏报/量化，
仍不是正式 INP 基线。证据合并与 runbook 见[第 48 轮](2026-10-18-round48-browser-dual-run.md)。

## 4. 门禁

本轮无产品/测试代码变更；门禁沿用：
- 前端第 45 轮 **627 tests / 87 files**（lint/build/资源同步/预算通过）；
- 后端第 44 轮 **1927 passed / 1 skipped / 34 deselected, exit 0**；
- 文档链接/Ruff/版本同步在归档时复核。

## 5. 回滚单元

- 无代码变更；回滚 = 删除本文件与两份浏览器证据目录（subagent 的 `2026-10-18-browser-annotation-filter/` 与 Lead 的 `2026-10-18-browser-type-filter-lead/`）。

## 6. 未验证 / 仍开放

- 正式 INP（可信输入）；repeat 轨道筛选、多次切换、键盘可访问性未测。
- subagent 的浏览器证据目录含错误结论（等待原生 select 超时），以本轮 Lead 复核为准；归档时在其 README 标注更正。
- gene CDS 峰值 RSS 硬预算、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §69；证据目录 `2026-10-18-browser-type-filter-lead/`，
  并在 subagent 证据目录补更正说明。
