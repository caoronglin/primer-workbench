# 2026-10-18 真实数据页面 Core Web Vitals（3 次/路由）与 INP 尝试

> 状态：页面加载指标已测；**正式 INP 未取得**（记录工具限制与替代证据）。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Chromium HeadlessChrome 154 / agent-browser 0.27.0；
> 真实 `primer-data` B73（隔离后端，loopback）；前端为已构建的生产资源。

## 页面加载（`agent-browser vitals <url> --json`，每路由 3 次，缓存破坏 query）

| 路由 | TTFB P50 | LCP P50 | FCP P50 | CLS P50 | 原始 3 次数值（LCP） |
|---|---:|---:|---:|---:|---|
| `#/genome`（模板库，真实 3 基因组） | 3.2 ms | 88 ms | 56 ms | **0.04** | 176 / 88 / 60 |
| `#/batch` | 2.9 ms | 64 ms | 56 ms | **0** | 96 / 64 / 56 |
| `#/primer-design` | 3.3 ms | 104 ms | 52 ms | **0** | 160 / 100 / 104 |

初始冷启动（同一服务第一次 `#/primer-design`）：TTFB 43.5 ms、LCP 360 ms、FCP 200 ms、CLS 0
（随后 warm 运行降至上表；TTFB 为 loopback，远程网络下不代表该值）。
原始 JSON：[genome-1..3.json](genome-1.json) 等。

## 正式 INP：未取得（诚实记录）

- `agent-browser vitals` 只输出 TTFB/LCP/CLS/FCP；无交互时没有 INP 可报告；
- 尝试用真实鼠标事件（`mouse move/down/up`）再读 `PerformanceObserver('event')`：多命令会话在点击前
  退化为 `about:blank`（agent-browser 会话脆弱，历史同类问题），未得到可信的 event-timing 条目；
- 用单次长脚本 + DOM 合成点击（不可信事件，不计入 Event Timing）加 `PerformanceObserver('longtask')`
  作为**主线程阻塞代理**：B73 chr1:100000 提取区域 → 1,001 bp、6 个注释特性，
  交互开始后 **0 个长任务（≥50 ms）**（extract 实际完成约 0.1–0.2 s，测量脚本尾部另含 1.5 s 固定等待）。
  这只能说明该交互未观察到 ≥50 ms 主线程阻塞，**不能写成 INP 已达标**。

## 限制

- loopback TTFB、warm page cache；每个路由仅 3 次，无 P95；未做移动端视口/降速 CPU 条件。
- CLS 0.04 出现在模板库首次渲染（历史布局数据，非本轮回归）；未定位具体偏移元素。
- 合成点击不产生 Event Timing/INP，正式 INP 仍需可信输入（Playwright/CDP Input 或人工 DevTools）。
