# 2026-10-18（第 40 轮）gene CDS 提取 HTTP/任务流水线端到端验证（真实 B73）

> 日期：2026-10-18（第 40 轮，验证）
> 状态：**验证完成，无产品代码变更**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线

## 1. 验证内容

真实 `primer-data` B73，经 FastAPI TestClient（进程内 HTTP）走完整任务流水线：

1. `POST /genomes/{B73}/cds/extract` → 202 queued；
2. 轮询 `GET /jobs/{id}` 至终态；
3. 校验结果 FASTA/序列/选择字段；
4. 负路径（不存在的 gene id）→ failed + 明确错误；
5. 取消路径 → `cancelled:true`，终态 cancelled。

## 2. 结果

| 项 | 值 |
|---|---|
| 提交 | 202 queued |
| 有效基因完成总耗时（含排队/轮询） | **5.52 s** |
| 序列 | 1,842 bp / 26 行 FASTA |
| header | `>Zm00001eb000010_T001 … genome_id=… annotation_revision=legacy:178…` |
| 结果字段 | fasta/sequence/segments/selection/strand/seqid/interval_semantics/phase_policy/coordinate_system/annotation_revision |
| 负路径 | failed（5.3 s），错误信息明确 |
| 取消 | 200 `cancelled:true`，终态 cancelled |

证据：[HTTP/任务 E2E](evidence/2026-10-18-gene-cds-http-e2e/README.md)。

## 3. 门禁

本轮无产品/测试代码变更；门禁沿用第 39 轮 **1925 passed / 1 skipped / 34 deselected, exit 0**。
Ruff/版本同步/资源对账与文档链接检查通过。

## 4. 回滚单元

- 无代码变更；回滚 = 删除本文件与 E2E 证据。

## 5. 未验证 / 仍开放

- 进程内 TestClient HTTP，不是独立 uvicorn 网络套接字/浏览器任务面板 UI；未测 SSE 任务事件、前端轮询 UI、并发提交。
- 浏览器类型筛选交互复测仍受宿主线程耗尽阻塞（非产品回归）。
- 正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §62；新证据目录 `2026-10-18-gene-cds-http-e2e/`。
