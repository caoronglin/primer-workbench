# 第二轮 Batch D：BLAST/gapped 判据验证记录

> 日期：2026-09-17
> 状态：**部分实施**。机制、显式证据、解析层基准与“以 BLAST 为准”的引擎裁决已落地；真实 blastn 运行与 B1 期望值更新未完成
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

## 5. 引擎裁决（所有者决定：以 BLAST 为准）

所有者于本轮决定：**BLAST 为权威引擎**。具体落地：

| 层 | 行为 |
|---|---|
| 后端 `_run_combined_specificity` | 结果新增 `authoritative_engine: "NCBI BLAST+"` 与 `engine_authority`；两个引擎仍同时运行并各自保留报告 |
| 后端 `queue_automatic_specificity` | 响应新增 `specificity_authoritative_engine`（仅在 BLAST 可用时生效） |
| 前端 `recomputeCombinedValidation` | 当 BLAST 已筛查该候选时，`components.specificity` 取 BLAST 分数（不再取两引擎最小值）；Bowtie 分数仍记录在 `specificity_evidence.bowtie_score`，冲突标记 `specificity_conflict` 保留，新增 `authority` 与 `unscreened_engines` |
| 证据缺失边界（H-A.6） | **报告缺失或引擎失败仍为 `not_screened`**（新增 `missing` 标记）；只有“引擎运行了但无法给出判定”（如 ungapped Bowtie 碰到 indel 位点）才让位于 BLAST，并在 `unscreened_engines` 中披露 |
| 硬失败 | 仍取两引擎并集（`product_count_gt_one`、`off_target_only` 等由任一引擎命中即失败） |

行为差异记录：

| 场景 | 旧行为 | 新行为 |
|---|---|---|
| Bowtie 与 BLAST 均筛查但分数不同 | 取较低分（保守） | 取 BLAST 分，Bowtie 分保留为冲突证据 |
| Bowtie `not_screened` + BLAST 已筛查（indel/paralog） | 整体 `not_screened` | 采用 BLAST 判定，`unscreened_engines: ["Bowtie 1"]` |
| Bowtie 报告缺失或引擎失败 | `not_screened` | 不变：`not_screened` |

未改变：任何评分常数、3′ 判据、Primer3 参数默认值、`cases.yaml`、`baselines.json`。

仍待处理：B1 三个 indel case 的 `expected` 已按“以 BLAST 为准”更新为 `will_amplify`（见 §5.1），真实 BLAST+ 与真实 Bowtie 均已复测。

### 5.1 B1 期望值更新与真实引擎复测（2026-09-17）

| 文件 | 变更 |
|---|---|
| `tests/benchmark/cases.yaml` | 版本 3→4；三个 indel case 的 `expected` 由 `will_not_amplify` 改为 `will_amplify`，`reason` 说明 BLAST 权威依据；`ground_truth_version` 2026-08-30→2026-09-17 |
| `tests/benchmark/baselines.json` | 版本 4→5；`not_screened_capability` 标注为 Bowtie 能力缺口并记 `authoritative_engine`；新增 `gapped_engine` 块（引擎、版本、预期结果、真实验证标记）；更新 notes |
| `tests/benchmark/test_b1_gapped_blast.py` | 断言改为对照 `gapped_engine.expected_outcomes` 与 case `expected` |

真实引擎复测（本次会话实际执行）：

| 命令 | 结果 |
|---|---|
| `BOWTIE_PREFIX=/tmp/bowtie1 bash scripts/prepare_bowtie.sh` | 安装 Bowtie 1.3.1（GitHub release） |
| `PRIMER_BOWTIE_BIN=... pytest tests/benchmark/test_b1_offtarget.py -q -o addopts=''` | 4 passed；metrics 与基线完全一致（precision 0.5385、recall 1.0、accuracy 0.6842、not_screened=3 个 indel） |
| `PRIMER_BLAST_ARCHIVE_DIR=/tmp/primer-blast/blast pytest tests/benchmark/test_b1_gapped_blast.py -q -o addopts=''` | 1 passed；BLAST+ 2.17.0+，三个 indel 均 `will_amplify=true`，`gapped_hit_pairs=3` |

结论：Bowtie 路径的 19 个 screened case 指标未变（indel 不进入该指标集）；gapped 路径的三个 case 由真实 BLAST+ 验证为阳性，与新的 `expected` 一致。

## 6. 验证命令与退出码

| 命令 | exit | 结果 |
|---|---:|---|
| `.venv/bin/python -m pytest tests/test_gapped_evidence.py -q` | 0 | 3 passed |
| `.venv/bin/python -m pytest tests/test_design_specificity_workflow.py -q` | 0 | 9 passed（含 `authoritative_engine` 断言） |
| `.venv/bin/python -m pytest tests/benchmark/test_b1_gapped_blast.py -q -rs` | 0 | 1 skipped（无 BLAST+） |
| `.venv/bin/python -m pytest tests/ -q` | 0 | 579 passed，4 skipped，1 warning，60.71s |
| `cd frontend && npm run lint && npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true && npm run build` | 0 | 26 files / 165 tests passed；构建 1.97s |
| `node scripts/check-frontend-budget.mjs` | 0 | 243703 B gzip，+73 B（限 15360 B） |
| `.venv/bin/python -m ruff check primer3 tests` | 0 | All checks passed |

4 个 skip：2 项 B1 Bowtie、1 项 samtools、1 项 BLAST gapped（本轮新增）。它们不是通过。

## 7. 未验证

- 真实 BLAST+ 与 Bowtie 基准本轮已实际运行（见 §5.1）；但两者都只覆盖合成 fixture，不能替代湿实验或独立数据集。
- 未做湿实验或独立数据集验证；三个 indel case 的期望值已按 BLAST 权威更新，并由真实 BLAST+ 验证为阳性（仍属计算预测，不是湿实验真值）。
- B2 公开数据集按所有者决定不引入；hg38 内存门禁按所有者决定不做（**不得**在发布说明中声称已覆盖）。
- 未新增 UI 徽标展示 `gapped` 字段。

## 8. 回滚单位

`primer3/web/services/blast_service.py` 的命中/报告/结果级证据字段、`primer3/web/services/design_specificity_workflow.py` 的权威标记、`frontend/src/features/primer-design/specificityRanking.js` 的裁决规则与对应测试、本记录与 plan.md/docs 索引更新。B1 `baselines.json`、`cases.yaml` 与任何评分常数均未改动。
