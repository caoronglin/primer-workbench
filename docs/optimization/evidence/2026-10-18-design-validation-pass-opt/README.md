# 2026-10-18 primer design 跳过默认约束校验pass（重复校验消除）

> 状态：已实施并通过门禁；设计结果逐键与变更前完全一致（SHA-256 前缀 `d6fb2feeeede0395`）。

## 诊断

单次设计调用中 `_multi_factor_validation` 被调用 **900 次**（300 个候选 pair × 3）：每 pair 有
2 次相同的「无约束（constraints=None）」校验 + 1 次带真实 `global_args` 约束的校验。第一次来自
`_apply_pair_score`（建 pair 时用默认约束），第二次/第三次来自 `_rank_pairs`；默认约束的结果随后被
约束感知的结果整体覆盖，属重复工作。

## 变更

- `_apply_pair_score(..., validate=True)`：新增关键字，`validate=False` 时只附加 mismatch/quality 字段，不跑多因子校验；
- `_primer_results_to_pairs(..., validate=True)`：把 flag 传给两处 `_apply_pair_score`；
- 设计管线（`_design_with_optimization`）以 `validate=False` 构建候选池，随后 `_rank_pairs(constraints=global_args)`
  对全池做一次约束感知校验；`batch_service` / `methylation_service` / `genome_service` 等其它调用方保持默认 eager 行为不变。

## 结果（`t6_design_run.py`，2,000 bp 合成模板，默认 preset，n=25）

| 指标 | 变更前 | 变更后 |
|---|---:|---:|
| 服务层 P50 | 381.75 ms | **370.76 ms（−11.0 ms，−2.9%）** |
| 服务层 P95 | 397.82 ms | **386.03 ms** |
| 引擎时间 P50 | 220.47 ms | 220.41 ms（不变） |
| wrapper 占比 | 42.4% | **40.5%** |
| 每设计 `_multi_factor_validation` 调用 | 900 | **300（−67%）** |
| 设计结果 JSON | — | **逐键完全一致**（`d6fb2feeeede0395`） |

## 正确性

- 完整设计结果与变更前快照逐键比较一致（[design-result-after.json](design-result-after.json) 对应
  `2026-10-18-design-clean-cache-attempt/design-result-before.json`）；
- design 相关测试：`test_design_optimization / test_design_p0_validation / test_design_thermo /
  test_design_api_specificity / test_design_specificity_workflow / test_services / test_primerdesign`
  → **112 passed**；全量门禁见验证记录。

## 复现

```bash
.venv/bin/python docs/optimization/evidence/2026-10-18-perf-profile/t6_design_run.py
.venv/bin/python -m pytest tests/test_design_optimization.py tests/test_design_p0_validation.py -q -o addopts=''
```

## 限制

- 仅覆盖设计管线；batch/methylation/promoter 等其它调用方仍按原 eager 路径（未改变行为）。
- 若未来加入新的候选池消费者在 rank 之前读取校验字段，需要重新评估该 flag。
- 单机、warm cache、单模板合成数据；未做多模板/真实引物设计统计分布。
