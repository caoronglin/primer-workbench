# D509 v3.9.0 API / frontend boundary contract

- 日期：2026-10-09
- 状态：S0 排队契约已实施（单设计全基因组筛查需显式 `screen_specificity=true`）；UI/API 错配预算默认已对齐
- 核对提交：`main@d68bf24558dc74781a713f87217354d68ef6c331`
- 权威顺序：正在运行的 `/openapi.json`（若启用） → 当前源代码和 Pydantic schema → 本文 → 历史文档。
- 不新增一套接口描述语言或 API 代理；采用现有 FastAPI 自动 OpenAPI 与仓库中的 AST 参考。

## 1. 组件到 API

| UI/能力 | 请求（`/api/v1` 前缀） | 业务源与边界 |
|---|---|---|
| 单设计 | `POST /design` | `schemas/design.py:PrimerDesignRequest` → `api/v1/design.py` → `services/design_service.py`；同步 Primer3 结果，特异性为可选的后台任务 |
| 全基因组 BLAST | `GET /specificity/blast/status`、`POST /specificity/blast` | `api/v1/specificity.py` → `blast_service.py`；真实判定仅来自完整 BLAST 证据 |
| Bowtie 辅助 | `GET /specificity/bowtie/status`、`POST /specificity/bowtie` | 辅助报告不能给“全基因组通过”评分 |
| 模板内检查 | `POST /specificity/local` | 接受单引物/模板或引物对列表；不是全基因组结论 |
| 批量设计 | `POST /batch/design`，`GET /batch/{job_id}` | 接受文件 multipart，或 JSON 的 designs/text；返回任务 ID，需轮询/取最终结果 |
| 模板库 | `GET/POST /genomes`、`GET /genomes/{genome_id}`、`POST /uploads` 等 | 大 FASTA 走分片上传 + 索引；`genome_id` 是内容相关 ID，文件检查先于索引 |
| 任务历史 | `GET /jobs`、`GET /jobs/queue`、`GET /jobs/{job_id}`、`POST /jobs/{job_id}/cancel`、`GET /jobs/{job_id}/events` | 任务归属按本地浏览器 capability cookie 隔离；不把它当账号认证 |
| 状态与就绪 | `GET /health`、`GET /ready`、`GET /engine` | 分开检查存活、可用资源和 Primer3 引擎 |
| 导出 | `GET /exports/{job_id}` | 按任务数据导出；不要把无报告字段伪造为通过 |

详细 route 见 `primer3/web/api/v1/router.py` 及 `docs/api/backend-reference.md`（AST 生成，旧时间戳不是当前 CI 证据）。

## 2. 当前设计请求（真实字段及边界）

```json
{
  "sequence": "ATGCGTACGATCGATCGTAGCGTACGTAGCTAGCGATCGTAGCTAGC",
  "task_mode": "pick_pcr_primers",
  "primer_type": "pair",
  "num_return": 3,
  "screen_specificity": false,
  "specificity_max_mismatches": 2
}
```

- `sequence`：必须满足 Pydantic 的 10 bp 下限及统一的最大长度。`num_return`：1–100。
- `screen_specificity` 模型默认 `false`，且是单设计全基因组筛查的**唯一开关**：`api/v1/design.py` 仅在该字段为 `true` 时才排队 BLAST（`bowtie_enabled=true` 时为 BLAST+Bowtie）。默认 `false` 时不排队任何全基因组任务，响应为 `specificity_status="not_requested"`、`blast_status="not_requested"`、`bowtie_status="not_requested"`；`bowtie_enabled` 只能为已请求的筛查补充 Bowtie 证据，不能自行启动筛查。显式的旧 10 KB 同步窗口模式（`bowtie_window_scoring=true`）不受影响。
- `specificity_max_mismatches`：API 与单设计前端默认均为 `2`（0–5）。此前前端初始 `0` 会退化为精确 k-mer 搜索，使 1–2 错配的真实脱靶零召回；按 [精度计划](optimization/full-stack-accuracy-plan.md) 的既定结论对齐为 `2`。影响与代价：允许更多错配会报告更多潜在脱靶（召回更高、误判“唯一”更少），同时 BLAST 命中与计算量上升；不改 Primer3 打分、Tm 或 3′ 规则。批量页仍沿用其自身 `0` 默认，属独立待决项。
- `bowtie_enabled`：API 默认 `false`；Bowtie 是独立辅助，不得决定权威评分。`bowtie_window_scoring` 为明确的旧 10 KB 模式，与全基因组范围不可混称。
- `included_regions` / `target_regions` / `excluded_regions` 是 `[{start,length}]`，模板内 **0-based，半开**；参考文件 GFF3/GTF 为 1-based 闭区间，BED 为 0-based 半开；`coordinate_position` / `coordinate_start` / `coordinate_end` 是 1-based 基因组坐标，`coordinate_offset` 为 0-based。
- 结构化设计不允许通过 `global_args.PRIMER_FIRST_BASE_INDEX` 改成非零；Primer3 手册的底层参数不等同于 D509 结构化 API 的放行范围。
- 设计响应包含 `pairs`、`pair_count`、`job_id`、`specificity_status`（可能包含 `specificity_job_id`）、`genome_id` 等。未请求筛查时 `specificity_status="not_requested"`。不要根据缺失的 `specificity_job_id` 猜测“筛查已通过”。

## 3. 批量、上传、SSE 的最低契约

```json
{
  "designs": [
    {"name": "test-1", "sequence": "ATGCGTACGATCGATCGTAGCGTACGTAGCTAGCGATCGTAGCTAGC"}
  ],
  "preset_id": "qpcr",
  "params": {}
}
```

- `POST /batch/design`：`application/json` 的 `designs` 或 `text`，或 `multipart/form-data` 的 `file`，不支持随意拼接 Query 参数替代。
- `POST /uploads`：单文件直传或 `filename`、`file_size` 初始化分片。`POST /uploads/{upload_id}/chunks?chunk_index=N` 接受原始分片；可用 `X-Chunk-SHA256`；`POST /uploads/{upload_id}/complete` 完成后索引。
- `GET /jobs` 只返回紧凑摘要；详细结果需要 `GET /jobs/{job_id}`。异步请求返回任务 ID，**不等于完成**。
- `GET /jobs/{job_id}/events` 是 `text/event-stream`，包括 `status` / `progress` / `completed` / `failed` / `cancelled` / `interrupted` 与 keepalive；无 event-ID replay 契约，断线后用状态查询恢复，而非假定所有进度都会重放。
- API 参数/返回值如变更，必须同步相关 Pydantic schema、前端 `shared/api/client.js` / `hooks.js`、测试与示例；新增字段需审查向后兼容。

## 4. 错误/权限/科学含义

- 前端 `shared/api/client.js` 优先读取运行期 `window.__PRIMER_API_BASE__`，其次 `VITE_API_URL`，默认同源；带浏览器 credentials，`X-Request-ID` 辅助追踪。不要硬编码端口/IP。
- 参数错误返回 4xx；队列超量返回 429；超出解析/上传大小可能返回 413。处理不同错误码，不要一律显示“网络故障”。
- `not_screened`、`failed`、`unavailable`、`truncated`、Bowtie-only、template-only ≠ 完整 BLAST 成功；缺少位点 ≠ 真实实验无脱靶。
- 本项目默认 localhost 单用户，无公共互联网多租户授权模型。不能因存在 owner cookie 就启用公网监听。
- 不通过浏览器日志或导出泄露本地绝对路径、令牌、完整敏感参考序列。

## 5. API 变更门禁

1. 先读 route/schema/service，列出具体请求、响应、状态机/错误码。
2. API 行为变更先写失败的请求级测试；向后兼容破坏需写迁移方案。
3. 执行 `tests/test_api_contract_docs.py`、`tests/test_ci_gates.py`、相关端点的回归、全量 pytest 和真实 BLAST/Bowtie（科学字段改动时）。
4. 更新 `docs/api/openapi.md` 及本页；如修改 AST 可读接口，运行 `scripts/docgen_backend_reference.py` 并检查源码行号是否对应。
5. 真正对外行为以本次最新 HEAD CI 和实际 OpenAPI 输出为准，未执行不能标“已验收”。

## 6. 官方依据

- [FastAPI router / OpenAPI](https://fastapi.tiangolo.com/tutorial/bigger-applications/)
- [FastAPI async tests](https://fastapi.tiangolo.com/advanced/async-tests/)
- [Primer3 manual](https://primer3.org/manual.html)
- [GitHub Actions secure use](https://docs.github.com/en/actions/reference/security/secure-use)
