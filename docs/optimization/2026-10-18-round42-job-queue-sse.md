# 2026-10-18（第 42 轮）任务队列饱和（429）与 SSE 断线重连验证（真实 B73）

> 日期：2026-10-18（第 42 轮，验证）
> 状态：**验证完成，无产品代码变更**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线

## 1. 验证内容

真实 B73 + 独立 uvicorn，容量刻意限制为 `max_workers=1 / queue=1 / io=1`：

1. 三个 gene CDS 任务同时提交 → 1 个 **429 `job_queue_full`**，2 个 202 queued；
2. 队列遥测：capacity 2、running 1、queued 1、io limit 1；
3. 取消两个已接受任务 → `cancelled:true`，队列恢复空闲；
4. SSE 断线重连：连接 2 s 后断开（收到 running 5% 快照），任务完成后重连，收到
   `status completed` 快照 + 终态 `completed` 事件。

## 2. 结果

| 项 | 值 |
|---|---|
| 429 响应 | `job_queue_full`，details `queue_size=1, running=1, queued=1` |
| 202 | 2 个 queued |
| 取消 | 2 个均 `cancelled:true`，队列 queued/running/in_flight 0 |
| SSE 重连 | completed 快照 + completed 事件（不再重复中间 progress） |

证据：[队列/SSE](evidence/2026-10-18-job-queue-sse/README.md)。

## 3. 门禁

本轮无产品/测试代码变更；门禁沿用第 39 轮 **1925 passed / 1 skipped / 34 deselected, exit 0**。
Ruff/版本同步/资源对账/文档链接检查通过。

## 4. 回滚单元

- 无代码变更；回滚 = 删除本文件与队列/SSE 证据。

## 5. 未验证 / 仍开放

- 浏览器任务面板 UI/EventSource 重连渲染未测；未测 429 Retry-After/退避、优先级老化、去重与取消组合。
- 浏览器类型筛选交互复测仍受宿主线程耗尽阻塞（非产品回归）。
- 峰值 RSS 仍随 CDS 行数增长（硬内存预算/流式分段未做）。
- 正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §64；新证据目录 `2026-10-18-job-queue-sse/`。
