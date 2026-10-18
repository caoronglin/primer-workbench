# 2026-10-18 primer design `clean_sequence` LRU 缓存尝试（已撤回）

> 结论：**无可测量的收益，已撤回**，不保留该改动。记录以避免后续重复尝试。

## 假设

cProfile 显示单次设计约 3,900 次 `clean_sequence()` 调用（模板按每个候选 pair 重复清洗、primer 序列在 pair 间重复）；
`clean_sequence` 是纯函数。加 `@lru_cache(maxsize=2048)` 预期减少字符串处理。

## 测量

方法：`docs/optimization/evidence/2026-10-18-perf-profile/t6_design_run.py`（2,000 bp 合成模板、默认 preset、n=25）。
先跑基线，再加缓存重跑；同一请求的完整设计结果用 [snapshot.py](snapshot.py) 逐键比较。

| 指标 | 基线 | 加缓存后 |
|---|---:|---:|
| 服务层 P50 | **381.75 ms** | 381.85 ms |
| 服务层 P95 | 397.82 ms | 395.58 ms |
| 引擎 replay P50 | 220.47 ms | 220.03 ms |
| 设计结果 SHA-256 前缀 | `d6fb2feeeede0395` | `d6fb2feeeede0395`（完全一致） |

**结论**：字符串清洗不是可测量的瓶颈（相对 220 ms 引擎时间），差异在噪声内；为不引入无收益的全局缓存状态，已撤回。
原始设计结果见 [design-result-before.json](design-result-before.json) / [design-result-after.json](design-result-after.json)。

## 后续

**后续（第 19 轮已实施）**：重复校验已消除（`_apply_pair_score(validate=False)` + 设计管线只保留 `_rank_pairs` 的约束感知校验）：
每设计校验调用 900 → 300，服务层 P50 381.75 → **370.76 ms（−2.9%）**，设计结果逐键一致。见 `../2026-10-18-design-validation-pass-opt/`。
