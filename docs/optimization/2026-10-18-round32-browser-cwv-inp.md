# 2026-10-18（第 32 轮）真实数据页面 CWV + INP 尝试

> 日期：2026-10-18（第 32 轮，验证）
> 状态：**页面加载指标已测；正式 INP 未取得（诚实记录）**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线

## 1. 页面加载（真实 B73 数据，3 次/路由 P50）

| 路由 | TTFB | LCP | FCP | CLS |
|---|---:|---:|---:|---:|
| `#/genome` | 3.2 ms | 88 ms | 56 ms | 0.04 |
| `#/batch` | 2.9 ms | 64 ms | 56 ms | 0 |
| `#/primer-design` | 3.3 ms | 104 ms | 52 ms | 0 |

初始冷启动 `#/primer-design`：TTFB 43.5 ms、LCP 360 ms、FCP 200 ms（随后 warm 降至上表）。
TTFB 是 loopback 值，不代表远程网络。证据：[CWV/INP](../optimization/evidence/2026-10-18-browser-cwv-inp/README.md)。

## 2. 正式 INP：未取得（不冒充）

- `agent-browser vitals` 无交互时没有 INP；
- 真实鼠标事件的多命令尝试在点击前会话退化为 `about:blank`（工具脆弱）；
- 单脚本 DOM 合成点击 + `PerformanceObserver('longtask')` 代理：B73 提取区域 → 1,001 bp、6 个特性，
  交互开始后 **0 个 ≥50 ms 长任务**。这是主线程阻塞代理，**不是 INP 达标**。

## 3. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮未改前端） | 0 |
| 后端全量 | 本轮无产品/测试行为变更，沿用第 31 轮 **1918 passed / 1 skipped / 34 deselected, exit 0** | 0 |

## 4. 回滚单元

- 本轮无代码变更；回滚 = 删除本文件与 CWV 证据。

## 5. 未验证 / 仍开放

- **正式 INP/真实输入**（需要可信输入或人工 DevTools；agent-browser 会话在鼠标命令前退化）。
- 移动端视口/CPU 降速、冷 page cache、远程网络 TTFB、CLS 0.04 的具体元素。
- legacy 首次建索引、慢盘/冷盘、远程 RTT 上传吞吐、远程 gzip 墙钟、真实 10k 库统计仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §54；证据目录 `2026-10-18-browser-cwv-inp/`。
