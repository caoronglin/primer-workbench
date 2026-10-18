# 2026-10-18 批量引物设计跳过重复默认约束校验

> 状态：已实施并通过门禁；批量输出与变更前逐键完全一致（SHA-256 前缀 `0ce4a73a9b9853a1`）。

## 诊断

`BatchService.process_batch` 每行：`_primer_results_to_pairs`（内部 `_apply_pair_score` 跑一次默认约束校验）→
`_apply_pair_score`（再跑一次默认约束校验）→ `_rank_pairs(constraints=row_global_args)`（第三次，带真实约束）。
前两次结果随后被第三次整体覆盖——与第 19 轮设计管线相同的重复模式。

## 变更

- `_primer_results_to_pairs(runner, result, validate=False)` 建池；
- 行内 `_apply_pair_score(pair, safe_seq, validate=False)` 只附加 mismatch/quality 字段；
- `_rank_pairs(constraints=row_global_args)` 做唯一一次约束感知校验并写入最终 validation 字段；
- 其它调用方（methylation/promoter 等）保持默认 eager 行为不变。

## 结果（8 行 × 2,000 bp 合成模板，默认 preset，n=3）

| 指标 | 变更前 | 变更后 |
|---|---:|---:|
| 批量总耗时 P50 | **2,173.2 ms** | **2,024.9–2,050.3 ms（约 −6%）** |
| 每行 pairs | 3 | 3（不变） |
| 输出 JSON SHA-256 前缀 | `0ce4a73a9b9853a1` | `0ce4a73a9b9853a1`（完全一致） |
| 输出字节 | 3,834,708 | 3,834,708（不变） |

## 正确性

- 批量输出逐键一致（hash/字节数均相同）；
- `test_batch_region_contract / test_p1_batch_validation / test_design_optimization / test_design_p0_validation /
  test_services` → **170 passed**；全量门禁见验证记录。

## 复现

```bash
.venv/bin/python docs/optimization/evidence/2026-10-18-batch-validation-pass-opt/bench.py
```

## 限制

- 单机/warm cache/合成模板；未做真实批量表与更多行数的统计分布。
- 仅在 rank 前不读取 validation 字段的调用方适用；若未来新增消费者需重新评估。
