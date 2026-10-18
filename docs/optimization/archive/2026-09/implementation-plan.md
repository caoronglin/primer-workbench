# Primer 工作台准确率提升 — 整合施工方案

> 版本：v3.6.0｜编制日期：2026-08-29
> 状态：**历史方案**（2026-09-15 核对）。已被 phase-2 / phase-3 取代，保留为历史证据；勿按本文件重新施工。
> 本文是**唯一施工依据**，整合了问题诊断、参数校准、约束条件与 UI 动效改造。

## 文档地图

| 文档 | 定位 | 关系 |
|---|---|---|
| **本文 `implementation-plan.md`** | **施工依据**：做什么、按什么顺序、受什么约束、怎么验收 | 主文档 |
| `full-stack-accuracy-plan.md` | **问题诊断**：28 条缺陷的代码级证据与根因 | 回答"为什么改" |
| `parameter-calibration.md` | **参数取值**：校准后的数值与文献出处 | 回答"改成多少" |

阅读顺序：诊断 → 校准 → 施工。本文不重复前两份的论证，只引用结论。

---

# 第一部分 · 约束

约束按**不可协商程度**分两级。硬约束（H）违反即打回，软约束（S）违反需书面说明理由。

## H1 兼容性与数据约束

| 编号 | 约束 | 理由 |
|---|---|---|
| H1.1 | **`/api/v1/*` 现有字段只增不改、只放宽不收紧**。新语义一律用新字段（如 `specificity_status`），旧字段保留并在下一个主版本标记 deprecated | 前端、PyInstaller 两端共用同一 API |
| H1.2 | **已落盘的 job JSON 必须能被新版本读出**。读取层要做向后兼容：旧记录没有 `validation_status="not_screened"`，读时按 `null → not_screened` 归一，不得报错 | `PRIMER_DATA_DIR/jobs` 是用户资产，README §"History, restart recovery" 明确承诺过 |
| H1.3 | **Bowtie/BLAST 报告输出格式变更必须同时更新 `tests/` 中的解析器用例**，不得只改生产代码让测试自己适配 | 防止测试反向追随实现 |
| H1.4 | **不引入新的必需外部依赖**。Bowtie/BLAST 仍是可选，缺失时必须明确报告 `unavailable` 而非静默跳过 | README 承诺"UI continues without it and reports the unavailable status" |

## H2 行为变更约束（最高风险项）

| 编号 | 约束 | 理由 |
|---|---|---|
| H2.1 | **`dntp_conc 0.6 → 0.25` 会改变全部历史 Tm 值**，属破坏性变更。必须：① 进 CHANGELOG 显著位置；② 在 B1/B2 基准集上跑完整回归；③ 提供 `PRIMER_LEGACY_DNTP=1` 开关保留旧行为至少一个版本 | 用户可能已按旧 Tm 排好了实验 |
| H2.2 | **引入 `not_screened` 态会让一部分当前显示 pass 的候选降级**。这是预期效果不是 bug，但必须：① 同步更新 UI 文案说明原因；② 在 release notes 里明说"通过率下降不代表质量下降" | 否则会被当成回归缺陷 |
| H2.3 | **任何打分常数的改动都必须先在 B1 合成集上跑出前后对比数字**，禁止"感觉更合理了"就直接合并 | 这是整个方案的前提（根因 A） |
| H2.4 | **特异性一票否决的判定条件必须可枚举、可审计**。禁止出现"综合来看不太好"这类无法追溯的判定 | 用户要能点开看到是哪一个位点触发的 |

## H3 性能约束

| 编号 | 约束 | 阈值 |
|---|---|---|
| H3.1 | 去掉 Bowtie `--strata` 后，**单次全基因组扫描内存峰值 ≤ 2 GB（人类基因组 hg38）** | 超标则必须先上 k-mer 预筛再改 |
| H3.2 | 设计接口 `POST /api/v1/design` 同步响应 **P95 ≤ 3 s**（不含后台特异性任务） | 现状交互式设计是同步的 |
| H3.3 | 候选列表重排动画**单帧耗时 ≤ 16 ms**，卡片数 ≤ 50 时不得掉帧 | 见第四部分性能预算 |
| H3.4 | 前端 bundle 体积增量 **≤ 15 KB gzip**。优先用现有 CSS 基建，**原则上不引入动画库** | 见 S7.1 |
| H3.5 | 后台特异性任务不得阻塞 UI；进度必须通过已有 SSE 通道上报，前端**禁止轮询** | 已有 `useJobEvents.js` 与 `/jobs/{id}/events` |

## H4 安全与部署约束

| 编号 | 约束 |
|---|---|
| H4.1 | 保持 local-first 单用户定位，默认绑定 `127.0.0.1`。本方案不引入任何多用户/鉴权改造 |
| H4.2 | 新增的诊断字段不得泄露本机绝对路径（现有 `promoter.py` 的 `SEQUENCE_ID` 含坐标是可接受的） |
| H4.3 | 打分配置若做成用户可改，必须做范围校验，禁止任意值写入影响判据 |

## H5 生物学正确性约束（物理边界，不可违反）

这些不是工程偏好，违反会得到物理上无意义的结果。

| 编号 | 约束 |
|---|---|
| H5.1 | 引物 3′ 端**第一个碱基必须完全匹配**才可判为可延伸。依据：MFEprimer-3.0 (NAR 2019) 摘要 |
| H5.2 | ΔG 计算必须与 Tm 使用**同一套**盐修正与热力学参数（`santalucia`）。禁止 Tm 用 A 套参数、ΔG 用 B 套 |
| H5.3 | 判据只用于**排序与风险提示**，输出必须保留"筛选证据，非实验成功率承诺"的语义。README §"Specificity screening" 已有此表述，不得弱化 |
| H5.4 | 产物长度上界是**实验体���相关**参数，不是普适常数。默认 2000（MFEprimer `-S`），必须可由用户按体系覆盖 |
| H5.5 | 排序权重、`pass/warning` 分界、`multiplicity` 罚分上限**不得以文献为据**（无文献可依）。只能用 B3 湿实验数据标定，在此之前一律标注为"启发式" |

## H6 测试与门禁约束

| 编号 | 约束 |
|---|---|
| H6.1 | `tests/benchmark/baselines.json` 中的指标**只允许上升**。需要下调时必须人工 review 并写明理由 |
| H6.2 | 每个 P0/P1 改动必须配一个**能复现该缺陷的失败用例**（先红后绿）。禁止"改完代码顺手把测试断言也改了" |
| H6.3 | 前端 `specificityRanking.js` 必须有独立单测（当前没有），覆盖：报告键错位、报告缺失、分量缺失三种分支 |
| H6.4 | 动效改动必须有 `prefers-reduced-motion` 降级路径，且需在测试中断言降级生效 |

## S 软约束（违反需说明理由）

| 编号 | 约束 |
|---|---|
| S7.1 | 优先复用 `theme.css` 已有动效基建，**不引入 framer-motion / gsap 等动画库** |
| S7.2 | 单个 PR 只做一件事，原子提交，便于二分定位 |
| S7.3 | 新增常量集中在 `settings.py` / 常量模块，禁止散落魔法数字 |
| S7.4 | 涉及生物语义的判据改动，PR 描述中必须给出文献出处 |

---

# 第二部分 · 施工总览

## WBS 与依赖

```text
B1 合成基准集 ──┬──> P0 止血 ──┬──> P1 引擎修复 ──┬──> P1+ ΔG 判据 ──┐
                │              │                  │                    │
                └──────────────┴──────────────────┴──> P2 坐标注释 ────┼──> 发布
                                                                       │
                               UI 施工包（动效 + 判读）───────────────┘
                               └─ 依赖 P0 的 not_screened 语义先定稿
```

**关键路径**：B1 基准集 → P0 → P1 → P1+。UI 施工包与 P2 可并行，但**必须在 P0 的
`not_screened` 语义定稿后再动 UI**，否则 UI 会返工。

## 阶段划分

| 阶段 | 周期 | 内容 | 可独立发布 |
|---|---|---|---|
| W1 | 第 1 周 | B1 合成基准集 + P0 止血 | ✅ 是，且应尽快发 |
| W2–W3 | 第 2–3 周 | P1 特异性引擎修复 | ✅ 是 |
| W3–W5 | 并行 | P2 坐标注释 + chemistry | ✅ 是 |
| W4–W6 | 第 4–6 周 | P1+ ΔG 判据替换 | ❌ 需 B1/B2 验证 |
| W5–W7 | 并行 | **UI 施工包（含动效）** | ✅ 是（部分可提前） |
| W8 | 第 8 周 | 联调、基准回归、发布 | — |

---

# 第三部分 · 分阶段施工方案

## W1 · B1 合成基准集 + P0 止血

### W1-A 建 B1 合成基准集（**先做，否则后面无法验收**）

**新建** `tests/benchmark/`：

```
tests/benchmark/
├── conftest.py          # 生成/加载合成基因组与 ground truth
├── metrics.py           # recall / precision / MAE
├── baselines.json       # 基线，只允许上升
├── genomes/
│   └── synthetic_10kb.fa
├── cases.yaml           # 标注了 ground truth 的引物对
└── test_b1_offtarget.py
```

**合成基因组构造**（10 kb 主模板 + 植入位点）：

| 植入类型 | 数量 | ground truth | 用来测什么 |
|---|---|---|---|
| 完全匹配靶位点 | 1 | `will_amplify` | 基本召回 |
| 1/2/3 错配位点，错配集中在 5′ 端 | 各 2 | `will_not_amplify` | 5′ 错配不应误判为脱靶 |
| 1/2 错配，其中 1 个落在 3′ 端第 1–9 位 | 各 2 | `will_amplify` | 3′ 错配才是真风险（H5.1） |
| 3′ 端首位错配 | 2 | `will_not_amplify` | 硬约束 H5.1 |
| 含 1–3 bp indel 的旁系位点 | 3 | `will_not_amplify` | Bowtie `-v` 模式盲区 |
| 串联重复区（同一 subject 双结合位点） | 2 | `will_amplify` | 测 `max_hsps` 缺陷 |
| 跨染色体单向引物位点 | 2 | `will_not_amplify` | 测配对逻辑 |
| 距离 > 2000 bp 的伪产物对 | 2 | `will_not_amplify` | 测产物上界 |

**验收**：`pytest tests/benchmark -q` 全绿，并输出当前基线数字写入 `baselines.json`。

### W1-B P0 止血

对应诊断文档 P0 六条。按此顺序改，每步一个原子提交。

**B1. 三态改造**（消灭 50 分默认值）

- `primer3/web/services/design_service.py:397`
  ```python
  # 前：specificity_score = 50.0
  specificity_score: float | None = None       # 无证据 = 无分，不是中等分
  ```
- 同文件 `_bowtie_target_score`（`:147-161`）返回值类型改 `float | None`，`unclassified` 返回 `None`
- 新增 `VALIDATION_STATUSES = ("pass", "warning", "fail", "not_screened")`
- `_multi_factor_validation`：有分量为 `None` 时，权重按剩余分量**重新归一化**，
  且 `status` 强制为 `not_screened`（不得进入 pass/warning/fail 三态）

**B2. 特异性一票否决**

```python
# design_service.py _multi_factor_validation
hard_fail = (
    int((specificity or {}).get("product_count", 0) or 0) > 1
    or (bowtie or {}).get("target_status") == "off_target_only"
    or "high" in risks
)
if hard_fail:
    status = "fail"        # 直接判死，不参与加权
```

**B3. 报告键统一为 `pair_id`**

- `primer3/web/services/blast_service.py:702`：`"pair_index": index` → `"pair_id": pair["pair_id"]`
  （与 `bowtie_service.py:647-651` 对齐）
- `frontend/src/features/primer-design/specificityRanking.js:120-122`：建索引与取值统一用 `pair_id`；
  报告数与候选数不等时显式告警

**B4. 合并策略改 `min` + 冲突标记**（`specificityRanking.js:154-155`）

```js
if (hasBlast && hasBowtie) {
  components.specificity = Math.min(bowtieSpecificityScore(bowtie), genomeSpecificityScore(blast))
  conflict = Math.abs(bowtieSpecificityScore(bowtie) - genomeSpecificityScore(blast)) >= 30
} else if (hasBlast) { ... } else if (hasBowtie) { ... }
```

**B5. 补截断标志**

- `bowtie_service.py:370` / `:539`：截断时置 `hits_truncated` / `amplicons_truncated`
  （BLAST 侧 `blast_service.py:715` 已有，对齐命名）

**B6. 缺失分量兜底统一**（`specificityRanking.js:87` vs `:162`）

两处统一为同一个 `scoreComponents(components, weights, { fallback })`
辅助函数，`fallback` 由调用点显式传入，不再一处 50 一处 0。

### W1 验收

```bash
pytest tests/benchmark -q                       # B1 全绿
pytest tests/ -q                                # 既有测试不回归
grep -rn "= 50.0" primer3/web/services/design_service.py   # 应无特异性兜底 50
```

**断言**：
1. `not_screened` 候选 **100% 不出现**在 `pass` 分组
2. `PrimerDesignPage.test.jsx:124-132` 的原用例（3 脱靶产物）现在必须断言 `fail`
   —— **这是 W1 最关键的一条**，它把当前被固化的错误行为翻正
3. B1 上脱靶判定的 recall / precision 有具体数字，写入 `baselines.json`

### W1 回滚

P0 改动全部集中在 `design_service.py` 与 `specificityRanking.js`，无 schema 变更、无数据迁移，
`git revert` 即可完整回滚，风险低。

---

## W2–W3 · P1 特异性引擎修复

| # | 文件:行号 | 改动 | 约束 |
|---|---|---|---|
| 1 | `bowtie_service.py:559` | `-a --best --strata -v N` → `-a --best -v N`，新增分层统计 `hit_count_by_mismatch` | 必须先过 H3.1 内存压测 |
| 2 | `bowtie_service.py:588` | 默认 `max_mismatches` 2 → 3 | — |
| 3 | `blast_service.py:606` | 默认 0 → 2，并新增独立 `max_gaps=1` | — |
| 4 | `schemas/design.py:60` | `specificity_max_mismatches` 默认 0 → 2 | H1.1（默认值放宽属兼容） |
| 5 | `schemas/specificity.py:33` | `max_hsps` 默认 1 → 3 | — |
| 6 | `blast_service.py:604` | `max_amplicon_length` 默认 5000 → 2000 | H5.4（可被用户覆盖） |
| 7 | `bowtie_service.py:522` | 增加 `max_amplicon_length=2000`；配对边界统一为 `rp >= left.end` | — |
| 8 | `blast_service.py:567-601` | `right` 排序改用 `start` 上界二分，不再依赖 `end` 对 `start` 单调 | — |

### 去 `--strata` 的前置压测（**H3.1，不可跳过**）

```bash
# 在 hg38 上量一遍 hit 量级，再决定是否先上 k-mer 预筛
bowtie -f -a --best -v 3 -p 8 -S hg38 primers.fasta | wc -l
/usr/bin/time -v python -m primer3.web.services.bowtie_service  # 观测峰值 RSS
```

若峰值 > 2 GB，**先做 W2-A 再继续**：

**W2-A（可选，视压测结果启用）· k-mer 预筛**
先用纯 Python 在 `bowtie_service` 里做 k-mer 预筛，剔除明显不可能的位点，再交给
Bowtie 精算。仓库里已没有 Rust 实现（`crates/` 已整体删除），不要为了这一步重新引入
Rust —— 在拿到 B1 的实测收益前不做加速（详见 `remaining-gaps.md`）。

### W2–W3 验收

```bash
pytest tests/benchmark/test_b1_offtarget.py -q    # recall 不低于 W1 基线
pytest tests/test_bowtie_service.py tests/test_blast_service.py -q
```

新增用例（H6.2：先红后绿）：
- 注入「1 个 0 错配 + 3 个 2 错配」的 fake SAM，断言 `off_target_amplicon_count == 3`（当前为 0）
- 断言串联重复区的第二个结合位点被报出（当前 `max_hsps=1` 会丢）

---

## W3–W5（并行）· P2 坐标注释 + chemistry

| # | 文件:行号 | 改动 |
|---|---|---|
| 1 | `genome/promoter.py:60-62, 81, 103` | 钳制后回写 `actual_upstream`，靶区基于实际值；返回 `truncated` 标志 |
| 2 | `genome/gff_parser.py:83` | `feature_id` 改为 `gene_id:transcript_id:type:start-end` |
| 3 | `services/genome_service.py:690-693` | 命中不唯一时按「首个 mRNA，优先 MANE / 最长 CDS」规则选择，与 `docs/bowtie-primer-specificity.md:59` 一致，并回传 `transcript_id` |
| 4 | `PrimerDesignPage.jsx:557-563` | 删除前端的 source 启发式，坐标转换只在解析层做一次 |
| 5 | `genome/fasta_stream.py:91-92, 132` | 重名 entry 索引时报错（不再静默覆盖） |
| 6 | `genome/fasta_stream.py:117-119` | 校验各行 `line_width` 一致，不一致退化为 `_read_sequence_unwrapped` |
| 7 | `genome/fasta_stream.py:236-237` | 保留大小写，新增 `soft_masked` 开关以启用 Primer3 lowercase masking |
| 8 | `genome/gff_parser.py:49, 93, 119` | `strand in "+-"` → `strand in ("+", "-")` |
| 9 | `genome/fasta_stream.py:208-211` | 公开 API `read_sequence_region` 越界抛错，内部调用才钳制 |
| 10 | `services/thermo_service.py:20` | `dntp_conc: 0.6 → 0.25`（**H2.1 破坏性变更**） |
| 11 | `repositories/preset_repository.py` | 6 个 preset 的 `global_args` 补齐 chemistry 四项；补 promoter preset |
| 12 | `services/thermo_service.py:38-43` | 二级结构 ΔG 按类型分档 −2 / −5 / −10，返回 `severity` 字段 |
| 13 | `services/thermo_service.py:37` | `max_tm_difference_c` 的 `high` 边界 5 → 10（文献：>10 °C 应避免） |
| 14 | 新增 | 引物-产物 Tm 差 > 29 °C 告警 |

> 第 10 项单独成一个 PR，不与其他改动混合（H2.1）。

---

## W4–W6 · P1+ ΔG 判据替换（收益最大，风险也最大）

### 新增模块 `primer3/web/thermo/hybridization.py`

```python
"""3' 端结合风险判据。

依据：
  - Rychlik (2007) OLIGO 7 §3.5/§3.7：PE = ΔG + 距 3' 端距离 + 错配距 3' 端距离 + 长度；
    3' 端 pentamer ΔG 直接作为 specificity 指标。
  - MFEprimer-3.0 (NAR 2019)：k-mer 内允许错配，但 3' 端第一个碱基除外。
  - BMC Genomics 2012;12:170：3' 端最后 5 残基 ΔG < -9 kcal/mol → 判为非特异（测序验证）。
"""

THREE_PRIME_SEED_LEN = 9        # MFEprimer-3.1 --misEnd 9
PENTAMER_LEN = 5                # Rychlik / BMC Genomics
DG_EXTEND_THRESHOLD = -9.0      # kcal/mol，可配置；未经本项目 B3 校准前不得宣称"已校准"


def longest_three_prime_match(primer: str, target: str) -> int:
    """从 3' 末端往回数，最长连续匹配碱基数（含 3' 端首位）。"""
    n = min(len(primer), len(target))
    count = 0
    for i in range(1, n + 1):
        if primer[-i].upper() != target[-i].upper():
            break
        count += 1
    return count


def binding_risk(primer: str, target: str, *, runner) -> dict:
    """判定单个结合位点是否具备延伸能力。"""
    tp_match = longest_three_prime_match(primer, target)

    # H5.1：3' 端第一个碱基必须完全匹配，否则不可能延伸
    if tp_match == 0:
        return {"extendable": False, "reason": "three_prime_terminal_mismatch",
                "three_prime_match_len": 0, "pentamer_dg": None}

    pentamer_dg = runner.calc_hybridization_dg(
        primer[-PENTAMER_LEN:], target[-PENTAMER_LEN:]
    ) if tp_match >= PENTAMER_LEN else None

    extendable = tp_match >= PENTAMER_LEN and (
        pentamer_dg is not None and pentamer_dg <= DG_EXTEND_THRESHOLD
    )

    return {
        "three_prime_match_len": tp_match,
        "three_prime_seed_len": THREE_PRIME_SEED_LEN,
        "pentamer_dg_kcal_per_mol": pentamer_dg,
        "dg_threshold_kcal_per_mol": DG_EXTEND_THRESHOLD,
        "extendable": extendable,
        "calibrated": False,       # H5.5：B3 数据到位前恒为 False
    }
```

### 接入方式

- **Bowtie/BLAST 不变**，仍负责位点搜索（快、可全基因组）
- 每个 hit 走一次 `binding_risk()`，只在 `three_prime_seed_length` 窗口内（9 nt）计算 ΔG
  —— 不是全长引物，开销可控
- 单引物打分 `bowtie_service.py:34` 的 `100/80/55/25` **保留为搜索层输出**（H1.1），
  新增 `risk_score` 字段承载 ΔG 判据结果
- 配对层：`will_amplify = left.extendable and right.extendable and 产物长度 ≤ max_amplicon`

### 阈值标定流程（H5.5）

```text
初值 -9.0（BMC Genomics 2012）
  → B1 合成集网格搜索（-7 ~ -11，步长 0.5）
  → B2 公开集验证
  → B3 湿实验数据回归（到位后才把 calibrated 置 True）
```

### 验收

- B1 上 `will_amplify` 判定的 F1 相对 W3 基线有提升（数值写入 `baselines.json`）
- **5′ 端错配组不得误判为脱靶**、**3′ 端首位错配组必须判为不可延伸**（H5.1 硬断言）
- 输出中 `calibrated: false` 存在，UI 需据此显示"未经实验校准"

---

# 第四部分 · UI 施工包（判读透明化 + 动效优化）

## 4.1 现状盘点（已逐项核实，非推测）

**好消息**：`src/shared/styles/theme.css` 已经实现了一套完整的 Ant Design 风格动效系统：

| 基建 | 位置 | 实际使用情况 |
|---|---|---|
| 令牌 `--ant-motion-ease-out` / `-ease-in-out` / `-duration-mid:200ms` / `-duration-slow:300ms` | `theme.css:37-40` | **0 处使用** |
| `.ui-motion-enter`（淡入 + 上移 4px） | `theme.css:314-320` | **仅 1 处**（`PrimerPositionMap.jsx`） |
| `.progress-track` / `.progress-fill`（渐变 + 条纹流动）/ `--indeterminate` | `theme.css:331-388` | **仅 1 处**（`ProgressBar.jsx`） |
| `.skeleton`（shimmer 骨架屏） | `theme.css:391-414` | **仅 1 处**（`LoadingShell.jsx`） |
| `@media (prefers-reduced-motion: reduce)` 全局降级 | `theme.css:574-581` | 已生效，覆盖所有 CSS 动画 |

**问题不是"没有动效"，而是"基建建好了没接上"**。额外发现两处反模式：

- `QualityReviewPage.jsx:140` 与 `Sidebar.jsx:16` 用 `transition-all` 做宽度动画
  → 会过渡所有属性，应改 `transition-[width]`
- 13 个文件共 **25 处 `animate-spin`**，其中长耗时的全基因组 Bowtie/BLAST 扫描
  也只有旋转图标，没有进度反馈 —— 而后端 SSE 明明在推送进度

## 4.2 动效为什么属于准确率方案（不是锦上添花）

方案 P0 会让候选列表**异步重排**：设计先同步返回候选，特异性扫描作为后台任务，
结果到达后前端合并并重新排序（`specificityRanking.js:142-143`）。

**没有布局动画的后果**：用户正盯着 #1 号卡片，后台任务一返回，卡片瞬移到 #5。
用户无法理解发生了什么，只会觉得"这个排序不可靠" ——
而准确率工作的全部目的就是让用户选对引物。**判得再准，用户不信就等于没准。**

所以 FLIP 重排动画在这个项目里是**功能需求，不是视觉修饰**。

## 4.3 动效令牌统一（S7.1：不引入动画库）

在 `theme.css` 的 `@theme inline` 中把已有令牌暴露给 Tailwind：

```css
@theme inline {
  --animate-ui-enter: ui-motion-enter var(--ant-motion-duration-mid) var(--ant-motion-ease-out) both;
  --animate-ui-shimmer: skeleton-shimmer 1.6s ease-in-out infinite;
  --animate-ui-stripes: progress-stripes 1.2s linear infinite;
}
```

组件侧一律用令牌，禁止硬编码 `duration-200` 之类：

```diff
- <div className="transition-all duration-200 ...">
+ <div className="transition-[width]" style={{ transitionDuration: "var(--ant-motion-duration-mid)" }}>
```

## 4.4 具体动效清单

### A1 · 候选列表重排 FLIP 动画（核心，优先级最高）

`frontend/src/shared/hooks/useFlipList.js`（新建）：

```js
import { useLayoutEffect, useRef } from "react"

const EASE = "cubic-bezier(0.215, 0.61, 0.355, 1)"   // --ant-motion-ease-out
const DURATION = 260

export function useFlipList(keys) {
  const nodes = useRef(new Map())
  const prev = useRef(null)

  useLayoutEffect(() => {
    const next = new Map()
    nodes.current.forEach((el, key) => {
      if (el) next.set(key, el.getBoundingClientRect())
    })

    if (prev.current && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      nodes.current.forEach((el, key) => {
        const a = prev.current.get(key)
        const b = next.get(key)
        if (!el || !a || !b) return
        const dx = a.left - b.left
        const dy = a.top - b.top
        if (Math.abs(dx) < 1 && Math.abs(dy) < 1) return
        el.animate(
          [{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "translate(0, 0)" }],
          { duration: DURATION, easing: EASE }
        )
      })
    }
    prev.current = next
  }, [keys])

  return (key) => (el) => {
    if (el) nodes.current.set(key, el)
    else nodes.current.delete(key)
  }
}
```

`ResultsPanel.jsx` 接入（卡片以 `pair_id` 为 key）：

```jsx
const setFlipRef = useFlipList(pairs.map((p) => p.pair_id).join("|"))

{pairs.map((pair) => (
  <div key={pair.pair_id} ref={setFlipRef(pair.pair_id)}>
    <PairCard pair={pair} />
  </div>
))}
```

**只动 `transform`，不动 `top/left`** —— 这是 H3.3（单帧 ≤16 ms）能达标的前提。

### A2 · 状态迁移过渡（`not_screened` 语义可视化）

新增状态要有可辨识的视觉迁移，否则用户注意不到它降级了：

```css
/* theme.css */
.validation-badge {
  transition:
    background-color var(--ant-motion-duration-mid) var(--ant-motion-ease-out),
    border-color var(--ant-motion-duration-mid) var(--ant-motion-ease-out),
    color var(--ant-motion-duration-mid) var(--ant-motion-ease-out);
}
.validation-badge[data-status="not_screened"] {
  /* 灰标 + 虚线边框，与 pass/warning/fail 三态明确区分 */
  border-style: dashed;
}
```

`not_screened` 卡片在排序中**置底**，并带一次 `.ui-motion-enter` 淡入，
让用户看到它是"新出现的状态"而非"消失的卡片"。

### A3 · 长任务进度：把 spin 换成已有的进度条基建

| 位置 | 现状 | 改为 |
|---|---|---|
| 全基因组特异性扫描（Bowtie/BLAST 后台任务） | `animate-spin` | `<ProgressBar>`（已有基建），接 `useJobEvents` 的 SSE 进度 |
| 批量设计 `BatchPage.jsx` | `animate-spin` | `<ProgressBar indeterminate>` |
| 基因组索引构建 `GenomeWorkspace.jsx` | `animate-spin` | `<ProgressBar>` + 阶段文案 |

保留 spin 的场景：按钮内联加载、耗时 < 500 ms 的操作。

### A4 · 首次加载骨架屏

结果面板首屏用 `.skeleton`（已有基建），而非整页 spin。
区块高度需与真实内容一致，避免骨架消失时布局跳动。

### A5 · 清除两处 `transition-all`

```diff
# QualityReviewPage.jsx:140
- className={cn("h-full rounded-full transition-all", c.bar)}
+ className={cn("h-full rounded-full transition-[width,background-color]", c.bar)}
# Sidebar.jsx:16
- "flex h-full flex-col ... transition-all"
+ "flex h-full flex-col ... transition-[width]"
```

### A6 · 无障碍与降级（H6.4）

`theme.css:574-581` 的全局 `prefers-reduced-motion` 已覆盖所有 **CSS** 动画。
新增的 **JS** 动画（A1 的 `el.animate`）不受 CSS 媒体查询约束，
因此 `useFlipList` 内必须显式判断（代码里已含 `matchMedia` 检查）。

测试断言：

```js
it("disables FLIP when reduced motion is preferred", () => {
  window.matchMedia = vi.fn().mockImplementation((q) => ({
    matches: q.includes("prefers-reduced-motion"),
    addEventListener: vi.fn(), removeEventListener: vi.fn(),
  }))
  // ... 重排后断言 el.animate 未被调用
})
```

## 4.5 动效性能预算

| 项 | 预算 | 约束来源 |
|---|---|---|
| 单帧耗时 | ≤ 16 ms | H3.3 |
| 可动画属性 | 仅 `transform` / `opacity` / `width`（进度条） | 禁止动画 `top/left/height/margin` |
| 动画时长 | 交互反馈 ≤ 200 ms；重排 ≤ 300 ms；**禁止超过 400 ms** | Ant Design 动效规范 |
| Bundle 增量 | ≤ 15 KB gzip | H3.4 |
| 并发动画数 | 卡片重排 ≤ 50 个元素 | 超出改为只动画可视区（已用 `@tanstack/react-virtual`） |

## 4.6 判读透明化（非动效部分，与动效同批交付）

| # | 位置 | 改动 |
|---|---|---|
| 1 | `ResultsPanel.jsx:795` | 增加排序依据选择器：加权分 / Primer3 penalty；并在列表头标明当前依据 |
| 2 | `ResultsPanel.jsx:551` | penalty 与 validation_score 已并列显示（**已核实现状，无需新增**），补充各自的 tooltip 说明含义 |
| 3 | `QualityReviewPage.jsx:49-54` | 改用后端下发的 `severity` 字段着色，不再按 ΔG 自行判断 |
| 4 | `QualityReviewPage.jsx:726-728` | 删除 `rec.includes("可")` 的子串判级（会把"不可用于…"染成温和色） |
| 5 | `ResultsPanel.jsx:64-72` | 删除末端稳定性的负值 fallback，缺值显示灰色 `—` |
| 6 | `QualityReviewPage.jsx:608-610` | `tm_diff == null` → 灰色 `—`，不再落入红色分支 |
| 7 | `QualityReviewPage.jsx:657` | GC 统一 `toFixed(1)` |
| 8 | `PrimerDesignPage.jsx:221` | 默认值改从 `GET /api/v1/presets` 拉取，删除硬编码 |
| 9 | `specificityRanking.js:1-37` | 权重改由后端随响应下发，前端不再硬编码（S7.3） |

> 第 2 项经核实已部分实现：卡片上已有 `penalty` 与 `designScore` /
> `validationScore` 徽标。剩余缺口是**排序依据不可切换、徽标含义无解释**，
> 不是"没显示"。修正此前诊断文档 P3-22 的表述。

---

# 第五部分 · 发布、灰度与回滚

## 发布节奏

| 批次 | 内容 | 性质 |
|---|---|---|
| R1（W1 末） | B1 基准集 + P0 止血 | **建议尽快发**。修复的是"误导用户"，越早越好 |
| R2（W3 末） | P1 引擎修复 + P2 坐标注释 | 功能增强 |
| R3（W5 末） | chemistry 变更（dNTP 0.6→0.25） | **破坏性变更，单独发**，提供 `PRIMER_LEGACY_DNTP=1` |
| R4（W6 末） | ΔG 判据 | 标注"实验性"，输出 `calibrated: false` |
| R5（W7 末） | UI 施工包（判读 + 动效） | 体验改进 |

## 回滚预案

| 批次 | 回滚方式 | 数据影响 |
|---|---|---|
| R1/R2/R5 | `git revert`，无 schema 变更 | 无 |
| R3 | `PRIMER_LEGACY_DNTP=1`，或回滚该 PR | 已算出的历史 Tm 不会自动重算，需在 release notes 说明 |
| R4 | 特性开关 `PRIMER_DG_CRITERION=0` 回退到错配计数 | 无 |

## 验收总表（发布前逐条打勾）

```
[ ] tests/benchmark 全绿，baselines.json 各项不低于基线
[ ] B1 上：not_screened 100% 不出现在 pass 分组
[ ] B1 上：3 脱靶产物的原 pass 用例现在为 fail
[ ] B1 上：3' 端首位错配 100% 判为不可延伸（H5.1）
[ ] B1 上：5' 端错配不误判为脱靶
[ ] hg38 全基因组扫描内存峰值 ≤ 2 GB（H3.1）
[ ] POST /api/v1/design P95 ≤ 3 s（H3.2）
[ ] 旧 job JSON 能被新版本读出并归一为 not_screened（H1.2）
[ ] 前端 bundle 增量 ≤ 15 KB gzip（H3.4）
[ ] FLIP 动画在 prefers-reduced-motion 下降级生效（H6.4）
[ ] specificityRanking.js 有独立单测，覆盖错位/缺失/缺分量三分支（H6.3）
[ ] CHANGELOG 已注明 dNTP 行为变更（H2.1）
[ ] 所有排序权重在输出中标注为启发式，未宣称"已校准"（H5.5）
[ ] README 的"筛选证据，非实验成功率承诺"表述未被弱化（H5.3）
```

## 2026-08-30 验收执行状态

上表保留为发布前门禁模板；本次实现与验证的最终归档如下。除明确列出的 hg38 门禁外，其余项目均已有可复跑测试、构建或文档证据：

| 门禁 | 状态 | 已归档证据 |
|---|---|---|
| B1 基准、`not_screened` 不进入 `pass`、脱靶/3′/5′边界 | 已通过 | `tests/benchmark` **4 passed**；`tests/test_design_p0_validation.py`、`tests/test_analysis_revision.py` 与全后端 **392 passed, 34 deselected**。 |
| H1.2 旧 job JSON 归一化与历史兼容 | 已通过 | 历史压缩/兼容回归和 API contract 测试随全套后端回归通过；验证记录见 `docs/optimization/w8-verification.md`。 |
| H3.1 hg38 全基因组搜索峰值 ≤ 2 GiB | 未以 B73 替代 | 本次按用户范围完成 B73、无 Docker 搜索测量（约 **1.676 GiB**），但其不能改写 hg38 正式门禁。 |
| H3.2 API P95 ≤ 3 s | 已通过（本机轻量模板） | 20 次 loopback 采样 P95 **177.99 ms**；不外推为 hg38 扫描性能。 |
| H3.4 前端 gzip bundle 增量 ≤ 15 KiB | 已通过 | 相对 v3.4.9 增量 **10.92 KiB**。 |
| H6.3 排名缺失/错位分支与 H6.4 reduced motion | 已通过 | `specificityRanking.test.js` 与 `useFlipList.test.jsx` 随前端 **18 files / 74 tests passed** 通过。 |
| H2.1、H5.5、H5.3 | 已通过 | CHANGELOG 记录 dNTP 行为；风险输出显式 `calibrated: false`；README 保留“screening evidence, not a claim of experimental PCR success”。 |
| Bowtie B73 首次索引可靠性与提速 | 已通过基础验证 | 目录锁、timeout、线程配置共 **28 passed**；`PRIMER_BOWTIE_BUILD_THREADS=4` 仅对单个新建/rebuild builder 生效，详见 W8。 |

Docker 已按用户指定验收范围排除。

---

## 附：本方案明确不做的事

- **不重写 Primer3 引擎** —— 领域金标准，自己做不会更准
- **不引入机器学习模型** —— B3 数据量 < 500 对之前，可解释的物理化学判据优于黑盒
- **不引入动画库** —— `theme.css` 已有完整基建，接上即可（S7.1）
- **不做多用户/鉴权** —— 与准确率无关，会放大改动面（H4.1）
- **不改已核验正确的部分** —— BLAST `-task blastn-short -word_size 7 -dust no`、
  Bowtie 反向链方向、10 KB 阈值边界、outfmt6 `qseq` 坐标方向（详见诊断文档"已核验为正确"一节）
