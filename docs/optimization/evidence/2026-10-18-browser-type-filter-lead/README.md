# 2026-10-18 真实 B73 浏览器：注释类型筛选 UI 验证（Lead 复核）

> 状态：验证成功；真实 `primer-data` B73 + Chromium HeadlessChrome 154 / agent-browser 0.27.0。
> 说明：委派 subagent 的 driver 误把类型筛选当成原生 `<select>`，等待 `select[aria-label="注释类型"]` 超时并记为失败；
> Lead 复核前端源码（`frontend/src/components/ui/select.jsx` → `SearchableSelect`）后确认实际是
> `button[role=combobox][aria-label="注释类型"]` + `[role=option]`，按正确控件重新验证成功。

## 流程

`#/primer-design` → 选择 `mazie_b73_v5_gnome` → 打开「按染色体坐标设计」→ chr1:100000 → 提取区域
（`#design-sequence` 长度 1,001）→ 打开注释类型 combobox。

## 结果

| 项 | 值 |
|---|---|
| 特性元素（过滤前） | **6** 个 `[data-feature-id]` |
| 筛选控件 | `button[role=combobox][aria-label="注释类型"]` |
| 选项 | `全部`、`exon (68,813)`、`CDS (61,506)`、`five_prime_UTR (14,313)`、`three_prime_UTR (12,482)`、`mRNA (10,967)`、`gene (5,892)`、`chromosome (1)` |
| 选项数 | 8 |
| 选择 `exon (68,813)` 后 | 特性元素 **5** 个（过滤生效） |

截图：[type-filter-exon.png](type-filter-exon.png)。

## subagent 自我纠正（独立佐证）

subagent 在首轮误判后自行修正 driver（`stage2-filter.js`），在 `2026-10-18-browser-annotation-filter/` 记录：
filter found=true，options 与上方一致，`featureCountBefore=6 / featureCountAfter=5`，`chipText="仅显示 exon"`，
API 中位 20.5 ms / P95 42.1 ms（9 个请求，无 >200 ms）；`filterHasSearchField=true`。
该目录的 event timing 仍全部 `isTrusted=false`，`longTaskCount=0`，因此**不能**作为正式 INP。

## 结论

第 23/29 轮遗留的「浏览器注释类型筛选 UI 未确认」在本轮**实际验证可用**：B73 旧存储经第 33 轮惰性类型目录
后，类型筛选能在真实页面列出完整类型与计数，并实际缩小上下文特性集合。委托 subagent 的「filter 不存在」结论
是选择器假设错误（原生 select vs 自定义 combobox），不是产品缺陷。

## 限制

- 只验证 reference 轨道、一个窗口、一次类型选择；未做 repeat 轨道筛选/多次切换/键盘可访问性。
- 未取得正式 INP：本轮只验证 UI；subagent 收集的 event timing 条目 `isTrusted=false`，不能作为 INP 依据。
