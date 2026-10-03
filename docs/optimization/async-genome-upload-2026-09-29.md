# 异步基因组 finalize 与目录作用域修复 — 2026-09-29

> 日期：2026-09-28 → 2026-09-29
> 状态：**已实施；最终全量测试与 live smoke 通过；服务在 `0.0.0.0:8000` 可用**；未提交
> 基线提交：`4d18630`（工作树非干净）
> 用户要求：修复 `get_genome_dir` 空目录副作用、把 `/uploads/{id}/complete` 改为异步，并重新运行服务

## 1. 修复内容

### A. `get_genome_dir` 读写语义分离（H2）

- 新增 `UploadStorage.genome_dir(id)` / `UploadRepository.genome_dir(id)`：只解析并返回路径，**不创建目录**，供读取路径使用。
- `get_genome_dir(id, create=True)` 保留写路径的旧默认；写路径创建行为不变。
- 审计 19 个调用点：11 处读取改用纯路径，7 处写入保留创建，1 处 repository 包装。`_load_partitioned_features` 另加目录不存在时在加锁前返回 `None` 的守卫，避免 annotation lock 自己又创建空目录。
- 回归测试：多个合法但不存在的 genome id 经 metadata/region/features 读取，返回既有错误/空页契约且 `uploads/` 目录集合不变；真实上传+索引、注释写入链路仍通过。

### B. `/uploads/{id}/complete` 改为 202 + 单个后台作业（H1）

- 同步请求仅做便宜前置检查（暂存目录、分片连续、声明字节下限），然后立即返回 `202 {job_id, upload_id, phase:"finalizing"}`。
- 一个 `genome_upload` 作业串行完成 finalize（拼装/解压/校验/哈希/落库）+ genome indexing，并返回 `{genome_id, upload, index, recovered}`；进度阶段 `finalizing → indexing`。
- 幂等：活动作业 `dedupe_key` 去重；已发布 manifest 可恢复；检查+提交由锁保护。
- Finalize 错误码前缀放入 `job.error`；失败时上传数据保留可重试；取消在 finalize 与索引间有 checkpoint。
- 前端 GenomeWorkspace 追踪 202 job 到终态，完成后从 `job.result.genome_id` 选中基因组；PrimerDesignPage 也补齐同一字段读取，避免大文件上传后参考基因组选择为空。
- 补正两个测试契约问题：取消排队作业保留已上传分片、可重试；cancel 测试使用 gated blocker 而非杀死 executor worker。单例 monkeypatch 改为类级，避免绑定方法残留。

## 2. 全量验证

| 门禁 | 结果 |
|---|---|
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed，exit 0 |
| `.venv/bin/python -m pytest tests/ -q` | **1225 passed, 1 skipped, 34 deselected**，exit 0 |
| `cd frontend && npm run lint` | exit 0 |
| 前端 vitest | **47 files / 347 tests passed**，exit 0 |
| `cd frontend && npm run build` | exit 0 |
| `node scripts/sync-web-assets.mjs` + `diff -rq frontend/dist primer3/web_assets` | **IDENTICAL** |

定向验证：H1 async finalize 14 passed；H2 singleton scope 1 passed；H1/H2/F6 集成定向 28 passed。

## 3. Live 服务验证与用户数据

- 服务端口：`0.0.0.0:8000`；`/api/v1/health` → `ok`，`/api/v1/ready` → 所有检查 true。
- 当前监听进程在本会话 PID namespace 外：本轮尝试启动受管实例时端口已占用（exit 3），**没有杀掉身份不明的监听进程**；对该 live listener 实测新异步契约与新 bundle 均生效。
- Live smoke（临时 175 B FASTA，经真实 chunk API）：`complete` → **202**；作业 `completed`；`GET /genomes/{id}` indexed true；region 读取 200；测试基因组随后通过 DELETE 清理。
- 用户原始烟草基因组 `Ntabacumvar_NtaSR1v1.0.fa` **已在库并索引**：4.09 GiB、4748 sequences、4.32 Gb；重启后 `Chr03:12345` region read 仍正常。
- 用户进行中的 `45b7a686` 暂存（71/305 chunks，约 285 MB）**未触碰**；由于基因组已在库，浏览器端可以取消该重复上传。

## 4. 故障诊断回顾

原失败体感由两种问题叠加：
1. `complete` 曾因逐字节 Python FASTA validator 达 440 s；该校验器现经 vectorized 改写由 9.9 MiB/s 提升至 538–589 MiB/s（真实 4.09 GiB 校验约 7.4–8.5 s）。差分测试对比旧实现 8 万例 0 分歧。
2. 分片 body 中断曾抛未捕获 `ClientDisconnect` → ASGI 500；现在清理当前 chunk 临时文件并返回 499，不记录为成功、分片可重发。
3. 前端旧逻辑把任何错误都当取消并 DELETE 整个上传；现在只有明确 AbortError 才 DELETE，短暂 network/5xx/429 进行有限重试。

## 5. 遗留风险

1. **`complete` 仍同步执行完整 finalize**：已从 440 s 降至秒级，但 4 GiB 的拼装/解压/校验/哈希仍可能占用数十秒。当前用户本次要求的异步化已实现；若实测仍需更低延迟，可后续把上传 body 预校验与索引进一步流水化。
2. **`UploadStorage.complete_upload` 内没有中断点**：取消落在其原子发布窗口时，可能留下已落 payload 但未索引的 manifest（job cancelled / result None）；清理/恢复策略可另行设计。
3. H2 保守保留 3 个写路径的目录创建；`POST /genomes/{unknown}/annotations` 仍可能创建空目录（写端点，未改语义）。读取路径不再制造空目录。
4. 服务当前 listener 超出本会话 PID namespace；本会话未停止或替换不明进程，只确认其正服务新代码。
5. 所有工作树改动仍未提交。

## 6. 主要证据索引

- `.ai-memory/20260926/fixes/H1-async-finalize.md`
- `.ai-memory/20260926/fixes/H2-genome-dir.md`
- `.ai-memory/20260926/fixes/G1-validator.md`
- `.ai-memory/20260926/fixes/G2-upload-retry.md`
- `.ai-memory/20260926/ablation/e2e_upload_proof.py`（真实 chunk upload / complete / index / region / cleanup）
- `tests/test_p1_upload_complete_async.py`
- `tests/test_p1_genome_dir_no_litter.py`
- `tests/test_data_dir_scoped_singletons.py`
- `tests/test_p1_fasta_validator_equivalence.py`
