# 2026-10-18 gene CDS 提取的独立 HTTP/SSE/并发验证（真实 B73）

> 状态：验证证据；真实 `primer-data` B73 + 独立 uvicorn 进程（127.0.0.1:8818，非浏览器 UI）。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8。

## 顺序流程 + SSE

| 步骤 | 观察 |
|---|---|
| `POST /genomes/{B73}/cds/extract` | **202**，job queued |
| `GET /jobs/{id}/events`（SSE） | `status running`（progress 5%）→ 2 条 `progress`（100%，CDS 提取完成/Completed）→ `completed`；4 条 keepalive |
| 终态 job | **completed**，1,842 bp / 26 行 FASTA |

原始 SSE：[sse.log](sse.log)。

## 并发提交（两个不同基因，同时发起）

| 项 | 值 |
|---|---|
| 提交 | 2 个 job 同时 202 queued |
| 终态 | 两个都 **completed** |
| 序列长度 | 1,842 / 471 |
| 并发墙钟 | **10.56 s**（单 job 约 5.5 s） |
| 队列遥测 | max_workers 4、io limit 2、external limit 2；结束后 queued/running/in_flight 0、accepting true |

并发墙钟约为单 job 的 2 倍，符合「注释 JSON 解析是 CPU 密集、受 GIL 影响」的解释；I/O lane 上限为 2，
未观察到拒绝/错误。两个 job 的 capability cookie 独立，避免并发写同一 cookie jar。

## 说明与限制

- 独立 uvicorn 进程 + curl，**不是浏览器任务面板 UI**；未测前端轮询/渲染。
- 并发仅 2 个 job，未做高并发/队列饱和/429 压测；未测 SSE 断线重连。
- 宿主线程资源紧张，本轮浏览器不可用；此网络验证不依赖浏览器。
