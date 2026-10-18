# 2026-10-18（第 12 轮）gzip 多 member/尾随数据一致性测试与设计页 10k 全量列表实测

> 日期：2026-10-18（第 12 轮）
> 状态：**验证/测试为主，无产品代码变更；全量门禁通过**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线

## 1. gzip 多 member / 尾随数据一致性（7 个新用例）

第 6 轮的 chunk 流单遍路径与 `save_stream` 路径必须对非平凡 gzip 形态给出相同结果；本轮补测并固化：

| 形态 | 行为 |
|---|---|
| 多 member（3 段拼接） | 两条路径都展开全部 member，展开哈希/字节与原文一致 |
| 多 member + 客户端压缩哈希 | 分块路径与 `save_stream` 的 `file_hash`/`file_size` 一致 |
| 合法 member 后接非 gzip 垃圾 | 两条路径都返回既有 422「compressed stream is unreadable」且无残留 |
| 合法 member 后接 NUL 填充（gzip 允许的零填充） | 两条路径都接受，展开内容正确 |

`tests/test_upload_io_passes.py`：**87 passed**（原 80 + 7）。

## 2. 设计页在 10,000 行库上的全量列表实测（补第 11 轮未验证项）

真实 Chromium + 隔离后端 + 10,000 个合成 genome：

| 指标 | 观察 |
|---|---|
| FCP | 196 ms |
| `GET /api/v1/genomes`（模板选择器使用的全量兼容路径） | **4,172 ms / 5,575,519 B** |
| 模板选择器 | 存在（`参考模板` combobox） |

对照：同一库页走分页接口时为 222 ms / 28,252 B（第 11 轮）。**设计页仍支付 5.58 MB / 4.17 s 冷加载**，是当前最大剩余前端热点。
优化需要跨页面改造：给模板选择器提供轻量投影（id/name/indexed/seqids/注释标记）或改 `useGenome(id)` 按需取详情，
本轮仅测量、未实施（不声称已优化）。证据：[10k 浏览器证据](evidence/2026-10-18-browser-10k-library/README.md)。

## 3. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1888 passed, 1 skipped, 34 deselected, 1 warning, 483.58 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用 84 files / 609 tests、lint/build/预算通过 | 0 |

## 4. 回滚单元

- 本轮无产品代码变更；回滚 = 回滚 `tests/test_upload_io_passes.py` 的 7 个 gzip 形态用例，以及本文件/浏览器证据的设计页小节。

## 5. 未验证 / 仍开放

- 设计页全量列表的优化（轻量投影/按需详情）未实施；4,172 ms/5.58 MB 为单次冷导航实测，未做统计分布。
- gzip 其他边缘（超多 member、member 间大段填充、BGZF 大文件、并发上传）未测。
- INP/交互延迟、移动端、多标签未测；慢盘/冷盘、真实 10k 库未测。
- 冷全量 HTTP 墙钟、缓存嵌套共享契约、引物设计 Python 包装侧仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §34；浏览器证据 README 增加设计页小节与截图。
