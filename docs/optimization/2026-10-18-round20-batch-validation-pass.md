# 2026-10-18（第 20 轮）批量设计跳过重复默认约束校验

> 日期：2026-10-18（第 20 轮，性能优化）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：**批量输出逐键完全一致**；不改任何科学参数/评分/排序语义

## 1. 诊断与变更

`BatchService.process_batch` 每行对同一候选池做 3 次多因子校验（builder 默认约束、行内 `_apply_pair_score` 默认约束、
`_rank_pairs` 真实约束），前两次结果随后被覆盖——与第 19 轮设计管线相同模式。

变更：builder 与行内 apply 使用 `validate=False` 只附加 mismatch/quality 字段，最终由
`_rank_pairs(constraints=row_global_args)` 做唯一一次约束感知校验；methylation/promoter 等其它调用方保持 eager。

## 2. 结果（8 行 × 2,000 bp 合成模板，默认 preset，n=3）

| 指标 | 变更前 | 变更后 |
|---|---:|---:|
| 批量总耗时 P50 | 2,173.2 ms | **2,024.9–2,050.3 ms（约 −6%）** |
| 输出 JSON SHA-256 前缀 | `0ce4a73a9b9853a1` | `0ce4a73a9b9853a1`（完全一致） |
| 输出字节 | 3,834,708 | 3,834,708（不变） |

证据：[批量 validation pass 优化](evidence/2026-10-18-batch-validation-pass-opt/README.md)。

## 3. 测试

批量相关 + design 定向：`test_batch_region_contract / test_p1_batch_validation / test_design_optimization /
test_design_p0_validation / test_services` → **170 passed**；全量门禁见 §4。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1901 passed, 1 skipped, 34 deselected, 1 warning, 477.06 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用 85 files / 610 tests、lint 通过 | 0 |

## 4b. 门禁过程中的一个测试适配

首次全量门禁 1 项失败：`test_batch_result_and_export_survive_executor_restart` 用
`lambda runner, result: [pair.copy()]` 替换 `_primer_results_to_pairs`，不接受新增的 `validate` 关键字。
该 stub 改为 `lambda runner, result, **kwargs: ...`（**仅测试适配**，不改变产品行为），复跑全量绿。

## 5. 回滚单元

- 代码：`batch_service.process_batch` 的两处 `validate=False`，与 evidence 快照一起回滚；回滚后恢复 3 次校验（结果不变，只是更慢）。
- 文档：本文件、批量 validation pass 证据、`plan.md` §42、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- 单机/warm cache/合成模板；未做真实批量表、更多行数与并发批量的统计分布。
- methylation/promoter 仍 eager（未改变行为/性能）；若其管线也在 rank 前不读 validation 字段，可评估同款优化。
- 剩余 wrapper 时间仍以 thermo/评分主导；正式 INP、慢盘/冷盘、远程 gzip 墙钟、真实 10k 行库统计仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §42；新证据目录 `2026-10-18-batch-validation-pass-opt/`。
