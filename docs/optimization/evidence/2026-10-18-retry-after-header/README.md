# 2026-10-18 队列满 429 增加 Retry-After 头（真实 HTTP 验证）

> 状态：已实施并通过门禁；真实 B73 + 独立 uvicorn，容量限制同第 42 轮。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8；
> `PRIMER_MAX_WORKERS=1 PRIMER_JOB_QUEUE_SIZE=1 PRIMER_JOB_IO_WORKERS=1`。

## 变更

`AppError` 增加可选 `headers`；`JobQueueFullError` 设置 **`Retry-After: 1`**；
统一错误响应把 `headers` 传给 `JSONResponse`（其它错误默认无该头）。

## 真实 HTTP 验证（3 个 CDS 任务同时提交）

| 提交 | 状态 | 响应头 |
|---|---:|---|
| Zm00001eb000010 | **429 Too Many Requests** | **`retry-after: 1`** |
| Zm00001eb100000 | 202 | — |
| Zm00001eb300000 | 202 | — |

429 body 仍为 `job_queue_full`（`queue_size=1, running=1, queued=1`）。原始：
[429-headers.txt](429-headers.txt)、[429-body.json](429-body.json)、[result.json](result.json)。

## 测试

`tests/test_job_executor_scheduler.py` 的队列满用例新增 `error.headers == {"Retry-After": "1"}` 断言（14 passed）。

## 限制

- 未测前端对 Retry-After 的消费（前端上传重试已有自己的退避；任务提交 UI 未改）。
- 未测其它错误类型是否应带 headers（当前只有队列满设置）。
