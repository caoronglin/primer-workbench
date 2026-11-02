# 2026-10-18（第 14 轮）分块 finalize / 内置资源安装任务的删除互斥修复

> 日期：2026-10-18（第 14 轮，承接审计残留项与稳定性加固）
> 状态：**已修复并通过定向测试；全量门禁结果见 §4**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改变上传/删除/安装语义，仅补齐既有的 reader-reference 删除互斥契约

## 1. 缺陷（审计残留项）

`JobExecutor` 会在任务开始时按 `job.metadata` 的 genome 键自动注册 reader reference，从而拒绝并发 `DELETE`。
但两个任务在提交时**不可能**带 genome id：

- 分块上传 finalize 任务：content hash 只有 finalize 完成才知道；
- 内置资源安装任务：metadata 只有 `resource_id`，genome id 是安装过程中算出来的。

因此这两个任务在「发布/索引窗口」内没有 reader reference：并发的 `DELETE /api/v1/genomes/{id}` 不会被 409 拒绝，
可能删掉正在写入的 genome 目录/元数据，留下半删除状态。此前审计已记录该残留项。

## 2. 修复

- `_complete_upload_job`（`primer3/web/api/v1/genome.py`）：finalize 得到 `file_hash` 后，用
  `get_genome_reference_registry().reference(file_hash, "genome_upload", job_id=...)` 包住索引阶段；
- `GenomeService.install_builtin_resource`（`primer3/web/services/genome_service.py`）：拿到 `upload["file_hash"]` 后，
  用 `reference(file_hash, "genome_resource_install", job_id=...)` 包住「索引 + 元数据发布 + 注释挂载 + 重读详情」整个发布窗口；
- 引用在成功/失败路径都由 context manager 释放（复用第 3 轮已加入的 `gene_cds` 模式）。

## 3. 测试

新增 `tests/test_genome_job_reference_registration.py`（2 项）：

- finalize 任务在索引阶段确实持有 reference：索引 spy 内 `readers()` 非空、`begin_delete` 被拒（`delete_blocked=True`），任务结束后引用释放；
- 安装任务在发布窗口持有 reference（同上），且 `resource_id` 正确写入元数据、结束后引用释放。

另新增并发上传压力测试（`test_upload_storage_batch_persistence.py`）：8 个分块 gzip 上传并发完成，hash/存储路径互不串扰、
暂存目录清零。定向回归（引用注册 + 删除并发 + 异步完成 + 分块 API + 批量持久化）：**70 passed**。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1894 passed, 1 skipped, 34 deselected, 1 warning, 358.62 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用 84 files / 609 tests、lint/build/预算通过 | 0 |

## 5. 回滚单元

- 代码：`primer3/web/api/v1/genome.py` finalize 的 `reference(...)` 包裹、`genome_service.py` install 的 `reference(...)` 包裹，
  + `tests/test_genome_job_reference_registration.py` 与并发上传测试一起回滚；回滚后恢复审计残留项（删除可与发布竞争）。
- 文档：本文件、`plan.md` §36、`docs/README.md`、`docs/operations/development.md` 的线程耗尽小节可独立回滚。

## 6. 未验证 / 仍开放

- **真实浏览器功能复核再次未完成**：本轮先复现宿主线程耗尽（Chrome `pthread_create EAGAIN`、TestClient `can't start new thread`）；
  清理残留后台 job 后 TestClient 恢复，但浏览器打开设计页后会话再次变为空白页（CDP/浏览器不稳定），
  未能复验「选中模板→染色体下拉」。API 层已用真实库 curl 验证 summary `seqids` 长度 20/4,748/685；浏览器功能复核仍为未验证项。
- 任务被强杀（进程崩溃/重启）时 reference 随进程消失，属设计内（per-process、不持久化）。
- 安装/finalize 与其他删除路径（例如外部直接删目录）不在互斥范围内。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §36；`docs/operations/development.md` 新增「后台服务/浏览器任务残留导致的线程耗尽」排查小节。
