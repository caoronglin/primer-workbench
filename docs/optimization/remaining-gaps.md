# 剩余缺口审计（2026-08-30，基于 v3.6.0 工作区实测；2026-09-26 状态复核）

> 2026-09-26 复核：下方 P0 已修复；P1 表中已闭环/已由所有者决策关闭的项已标注，历史快照；2026-10-16 复核：BED 已有直接回归，剩余长期项为 k-mer 预筛、B3 湿实验和 IMA 连接器。

本文只记录**已核实的未完成项与新增缺陷**，不重复施工方案中已通过的部分。
每条均附 `文件:行号` 证据。

---

## P0 · B1 基准集在测量一个假引擎（门禁失效）

> **处置状态（2026-08-30）**：已修复。B1 现在对 checked-in `synthetic_10kb.fa` 调用真实 `BowtieService.check_genome` 和 `hybridization.binding_risk`，基线固定为 bundled `bowtie-1.3.1`、参考 FASTA SHA-256 和实际 product 指标。2000 bp 上界、2001 bp 拒绝、3′ terminal mismatch、seed mismatch、tandem/cross-contig 与显式 max-mismatch clamp 都由产品报告和证据字段验证。Bowtie/hybridization 不可用时结果是 `engine=unavailable` skip；3 个 gap case 则明确保留为 `not_screened`，待 BLAST/gapped criterion 补覆盖。下方保留原始发现作为历史证据。

### 事实

`tests/benchmark/metrics.py:55-76`：

```python
def fake_legacy_amplifies(case: Mapping[str, Any], *, max_mismatches: int = 2) -> bool:
    """Emulate the pre-P0 search/pairing layer over explicit synthetic hits.

    The legacy model counts mismatches but has no 3-prime terminal rule and no
    2000 bp product cap. ...
    """
    observation = case.get("legacy_observation") or {}
```

`tests/benchmark/conftest.py:36-39`：

```python
@pytest.fixture(scope="session")
def benchmark_engine():
    # This is deliberately pure Python: Bowtie/BLAST remain optional runtime tools.
    return "python-fake-bowtie"
```

`tests/benchmark/test_b1_offtarget.py:24`：

```python
observed = [fake_legacy_amplifies(case) for case in benchmark_cases]
```

### 后果

1. **被测对象不是产品代码。** 真实链路
   `bowtie_service.py` → `blast_service.py` → `thermo/hybridization.py`
   在这 4 个基准测试中**一次都没有被调用**。
2. **门禁结构上不可能发现回归。** `observed` 由永不变化的 fake 计算，
   `test_b1_offtarget.py:34-44` 的"不得劣于基线"断言恒真。
   把 `hybridization.py:59` 的 `extendable` 判据整个删掉，基准仍然 4 passed。
3. **基线数字是假引擎的，不是产品的。**
   `baselines.json` 记录 precision **0.467**、F1 0.636、
   `three_prime_terminal_mismatch.false_positive_rate` **1.0**、
   `long_product.false_positive_rate` **1.0** ——
   这些是 fake 的分数，却已成为发布门禁的比较基准。
4. **错误行为被断言为必须**（`test_b1_offtarget.py:51-57`）：

   ```python
   assert fake_legacy_amplifies(by_id["three_prime_seed_mismatch_1_1"])
   assert fake_legacy_amplifies(by_id["terminal_mismatch_1"])
   assert fake_legacy_amplifies(by_id["distance_over_2000_1"])
   ```

   三条分别直接违反 **H5.1**（3′ 端首位碱基必须完全匹配才可判可延伸，
   已实现于 `hybridization.py:59`）与 **2000 bp 产物上界**
   （已实现于 `bowtie_service.py:772`、`blast_service.py:643`）。
   与 `PrimerDesignPage.test.jsx:124-132` 是同一类反模式，层面更高、危害更大。

### 修复要求

- 把 `fake_legacy_amplifies` 重命名为 `legacy_reference_amplifies`，
  仅作为**历史对照**保留，不得作为 `observed` 来源。
- 新增 `real_engine_amplifies(case)`：对 `tests/benchmark/genomes/synthetic_10kb.fa`
  真实调用 Bowtie/BLAST 服务，或对产物上界与 3′ 判据做可注入的单元级调用。
  外部工具缺失时**必须 skip 而非用 fake 顶替**，并在报告中显式标注
  `engine=unavailable`（呼应 H6 与 `not_screened` 语义）。
- 删除 `test_b1_hard_boundary_cases` 中三条 `assert ... is True` 的反向断言，
  改为断言真实引擎下的正确行为。
- 用真实引擎重跑后**重新生成 `baselines.json`**，并在文件内标注
  `engine` 字段的实际取值（`python-fake-bowtie` → `bowtie-1.3.1` 或 `hybrid-criterion`）。

---

## P1 · 尚未完成的其他项

| 项 | 现状（2026-09-26 复核） | 证据 |
|---|---|---|
| **H3.1 hg38 全基因组内存门禁** | **已由所有者决定关闭**（plan §8：不做）。仅完成 B73 测量 1.676 GiB，文档已声明不可替代 hg38 | `w8-verification.md:71,81`；`plan.md` §7/§8 |
| **k-mer 预筛** | **开放**。`design_service` 的候选预筛仍是 Python 分数阈值；仓库已无 Rust 实现（`crates/` 已删除），2026-10-16 已测 B1 22 对/44 条引物，左/右 hit 合计 18/22、无截断；过滤召回边界和更大数据证据仍缺失 | `design_service.py` |
| **B2 公开数据集基准** | **已由所有者决定关闭**（plan §8：不允许引入外部数据集）。仅保留 `tests/test_public_dataset_accuracy.py` 对 vendored bindings / 模拟实现的一致性检查；RTPrimerDB、论文脱靶案例、重复序列数据集不建立 | `tests/test_public_dataset_accuracy.py`；`plan.md` §8 |
| **B3 湿实验回归** | **开放**（超出本仓库范围，需独立项目）| 同上 |
| **IMA 生物信息学知识库** | **开放**。没有仓库管理的 IMA 连接器；外部连接器状态无法由本仓库证明 | 参数校准文档 §8 |
| **BED 坐标解析** | **已有直接回归**（2026-10-16 源码复核）：半开区间只转换一次，分发契约及 API 150..220 断言均存在；当前全量执行状态见最新验证记录 | `tests/test_annotation_parsers.py`；`tests/test_feature_store.py` |

---

## 历史在途改动（已并入 v3.7.2）

以下 searchable-select 工作树改动已随 v3.7.2 提交，表格保留为历史记录。

| 文件 | 行数 | 内容 |
|---|---:|---|
| `frontend/src/features/genome/GenomeWorkspace.jsx` | +110/−69 | 参考模板/染色体改为可搜索选择 |
| `frontend/src/features/primer-design/GenomeContextPanel.jsx` | +59/−35 | 同上，坐标面板 |
| `frontend/src/features/primer-design/PrimerDesignPage.jsx` | +44/−10 | 接入 searchable select |
| `frontend/src/features/results/QualityReviewPage.jsx` | +19/−18 | 判读展示调整 |
| `frontend/src/app/App.jsx` | +13/−10 | 导航 |
| `frontend/src/shared/lib/i18n.jsx` | +23 | 新增 `genome.searchReference` / `searchChromosome` 等 |
| `frontend/src/shared/styles/theme.css` | +30 | `.searchable-select-*`、`::-ms-expand`、移动端 `.status-chip-rail` |
| `frontend/src/components/ui/select.jsx` | +14/−5 | `appearance: none` 相关 |
| `frontend/src/components/ui/searchable-select.jsx` | 新增 | 带测试的独立组件 |

**2026-08-30 历史复测**：当时未提交工作树的 gzip 总增量为 **15,231 B / 14.874 KiB**，低于 15 KiB 上限 **129 B**。该数字只适用于当时的工作树；v3.7.2 的最终口径与当前基线见 [phase-3-verification.md](phase-3-verification.md) 与 [current-baseline-2026-09-15.md](current-baseline-2026-09-15.md)。（2026-09-26 更新：当前 `.github/workflows/quality-baseline.yml` 的 frontend job 已运行 `node scripts/check-frontend-budget.mjs` 与资源同步校验，该缺口已由 CI 覆盖。）

---

## 环境限制（历史记录：SMB 挂载环境）

以下观察来自当时的 SMB 工作区，仅作历史记录；当前机器上的复测见 [current-baseline-2026-09-15.md](current-baseline-2026-09-15.md)。

- **vitest 在当前 SMB 挂载上不可用**：本次执行 17 分 30 秒仅完成 **5/18 个测试文件、7 个用例**，
  伴随 15 个 `[vitest-worker]: Timeout calling "fetch"`（collect 511 s、environment 2650 s）。
  归档的"18 files / 74 tests passed"在此环境**无法复现**。
- **eslint 通过**：`node node_modules/eslint/bin/eslint.js src --max-warnings=0` → exit 0（耗时 9 分 5 秒）。
  注意 `npx eslint` 会解析到系统 ESLint 6.4.0 并报"找不到配置文件"，
  `node_modules/.bin/eslint` 在 SMB 下报 `Cannot find module '../package.json'` —— 两者都是挂载伪影，
  必须用 `node node_modules/eslint/bin/eslint.js` 直调。
- 工作区残留 `frontend/*.exit`（14 个）与 `frontend/.{build,lint,test}-coord-check`
  等协调文件，其中 `eslint-roadmap-current.exit=1`、`vitest-page-p0.exit=1` 已过期，建议清理。

---

## 建议优先级

1. **补 B1 的 indel 覆盖**——（2026-09-26 更新：**已由第二轮 Batch D 闭环**：gapped/BLAST 判据落地、“以 BLAST 为准”，B1 期望值更新并由真实 BLAST+ 验证；见 [Batch D 记录](2026-09-17-batch-d-gapped-verification.md)。）
2. 前端 Bundle 预算以 [phase-3-verification.md](phase-3-verification.md) 的 v3.6.0 基线口径为准（当前 HEAD 总量 238,056 B）；任何前端变更重测并记录基线提交，不再引用历史 129 B 余量。
3. hg38 H3.1 压测——（2026-09-26 更新：**所有者决定不做**，见 plan §8。）
4. 补 B2 公开数据集基准。
5. 建 IMA 生物信息学知识库（外部系统，需先定义仓库外连接契约）。

2026-10-16 已完成小型 B1 输入与 hit 规模测量。现有 Python 打分预筛继续限制候选规模；缺少更大数据收益与含 indel 的召回边界，k-mer 尚不接入生产过滤。
