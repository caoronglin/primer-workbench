# 2026-10-18（第 18 轮）注释/FAI 写入的删除互斥修复（审计残留项）

> 日期：2026-10-18（第 18 轮，BUG 处理）
> 状态：**已修复并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改变注释/FAI 校验、存储布局或发布语义，只补 reader-reference 删除互斥

## 1. 缺陷（审计残留项：annotation/delete 非原子窗口）

`DELETE /api/v1/genomes/{id}` 通过 `get_genome_reference_registry().begin_delete()` 拒绝正在读取的 job；
但**请求线程内**的注释写入（`POST supporting-files` → `add_annotation_stream`）与 FAI 写入（`add_fai_stream`）
既不经过 JobExecutor 的自动 reference 注册，也没有显式注册——删除与写入可并发，可能删掉正在写入的 genome 目录/元数据。

## 2. 修复

- `GenomeService.add_annotation_stream`：以 `get_genome_reference_registry().reference(canonical_id, "annotation_write")`
  包住「存在性检查 + 进程内/跨进程锁 + 流式写入 + 特征分区构建 + 元数据发布」整个窗口；
- `GenomeService.add_fai_stream`：以 `reference(genome_id, "fai_write")` 包住「详情读取 + FAI 暂存替换 + 元数据发布」窗口；
- 引用在成功/失败路径自动释放；由 job 调用时与执行器已持有的 reference 嵌套，不冲突。

## 3. 测试

`tests/test_genome_job_reference_registration.py` 新增 2 项（共 4 项）：

- 注释写入期间对同一 genome 执行 `begin_delete` 会抛 `ResourceBusyError`（写入被保护），写入成功后 readers 清空；
- FAI 写入期间同样被保护、结果 records=1、结束后 readers 清空。

定向回归（引用注册 + 删除并发 + feature store + 注释前置 + design 优化/校验）：**102 passed**。

## 4. 一个被撤回的优化尝试（诚实记录）

同时尝试给 `clean_sequence()` 加 `@lru_cache`（设计服务每次约 3,900 次调用）：输出逐键完全一致，但服务层 P50
**381.75 → 381.85 ms**（无收益，噪声内），已撤回，不保留无收益的全局缓存。
证据：[clean_sequence 缓存尝试](evidence/2026-10-18-design-clean-cache-attempt/README.md)。
另尝试用 Event Timing 做正式 INP，浏览器 CLI 会话在 `find/click` 后变为 `about:blank`，**正式 INP 仍未完成**。

## 5. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1901 passed, 1 skipped, 34 deselected, 1 warning, 264.75 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用 85 files / 610 tests、lint 通过 | 0 |

## 6. 回滚单元

- 代码：`primer3/web/services/genome_service.py` 的 annotation/FAI `reference(...)` 包裹 +
  `tests/test_genome_job_reference_registration.py` 新增 2 项一起回滚；回滚后恢复审计残留项。
- 文档：本文件、clean-cache 尝试证据、`plan.md` §40、`docs/README.md` 可独立回滚。

## 7. 未验证 / 仍开放

- 注释/FAI 与**外部直接删目录**、跨进程删除不在互斥范围（registry 是进程内设计）。
- 正式 INP/真实输入 Event Timing 仍未完成；浏览器 CLI 会话在 `find/click` 后变空白，需更稳定宿主/工具。
- 慢盘/冷盘、远程 gzip 墙钟、真实 10k 行库统计、design 包装层重复校验（约 2%）仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 8. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §40；新证据目录 `2026-10-18-design-clean-cache-attempt/`；
  第 17 轮 INP 证据 README 增加第 18 轮正式 INP 尝试未完成说明。
