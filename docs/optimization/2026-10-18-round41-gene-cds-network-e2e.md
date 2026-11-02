# 2026-10-18（第 41 轮）gene CDS 独立 HTTP/SSE/并发验证（真实 B73）

> 日期：2026-10-18（第 41 轮，验证）
> 状态：**验证完成，无产品代码变更**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线

## 1. 验证内容

真实 B73 + 独立 uvicorn 进程（127.0.0.1:8818）：

1. 提交 gene CDS 任务（202 queued）；
2. 订阅 SSE `GET /jobs/{id}/events`：running(5%) → progress(100%) → completed，含 keepalive；
3. 并发提交两个不同基因任务，验证都能完成；
4. 查看队列遥测（limits/容量/空闲状态）。

## 2. 结果

| 项 | 值 |
|---|---|
| 顺序 job | completed，1,842 bp / 26 行 FASTA |
| SSE 事件 | status running(5%)、progress 100%（两次）、completed；4 条 keepalive |
| 并发 job | 2 个同时提交，均 completed（1,842 / 471 bp） |
| 并发墙钟 | **10.56 s**（单 job ~5.5 s） |
| 队列 | max_workers 4，io limit 2，external limit 2；结束后 queued/running/in_flight 0、accepting true |

并发墙钟约 2× 单 job，符合注释 JSON 解析 CPU 密集、受 GIL 影响；未观察错误/拒绝。
证据：[网络 E2E/SSE/并发](evidence/2026-10-18-gene-cds-network-e2e/README.md)。

## 3. 门禁

本轮无产品/测试代码变更；门禁沿用第 39 轮 **1925 passed / 1 skipped / 34 deselected, exit 0**。
Ruff/版本同步/资源对账/文档链接检查通过。

## 4. 回滚单元

- 无代码变更；回滚 = 删除本文件与网络 E2E 证据。

## 5. 未验证 / 仍开放

- 不是浏览器任务面板 UI；未测前端轮询/渲染、SSE 断线重连、高并发/队列饱和/429。
- 浏览器类型筛选交互复测仍受宿主线程耗尽阻塞（非产品回归）。
- 正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §63；新证据目录 `2026-10-18-gene-cds-network-e2e/`。
