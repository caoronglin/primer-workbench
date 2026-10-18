# 2026-10-18（第 44 轮）队列满 429 增加 Retry-After 头

> 日期：2026-10-18（第 44 轮，契约/UX 小修）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线

## 1. 问题

第 42 轮验证发现队列满 **429** 响应只有 JSON 描述，没有标准 HTTP `Retry-After` 头，
通用客户端无法按 HTTP 语义退避。

## 2. 变更

- `AppError` 增加可选 `headers`（默认空）；统一错误响应把 `headers` 传给 `JSONResponse`；
- `JobQueueFullError` 设置 **`Retry-After: 1`**；其它错误默认不变。

## 3. 真实 HTTP 验证

容量限制服务器（max_workers=1/queue=1/io=1）下 3 个 CDS 任务同时提交：1 个
**429 + `retry-after: 1`**，2 个 202；429 body 仍为 `job_queue_full`。取消两个已接受任务后队列恢复空闲。
证据：[Retry-After 头](evidence/2026-10-18-retry-after-header/README.md)。

## 4. 测试

`tests/test_job_executor_scheduler.py` 队列满用例新增 `error.headers == {"Retry-After": "1"}`；
该文件 **14 passed**。

## 5. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量） | **1927 passed, 1 skipped, 34 deselected, 1 warning, 382.76 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 6. 回滚单元

- 代码：`errors.py` 的 `headers` 字段/统一响应传递、`JobQueueFullError` 头的设置，
  + `test_job_executor_scheduler.py` 断言一起回滚；回滚后 429 无 Retry-After。
- 文档：本文件、Retry-After 证据、`plan.md` §66、`docs/README.md` 可独立回滚。

## 7. 未验证 / 仍开放

- 前端未消费 Retry-After（任务提交 UI 未改；上传重试有自己的退避）；未测其它错误类型加 headers。
- 浏览器类型筛选交互复测仍受宿主线程耗尽阻塞（非产品回归）。
- 峰值 RSS 硬预算、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 8. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §66；新证据目录 `2026-10-18-retry-after-header/`。
