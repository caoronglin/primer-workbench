# 2026-10-18 真实浏览器 10,000 行库的交互延迟（代理指标）

> 环境：agent-browser 0.27.0 / HeadlessChrome 154；隔离后端 + 10,000 个合成 genome（`#/genome`）。
> 目的：在真实 Chromium 中给「翻页/搜索」交互延迟一个可复现的代理测量（不是正式 INP/Event Timing，见限制）。

## 测量方式

单次长脚本：打开库页 → 轮询到 50 行出现 → 记录 navigation/FCP/resource timing → 点击「下一页」并轮询页码变为 `第 2 / 200 页` →
在搜索框用原生 setter+`input` 事件输入 `strain 123`，轮询计数文案变化。所有等待均 10–25 ms 轮询，时间为 `performance.now()` 差值。

## 结果（单次，warm page cache，合成库）

| 指标 | 观察 |
|---|---:|
| First Contentful Paint | **196 ms** |
| 首屏 50 行可见（相对 navigationStart） | **887 ms** |
| `GET /api/v1/genomes?limit=50`（冷进程首个列表请求） | **657 ms / 28,252 B** |
| 点击「下一页」→ 第 2/200 页渲染 | **11 ms**（2 s TTL 快照内） |
| 搜索输入 → 结果/计数更新 | **286 ms**（含前端 250 ms 防抖；实际请求约 14–20 ms） |
| 搜索后状态 | `本页 11 条 · 匹配 11 条`（`strain 123` 子串匹配） |

截图：[inp-library-10k.png](inp-library-10k.png)（搜索后页面）。

## 解读

- 分页交互在 TTL 内是毫秒级（11 ms），说明第 8–9 轮的懒加载 + TTL 复用对真实浏览器交互有效；
- 首屏 887 ms 中 657 ms 是冷进程首次列表请求（服务端懒加载索引），剩余为渲染/提交；
- 搜索 286 ms 中约 250 ms 是既有前端防抖，服务端实际请求 ~14–20 ms，属预期设计。

## 第 18 轮正式 INP 尝试（未完成）

尝试用 `PerformanceObserver({type:"event", buffered:true})` + agent-browser 的真实 `find role button click` 采集 Event Timing：
观察器可安装、页面首屏正常，但浏览器的 CLI 会话在 `find/click` 后再次变成 `about:blank`，点击未生效、无 event entries。
因此**正式 INP/A 真实输入测量仍未完成**；本目录仅有上述单次代理测量。

## 限制 / 未验证

- **不是正式 INP**：未使用 PerformanceEventTiming/真实用户输入（脚本合成 input/click），单次测量，无 P50/P95 分布；
- 未测 TTL 过期后的翻页延迟（预期约 200 ms，第 9/13 轮服务层数据），未测移动端/慢速 CPU 节流；
- 合成库与真实库的 payload/seqids 差异存在；未做 4×/6× CPU 节流下的长任务观察；
- 正式 INP 需要真实用户输入 + PerformanceObserver("event") 统计，仍未验证。
