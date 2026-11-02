# 2026-10-18（第 11 轮）上传损坏 fuzz、库页并发/响应隔离测试与 10,000 行浏览器首屏验证

> 日期：2026-10-18（第 11 轮）
> 状态：**测试/验证为主，无产品代码变更；全量门禁通过**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改变任何科学/上传/列表语义；本轮的「响应隔离」测试固化既有 API 行为

## 1. 上传 gzip 损坏 fuzz（22 个新用例）

第 7 轮修复了 deflate 体中段 `zlib.error` 逃逸；本轮把损坏形态扩成 fuzz，全部断言「只允许既有 4xx 校验错误或成功、
失败时零残留」：

- CRC32/ISIZE 尾损坏（deflate 完整但 gzip 校验失败）；
- 截断于 10/18/25/64/400 字节；
- 5 个种子 × 每次 4 个随机字节位翻转（可能损坏 deflate，也可能落在填充区仍有效）；
- 每条分别覆盖 `save_stream`（直传/流式）与分块 `complete_upload` 两条路径。

`tests/test_upload_io_passes.py`：**80 passed**（原 58 + 22 个 fuzz 用例）。随机位翻转若仍产生有效 gzip，测试还断言存储字节等于
`gzip.decompress` 的结果，防止「无异常但内容错」的静默失败。

## 2. 模板库并发读与 API 响应隔离

- `test_concurrent_page_reads_are_consistent`：120 行库、8 线程并发 48 次分页读 + 8 次全量 eager 读，
  断言每页 total=120、行数符合 offset、全量行数 120（TTL 快照与缓存锁在并发下无异常）。
- `test_api_page_payloads_are_detached_from_the_service_cache`：GET 分页响应后原地修改返回 JSON 的嵌套字段与 name，
  再次 GET 不受影响——固化「API 层序列化不会把可变嵌套结构泄漏回服务缓存」的契约（第 10 轮缓存直接持有刷新快照后的安全边界）。
- `tests/test_genome_list_pagination.py`：**24 passed**（原 22 + 2）。

## 3. 真实浏览器 10,000 行库首屏

隔离后端 + 10,000 个合成 genome，真实 Chromium（agent-browser 0.27.0 / HeadlessChrome 154）冷导航：

| 指标 | 观察 |
|---|---|
| 首屏 50 行可见（相对 navigationStart） | **403 ms** |
| First Contentful Paint | **156 ms** |
| `GET /api/v1/genomes?limit=50` | duration **222 ms**、transfer **28,252 B** |
| 行数/总数/页码 | 50 / 10,000 / 第 1 / 200 页 |
| 独立 cold server `curl` 首页 | 683 ms（宿主负载波动） |

证据：[10k 浏览器首屏](evidence/2026-10-18-browser-10k-library/README.md)（含截图）。设计页全量列表加载因浏览器会话异常变为
`about:blank` 未取得数据，**未验证**，下轮重测。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1881 passed, 1 skipped, 34 deselected, 1 warning, 420.91 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用 84 files / 609 tests、lint/build/预算通过 | 0 |

## 5. 回滚单元

- 本轮无产品代码变更；回滚 = 回滚 `tests/test_upload_io_passes.py` 的 fuzz 段与
  `tests/test_genome_list_pagination.py` 的并发/响应隔离 2 项，以及本文件/浏览器证据 `2026-10-18-browser-10k-library/`。

## 6. 未验证 / 仍开放

- 浏览器设计页（`#/primer-design`）全量列表加载未取得资源计时（会话异常）；INP/交互、移动端、并发多标签未测。
- fuzz 只覆盖单 member、单线程；多 gzip member、尾随垃圾字节、BGZF 大文件、并发上传压测未测。
- 慢盘/冷盘、真实 10,000 行库、真实浏览器 LCP 的统计分布（本轮为单次）未做。
- 冷全量 HTTP 墙钟、缓存嵌套共享契约的长期维护、引物设计 Python 包装侧仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §33；新证据目录 `2026-10-18-browser-10k-library/`。
