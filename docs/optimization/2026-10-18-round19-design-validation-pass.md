# 2026-10-18（第 19 轮）引物设计跳过重复默认约束校验

> 日期：2026-10-18（第 19 轮，性能优化）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：**设计结果逐键完全一致**（SHA-256 前缀 `d6fb2feeeede0395`）；不改任何科学参数/评分/排序语义

## 1. 诊断

单次设计调用中 `_multi_factor_validation` 被调用 **900 次**（300 候选 pair × 3）：每 pair 两次相同的
「无约束」校验 + 一次带真实 `global_args` 约束的校验。第一次来自 `_apply_pair_score`（建 pair 时用默认约束），
随后被 `_rank_pairs` 的约束感知结果整体覆盖——纯重复工作（第 18 轮 `clean_sequence` 尝试的后续项）。

## 2. 变更

- `_apply_pair_score(..., validate=True)`：`validate=False` 时只附加 mismatch/quality 字段，不跑多因子校验；
- `_primer_results_to_pairs(..., validate=True)`：把 flag 传到两处 `_apply_pair_score` 调用；
- 设计管线 `_design_with_optimization` 以 `validate=False` 构建候选池，随后 `_rank_pairs(constraints=global_args)`
  对全池做一次约束感知校验；batch/methylation/promoter 等其它调用方保持默认 eager 行为不变。

## 3. 结果（2,000 bp 合成模板，默认 preset，n=25）

| 指标 | 变更前 | 变更后 |
|---|---:|---:|
| 服务层 P50 | 381.75 ms | **370.76 ms（−11.0 ms，−2.9%）** |
| 服务层 P95 | 397.82 ms | **386.03 ms** |
| 引擎时间 P50 | 220.47 ms | 220.41 ms（不变） |
| wrapper 占比 | 42.4% | **40.5%** |
| 每设计 `_multi_factor_validation` 调用 | 900 | **300（−67%）** |
| 设计结果 JSON | — | **逐键完全一致**（`d6fb2feeeede0395`） |

证据：[validation pass 优化](evidence/2026-10-18-design-validation-pass-opt/README.md)。

## 4. 正确性

- 完整设计结果与变更前快照逐键比较一致；
- design 相关测试（optimization/p0/thermo/api specificity/workflow/services/primerdesign）**112 passed**；
- 全量门禁见 §5。

## 5. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1901 passed, 1 skipped, 34 deselected, 1 warning, 257.66 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用 85 files / 610 tests、lint 通过 | 0 |

## 6. 回滚单元

- 代码：`_apply_pair_score`/`_primer_results_to_pairs` 的 `validate` 参数与 `_design_with_optimization` 的
  `validate=False` 调用，+ evidence 快照一起回滚；回滚后恢复 900 次校验（结果不变，只是更慢）。
- 文档：本文件、validation pass 证据、`plan.md` §41、`docs/README.md` 可独立回滚。

## 7. 未验证 / 仍开放

- 仅设计管线；batch/methylation/promoter 仍 eager（未改变其行为/性能）。
- 新候选池消费者若在 rank 前读取校验字段，需要重新评估该 flag（当前无）。
- 单机/warm cache/单模板合成数据；未做多模板/真实数据统计分布。
- 剩余 wrapper ~150 ms 中大头是 thermo（end-stability/heterodimer）与候选池评分；进一步优化需要改变计算/缓存策略，需科学结果回归。
- 正式 INP、慢盘/冷盘、远程 gzip 墙钟、10k 行库真实统计仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 8. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §41；`2026-10-18-design-clean-cache-attempt/` 的后续项已由本轮完成。
