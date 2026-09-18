# 第二轮 Batch D：BLAST/gapped 判据验证记录

> 日期：2026-09-17
> 状态：**部分实施**。机制、显式证据与解析层基准已落地；真实 blastn 运行、湿实验真值与 B1 期望值冲突待确认
> 基线提交：`e5e0123` + Batch A/B/C 未提交改动；本次修改尚未提交
> 对应问题：plan.md Batch D（indel/gapped 覆盖）

## 1. 项目所有者决策（本轮）

| 决策项 | 结论 |
|---|---|
| indel/gapped | **补 BLAST/gapped 判据**（使用仓库既有 BLAST 路径，不新增平行引擎） |
| B2 公开数据集 | **不允许**：不引入 RTPrimerDB/论文数据集，不新建 `tests/benchmark/test_b2_public.py` |
| hg38 内存门禁 | **不做**：不建立该测量，也不在文档中声称已完成 |

## 2. 判据内容（未改变任何评分常数或 3′ 规则）

BLAST 路径的 gapped 判据在实现中已经存在；本轮把它显式化并加入证据字段，规则本身未修改：

| 环节 | 规则 | 位置 |
|---|---|---|
| 准入 | 全长比对：`qstart=1`、`qend=query length`、`qcov >= query_coverage`（默认 100） | `primer3/web/services/blast_service.py` `_parse_hits` |
| gap 上限 | `max_gaps`（默认 1，钳制在 0..1）；超过则丢弃该命中 | 同上 + `check_genome` |
| 证据 | 命中带 `gaps`、`gapped`、`gap_openings`、`binding_basis`、`gap_positions`、`three_prime_seed_mismatches`、`three_prime_terminal_mismatch` | 同上 |
| 延伸判定 | 复用共享的 3′ 五聚体 ΔG 规则（`thermo.hybridization.binding_risk`），gap 本身不否决延伸 | 同上 |
| 否决条件 | 只有当 gap 落在 3′ 种子（末 5 nt）或末位碱基时才阻止延伸 | 同上 |
| 报告 | 命中级 `gapped`；配对级 `left/right_gapped_hit_count`、`gapped_hit_count`；结果级 `criterion` 块与 `summary.gapped_hit_pairs` | 同上 |

新增字段全部是**追加**：既有 `gaps`、`mismatches`、`will_amplify` 语义未变。前端已经将 `gaps > 0` 计入 off-target 证据（`frontend/src/features/results/ResultsPanel.jsx:151`、`screeningSummary.js:22`），本轮未新增 UI 徽标。

## 3. 解析层实测证据（全环境可运行）

`tests/test_gapped_evidence.py` 用 check-in 的 fixture 与 `cases.yaml` 构造 blastn-short 输出行，避免与基准构造漂移：

| 断言 | 结果 |
|---|---|
| 三个 indel 构造（1/2/3 bp 插入）均被准入为全长比对 | 通过 |
| `gapped is True`、`gap_openings == 1`、`binding_basis == "gapped_alignment"` | 通过 |
| `gap_positions == [11]`（插入位于距 3′ 端 11 nt 处，不在末 5 nt 种子内） | 通过 |
| `three_prime_seed_mismatches == 0`、`three_prime_terminal_mismatch is False` | 通过 |
| `max_gaps=0` 时同一行被拒绝 | 通过 |
| 共享 3′ 规则判定 `extendable is True`；`three_prime_match_len == 12`（11 个连续 3′ 匹配 + 插入碱基恰好相同，第 12 位首次错配） | 通过 |

## 4. 真实引擎覆盖（本环境未执行）

新增 `tests/benchmark/test_b1_gapped_blast.py`：对同一 synthetic fixture 调用真实 `BlastService.check_genome`，断言三个 indel 位点被准入、带 gap 标记并被筛查（`will_amplify` 为布尔值而非 `not_screened`），并打印引擎版本与结果。

本机无 `blastn`/`makeblastdb`，该用例 **skip**（`engine=unavailable`）。设 `PRIMER_REQUIRE_BLAST_ENGINE=1` 时 skip 转为失败，供具备 BLAST+ 的环境做硬门禁；未把它并入 CI，因为现有 CI 只固定 Bowtie 1.3.1。

## 5. 未决冲突（需要科学侧确认，未擅自改动）

B1 基准中三个 indel case 的 `expected` 是 `will_not_amplify`，而 `baselines.json` 的注释明确写着这些是 **unsupported-capability coverage, not negative observations**。两条路径的当前行为：

| 路径 | 行为 |
|---|---|
| Bowtie（ungapped） | `will_amplify = null`（`not_screened`），已冻结在 `baselines.json` |
| BLAST（gapped，本轮显式化） | 全长 gapped 命中被准入，3′ 端完整 → `will_amplify = True` |

也就是说：**同一对引物在两条路径下结论不同**，而 B1 的 `expected` 字段与 BLAST 判据相反。本轮**没有**修改 B1 的 `expected`、`case_outcomes` 或 metrics 基线，也没有把 gapped 结果并回 Bowtie 基线，因此不产生静默的科学结论变更。

需要所有者确认其一：

1. 认定 B1 三个 indel case 的 `expected` 是能力覆盖约定而非生物学真值 → 在 B1 中把 gapped 结果作为独立指标记录，不改 `case_outcomes`；
2. 认定这些 paralog 确实不扩增（例如规定「引物结合区内任何 gap 都否决延伸」）→ 属于**改变生物学判据**，必须另立任务做文献查核与独立数据验证后再实施；
3. 维持现状：BLAST 路径按 3′ 规则给出 True，Bowtie 路径保持 `not_screened`，文档显式声明两引擎的能力差异。

在得到确认前，本记录不宣称这三个 case 的生物学结论。

## 6. 验证命令与退出码

| 命令 | exit | 结果 |
|---|---:|---|
| `.venv/bin/python -m pytest tests/test_gapped_evidence.py -q` | 0 | 3 passed |
| `.venv/bin/python -m pytest tests/benchmark/test_b1_gapped_blast.py -q -rs` | 0 | 1 skipped（无 BLAST+） |
| `.venv/bin/python -m pytest tests/ -q` | 0 | 579 passed，4 skipped，1 warning，59.19s |
| `.venv/bin/python -m ruff check primer3 tests` | 0 | All checks passed |

4 个 skip：2 项 B1 Bowtie、1 项 samtools、1 项 BLAST gapped（本轮新增）。它们不是通过。

## 7. 未验证

- 未在真实 BLAST+ 上运行 gapped 基准；解析层构造行不能替代真实 blastn 输出。
- 未做湿实验或独立数据集验证；三个 indel case 的生物学期望仍未定。
- B2 公开数据集按所有者决定不引入；hg38 内存门禁按所有者决定不做（**不得**在发布说明中声称已覆盖）。
- 未新增 UI 徽标展示 `gapped` 字段。

## 8. 回滚单位

`primer3/web/services/blast_service.py` 的命中/报告/结果级证据字段、`tests/test_gapped_evidence.py`、`tests/benchmark/test_b1_gapped_blast.py`、本记录与 plan.md/docs 索引更新。B1 `baselines.json`、`cases.yaml` 与任何评分常数均未改动。
