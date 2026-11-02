# 2026-10-18 gene CDS 提取的 HTTP/任务流水线端到端验证（真实 B73）

> 状态：验证证据；真实 `primer-data` B73 + FastAPI TestClient（进程内 HTTP，非浏览器 UI）。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8。

## 流程

1. `POST /api/v1/genomes/{B73}/cds/extract` `{"gene_id":"Zm00001eb000010"}` → **202**，返回 `job_id/status=queued`；
2. 轮询 `GET /api/v1/jobs/{job_id}` 至终态；
3. 校验 job `result` 的 FASTA/序列/选择字段；
4. 负路径：不存在的 gene id → job 终态 `failed` 且带明确校验信息；
5. 取消路径：提交后立即 `POST /jobs/{job_id}/cancel` → **200 `cancelled:true`**，终态 `cancelled`。

## 结果

| 项 | 值 |
|---|---|
| 提交 | 202 queued |
| 有效基因完成总耗时（含排队/轮询） | **5.52 s** |
| job 状态 | completed |
| 结果字段 | `fasta/sequence/segments/selection/strand/seqid/interval_semantics/phase_policy/coordinate_system/annotation_revision` 等 |
| FASTA header | `>Zm00001eb000010_T001 gene=Zm00001eb000010 length=1842 strand=+ seqid=chr1 genome_id=… annotation_revision=legacy:178…` |
| 序列长度 | 1,842 bp；26 行 FASTA |
| 负路径 | job `failed`（5.3 s），错误信息为“未找到该 Gene ID 的 CDS…” |
| 取消路径 | 200 `cancelled:true`，终态 `cancelled` |

原始：完整日志 [full-run.log](full-run.log)、取消日志 [cancel-run.log](cancel-run.log)、结构化 [result.json](result.json)。

## 说明与限制

- 这是**进程内 HTTP**（TestClient）验证，不是独立 uvicorn 网络套接字，也不是浏览器任务面板 UI。
- 注解类型目录/窗口索引等派生边车此前已在真实 store 生成；本验证使用其只读数据。
- 未测任务事件 SSE、前端轮询 UI、并发提交；宿主线程限制下未起独立浏览器。
