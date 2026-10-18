# 2026-10-18 任务队列饱和（429）与 SSE 断线重连验证（真实 B73）

> 状态：验证证据；真实 `primer-data` B73 + 独立 uvicorn，服务器刻意限制容量。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8；
> `PRIMER_MAX_WORKERS=1 PRIMER_JOB_QUEUE_SIZE=1 PRIMER_JOB_IO_WORKERS=1`。

## 1. 队列饱和 / 429

三个 gene CDS 任务同时提交，返回：

| 提交 | HTTP | 内容 |
|---|---:|---|
| 1 | **429** | `job_queue_full`，details `queue_size=1, running=1, queued=1` |
| 2 | 202 | queued |
| 3 | 202 | queued |

随后队列遥测：`max_workers=1, queue_size=1, capacity=2, queued=1, running=1, in_flight=2,
accepting=true, io.limit=1`。取消两个已接受的 job 均返回 `cancelled:true`，队列回到
`queued=0 running=0 in_flight=0`。

## 2. SSE 断线重连

1. 提交任务后连接 SSE，2 s 后主动断开；断开前收到 `status running`（5%）快照；
2. 任务完成（completed）后重新连接同一 `/jobs/{id}/events`；
3. 重连收到 `status completed` 快照 + 终态 `completed` 事件（见 [sse-reconnect.log](sse-reconnect.log)）。

原始：首次连接 [sse-first.log](sse-first.log)；结构化 [result.json](result.json)。

## 说明与限制

- 独立 uvicorn + curl，非浏览器任务面板 UI；未测前端 EventSource 重连策略/渲染。
- 未测 429 Retry-After/退避、队列优先级老化、队列满时的取消/去重组合；未做高并发压测。
