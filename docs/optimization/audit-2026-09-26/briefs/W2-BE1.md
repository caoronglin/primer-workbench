# Brief W2-BE1 — 粘贴序列 → 模板（新增端点）

## Context
Repo `/mnt/data02/T25ronglin/code/primer`. Read `AGENTS.md` first. 不得改科学判据（Tm 模型/3′ 规则/打分常量）。
实现依据：`docs/optimization/audit-2026-09-26/reports/A3-specificity.md`（已给出文件级方案，按它执行）。

## 目标（实现 + 测试）
新增能力：把一段**粘贴的模板序列**保存为可复用模板（进入模板库/基因组库），使其可被 BLAST/Bowtie 复用。质粒=单 contig FASTA。

## 冻结契约（必须精确匹配，前端 W2-FE1 依赖）
- 端点：`POST /api/v1/genomes/from-sequence`
- 请求体 JSON：`{"name": string, "sequence": string}`（`name` 非空；`sequence` 允许 ACGTN/IUPAC，先清洗）
- 成功响应（200）：`{"genome_id": string, "index_job": {"job_id": string, "status": string}}`
- 校验失败 → 现有 `ValidationError`（problem+json 错误格式），不得 500
- 长度上限：复用 `MAX_REQUEST_SEQUENCE_LENGTH`（`primer3/web/schemas/common.py`）
- 去重：内容哈希 `file_hash` 作为 `genome_id`；索引任务 `dedupe_key = f"genome-index:{file_hash}"`
- `name` 必须正确落盘为展示名（参考 A3 §3.1：`index_genome` 默认取文件名，需处理）

## 允许修改的文件（仅这些）
- `primer3/web/schemas/genome.py`（新增 `SequenceTemplateCreateRequest`）
- `primer3/web/api/v1/genome.py`（新增路由，镜像 `upload_genome` 的 save_file+submit）
- `primer3/web/services/genome_service.py`（如需 name 传递/薄封装）
- 新测试：`tests/test_genome_from_sequence.py`

## 实现要点（参考 A3 §3.1，勿偏离）
1. 清洗序列（复用 `sequence_service.clean_sequence` 或现有清洗工具；空/清洗后为空 → ValidationError）。
2. 包装单 contig FASTA 字节：`>{name}\n{sequence}\n`。
3. `UploadRepository.save_file(...)` 得 `file_hash`。
4. 提交 `index_genome` 任务（镜像 `api/v1/genome.py:58-67` 的 executor.submit 与 dedupe_key），返回上述契约。
5. 不改坐标口径；不新增索引类型。

## 测试（必须）
- 正常序列 → 200 且返回 `genome_id`+`index_job.job_id`；`list_genomes` 可见且 `name` 正确。
- 空序列 / 清洗后为空 / 超长(>1M) 被拒绝。
- 同序列重复保存去重（`file_hash` 一致）。
运行：`PRIMER_DATA_DIR=$(mktemp -d) OPENBLAS_NUM_THREADS=1 .venv/bin/python -m pytest tests/test_genome_from_sequence.py -q`
再跑相邻回归：`... tests/test_genome_api.py tests/test_fasta_indexer.py -q`（文件名以实际为准，ls tests 选择）。

## 交付物
- 代码改动 + 测试。
- 报告 `docs/optimization/audit-2026-09-26/reports/W2-BE1.md`（中文）：改动文件/符号、命令+退出码+结果、已知限制。
- 不改其他文件。

## stdout（≤8 行）
改动文件、测试命令与结果、契约是否逐字满足。
