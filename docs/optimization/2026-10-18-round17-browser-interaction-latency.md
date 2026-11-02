# 2026-10-18（第 17 轮）10,000 行库真实浏览器交互延迟代理测量

> 日期：2026-10-18（第 17 轮，验证轮）
> 状态：**无产品代码变更**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线

## 1. 结果

隔离后端 + 10,000 个合成 genome，真实 Chromium（agent-browser 0.27.0 / HeadlessChrome 154）单次长脚本：

| 指标 | 观察 |
|---|---:|
| First Contentful Paint | 196 ms |
| 首屏 50 行可见（相对 navigationStart） | 887 ms |
| `GET /api/v1/genomes?limit=50`（冷进程首个列表请求） | 657 ms / 28,252 B |
| 点击「下一页」→ 第 2/200 页渲染 | **11 ms**（2 s TTL 快照内） |
| 搜索输入 → 结果/计数更新 | **286 ms**（含 250 ms 前端防抖；服务端约 14–20 ms） |

证据：[浏览器交互延迟代理测量](evidence/2026-10-18-browser-inp-10k/README.md)（含截图）。

## 2. 判读

- 翻页交互毫秒级，验证第 8–9 轮「懒加载 + TTL 复用」在真实浏览器生效；
- 首屏 887 ms 中 657 ms 为冷进程首个列表请求（服务端懒加载索引），其余为渲染；
- 搜索 286 ms 主要来自既有 250 ms 防抖，属预期设计。

**明确不是正式 INP**：未用 PerformanceEventTiming/真实用户输入，单次、无分布；TTL 过期后翻页、移动端、CPU 节流、正式 INP 仍未验证。

## 3. 门禁说明

本轮无产品代码变更，产品树与第 15 轮全量门禁一致：
后端 **1899 passed / 1 skipped / 34 deselected, exit 0**（360.99 s）、前端 **85 files / 610 tests**、Ruff/版本同步/资源对账通过。
本轮复跑静态检查（§4）。

## 4. 静态检查（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异 | 0 |
| `git diff --check` | 无空白错误 | 0 |

## 5. 回滚单元

- 本轮无代码变更；回滚 = 删除本文件、`2026-10-18-browser-inp-10k/` 证据与 `plan.md` §39/`docs/README.md` 条目。

## 6. 未验证 / 仍开放

- 正式 INP（PerformanceEventTiming 真实输入、P50/P95）、TTL 过期后翻页、移动端与 CPU 节流未测。
- 慢盘/冷盘、远程网络 gzip 墙钟、真实 10k 行库统计分布、引物设计包装侧仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §39；新证据目录 `2026-10-18-browser-inp-10k/`。
