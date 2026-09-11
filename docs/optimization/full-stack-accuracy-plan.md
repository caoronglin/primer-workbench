# Primer 工作台「准确率」全栈优化方案

> 适用版本：v3.6.0
> 目标：把「引物设计准确率」从**未定义、未度量**的状态，变成**可量化、可回归、可持续提升**的工程指标。
> 本文所有结论均标注了 `文件:行号` 证据，可逐条核验。

---

## 0. 结论先行

排查了 15k 行后端 Python、12.9k 行前端 JSX、1.7k 行 Rust，准确率问题的根因不是"某一层算错了"，而是三个系统性问题：

### 根因 A：准确率没有被度量，所以任何"优化"都无法证明有效

全项目唯一的 accuracy 测试是 `tests/test_public_dataset_accuracy.py` —— 它做的是
**Cython 绑定 vs `primer3_core` 子进程的输出一致性比对**，只跑 3 个 Primer3 自带示例输入
（`primer1_input` / `primer_gc_end_input` / `primer_internal_input`）。

它验证的是"两个引擎算得一样"，**不是"算得对"**。整个仓库没有任何生物学 ground truth：
没有已知会脱靶的阴性样本，没有经过湿实验验证的阳性引物对，没有 Tm 实测对照值。
在这种状态下改任何打分常数，都只能靠肉眼感觉，无法判断改好还是改坏。

**这是所有其他问题的放大器，必须最先解决。**

### 根因 B：失败被静默美化成"中等可信"

无证据 ≠ 无风险。但当前代码把"没跑 / 跑失败 / 没结果"统一赋 50 分（`design_service.py:397`
`specificity_score = 50.0`；`design_service.py:154-161` 的 `unclassified → 50.0`；
前端 `specificityRanking.js:73` `return 50`），50 分参与加权后仍可判 `pass`。

后果：`PrimerDesignPage.test.jsx:124-132` 固化了这个行为 —— 一个在基因组上有
**3 个 left 结合位点、3 个扩增产物、`specific: false`** 的引物对，其余分量满分，
总分 88 ≥ 70 → `validation_status = "pass"`，UI 上是绿色徽标。

**这类问题比算错更危险：算错会报错，静默通过会让用户拿着坏引物去做实验。**

### 根因 C：打分权重是拍脑袋的启发式，前后端双份维护，无校准依据

同一套权重抄了两遍：`design_service.py:423-442`（后端）和 `specificityRanking.js:1-37`（前端）。
Bowtie 的 `100/80/55/25` 常数硬编码在 `bowtie_service.py:34`。
`docs/bowtie-primer-specificity.md:32` 自己也承认这是"排序启发式，不是概率校准"。
没有任何一条证据表明这些数字与真实 PCR 脱靶风险相关。

---

## 1. 现状体检：可验证的缺陷清单

按"对准确率的影响 × 触发频率"排序。每条都给了代码位置。

### P0 — 会导致用户拿到坏引物且毫不知情

| # | 问题 | 证据 | 后果 |
|---|---|---|---|
| 1 | **无特异性证据 = 50 分 = 可判 pass** | `design_service.py:397` / `:154-161`；`specificityRanking.js:73` | 索引缺失、超时、未产出结果时，候选仍排前位并标绿 |
| 2 | **BLAST 默认 0 错配预算** | `blast_service.py:606` `max_mismatches=0`；`schemas/design.py:60` `specificity_max_mismatches=0`；`:478` 过滤条件 | BLAST 退化为精确 k-mer 搜索，1–2 错配的真实脱靶**零召回** |
| 3 | **Bowtie `--strata` 隐藏次优错配层** | `bowtie_service.py:559` `-a --best --strata -v 3`；`:415-416` | 1 个 0 错配在靶 + 50 个 2 错配旁系 → 只报前者，`off_target_amplicon_count=0`、score=100 |
| 4 | **BLAST 与 Bowtie 报告的键不一致** | `blast_service.py:702` 写位置索引 `pair_index`；`bowtie_service.py:647-651` 写 `pair_id`；前端 `specificityRanking.js:120-122` | 候选池经 `_rank_pairs` + `_prioritize_diverse_candidates` 二次重排后位置序 ≠ `pair_id`，**脱靶证据可能挂到错误的引物对上** |
| 5 | **特异性权重仅 0.07–0.08，无否决权** | `design_service.py:429/442`；`specificityRanking.js:23` | 见根因 B 的实测用例：3 脱靶产物仍 88 分 pass |
| 6 | **双引擎合并时 BLAST 静默覆盖 Bowtie** | `specificityRanking.js:154-155` `if (hasBlast) ... else if (hasBowtie)` | Bowtie 判 on-target、BLAST 判 off-target 时，Bowtie 的靶位点证据整条丢弃，冲突不记录 |

### P1 — 系统性降低脱靶召回

| # | 问题 | 证据 | 后果 |
|---|---|---|---|
| 7 | 两引擎错配预算口径相反 | Bowtie 默认 `-v 2`（`bowtie_service.py:588`），BLAST 默认 0 | 用户以为在跑 2 错配扫描，BLAST 侧实际是 0 错配 |
| 8 | `max_hsps=1` 丢弃同一 subject 的第二个结合位点 | `schemas/specificity.py:33`；`blast_service.py:661-662` | 串联重复/片段复制区漏判真实扩增产物 |
| 9 | `site_limit` 满 100 即截断，Bowtie 侧无 `truncated` 标志 | `bowtie_service.py:370` / `:539`；报告字段 `:652-674` 无该键 | `off_target_amplicon_count` 只是下界，用户不知被截断 |
| 10 | Bowtie 无产物长度上界 | `bowtie_service.py:522` 只判 `right.start <= left.end`，无 `max_amplicon` | 整条染色体的 N×M 组合都算"产物"，`amplicon_count` 被伪产物污染 |
| 11 | 配对边界三处实现不一致 | `bowtie_service.py:522` 要求 `rp > left.end`；`specificity_service.py:257` 允许 `rp >= lp+len` | 首尾相接的最小产物在 Bowtie/BLAST 被漏判 |
| 12 | **判据本质：错配计数 ≠ 扩增风险** | `bowtie_service.py:34` `100/80/55/25`；`:419-420` 3′ 错配固定 -10 | 真实扩增取决于 3′ 端连续匹配长度与杂交 ΔG，错配数相同但位置不同的两个位点风险可差一个数量级 |

### P2 — 坐标、注释与热力学参数

| # | 问题 | 证据 | 后果 |
|---|---|---|---|
| 13 | **promoter 边界钳制后仍用原始 `upstream_bp` 定位靶区** | `promoter.py:60-62` 钳制 `p_start`；`:81` 仍返回 `upstream_bp=upstream`；`:103` `target_start = max(0, region.upstream_bp - 50)` | +链基因 `cds_start=500, upstream=2000` → 区域钳到 1，TSS 实际偏移 499，靶区却写在 1950，**产物不含 TSS 且无任何警告** |
| 14 | GTF `feature_id` 取 `gene_id`，同基因多特征重名 | `gff_parser.py:83`；`genome_service.py:690-693` 取首个匹配 | 命中通常是 gene 行（含 UTR、内含子）；负链基因用 `gene_end` 当 TSS，promoter 偏移整个 3′UTR 长度 |
| 15 | **BED 坐标被转换两次**（后端 +1，前端再判一次） | 后端 `gff_parser.py:111-112` 已转 1-based；前端 `PrimerDesignPage.jsx:557-563` 对 bed 判 `oneBased=false` 再减一次 | BED 特征整体右移 1 bp、长度少 1 bp |
| 16 | FASTA 索引重名静默覆盖 | `fasta_stream.py:91-92` / `:132` | 拼接 FASTA 中重名染色体只留最后一段，坐标全错且不报错 |
| 17 | `line_width` 只取首行 | `fasta_stream.py:117-119` | 行宽不均的记录会让 `:228-229` 的字节算式错位，读出错误碱基 |
| 18 | 序列强制 `upper()`，软屏蔽丢失 | `fasta_stream.py:236-237` | repeat masking 被抹平，**Primer3 lowercase masking 无法启用**，重复区引物特异性被系统性高估 |
| 19 | `strand` 空串判定 | `gff_parser.py:49/93/119` `strand if strand in "+-"`（空串 `"" in "+-"` 为真） | 空 strand 被当真值，后续 `== "-"` 判否 → **负链基因按正链处理** |
| 20 | `read_sequence` 静默钳制 | `fasta_stream.py:208-211` | 越界只表现为"少 1 bp"或空串，缺陷静默传播到设计结果 |
| 21 | chemistry 参数不在任何 preset 里 | `preset_repository.py:27-38` 等 6 个 preset 的 `global_args` 均不含 salt/dntp | 实际依赖 Primer3 默认 `PRIMER_DNTP_CONC=0.6`（`primer3_params.json:886-917`），高于常用 0.2 mM each，且用户无从知晓 |

### P3 — 前端判读误导

| # | 问题 | 证据 | 后果 |
|---|---|---|---|
| 22 | 前端二次加权排序**覆盖** Primer3 热力学最优 | `specificityRanking.js:142-143`；后端 `design_service.py:513-532` 按 `validation_score` 排 | 卡片 `#1` 是加权分第一名，不是 Primer3 最优；用户只看序号会选错 |
| 23 | 缺失分量兜底不一致（50 vs 0） | `specificityRanking.js:87` 兜底 50；`:162` 无兜底 → `clamp(undefined)` → 0 | 同一引物对在单/双引擎路径下分数差数十分，排序不自洽 |
| 24 | 质量判读口径不一致：后端按结构 Tm，前端按 ΔG 着色 | `thermo_service.py:80-90`（Tm 47/42）；`QualityReviewPage.jsx:49-54`（ΔG -3/-6） | 后端标 `high` 的发夹（Tm>47°C 但 ΔG 仅 -2.5）在 UI 显示绿色 |
| 25 | 建议文案按子串判级 | `QualityReviewPage.jsx:726-728` `rec.includes("可")` → 琥珀色 | 「**不可**用于…」被染成温和的"建议"色 |
| 26 | 末端稳定性符号 fallback 歧义 | `ResultsPanel.jsx:64-72` 优先读正值字段但 fallback 到负值，`:68` 硬编码 `+` 前缀 | 同一指标可显示 `-6.50` 或 `+6.50`，与 7/9 阈值无法对读 |
| 27 | 前端硬编码默认与后端 preset 不一致 | `PrimerDesignPage.jsx:221` `tm 56-60-64 / gc 30-70 / 80-400`；`preset_repository.py:27-38` `18-20-24 / 57-63 / 35-65 / 70-220` | 同一任务在两处看到不同参数 |
| 28 | `tm_diff == null` 落入 `else` 染红；GC 未取整 | `QualityReviewPage.jsx:608-610` / `:657` | 「无数据」显示成失败色；GC 可能输出 `43.75000000000001%` |

### 已核验为正确、不要动的（避免过度修改）

- BLAST 引擎选择 `-task blastn-short -word_size 7 -dust no`（`blast_service.py:656-660`）—— 正确避开了 megablast / word_size 11 / DUST 屏蔽短序列三个陷阱。
- Bowtie 反向链比对方向（`bowtie_service.py:380` 对 `-` 链做 `reverse_complement(ref)` 后再判 3′ 端）—— 正确。
- BLAST outfmt6 的 `qseq` 恒为 query 5′→3′ 方向，故 `query_position` 索引到 `qlen-1` 确实是引物 3′ 端 —— **正确**，勿"修复"。
- 10 KB 产物阈值边界（`bowtie_service.py:524-525`，`≤10000` 用 ÷2）—— 自洽，且 `test_bowtie_service.py:45-62` 双向锁定。
- 跨染色体分组配对、失败时抛错不静默、前端无自建 Tm 算法、产物大小含引物本身 —— 均正确。

### 关于 Rust 层

`crates/primer-core`（约 1.9k 行，含 `fasta.rs` / `kmer.rs` / `orf.rs` / `seq.rs`）**目前仍不在准确率链路上**：
除 `services/methylation_service.py` 的 CpG 滚动 GC 预筛外，`primer3/**/*.py` 没有其它 import。
它通过 `primer-py` (PyO3) 提供可选加速，未安装时透明回退。

> **2026-09-11 更新**：本节原文写于这些模块**从未声明为 `mod`、因而不参与编译**的时期，
> 文中对该代码现状的一切描述（行数、可用能力、`kmer_counts` 是否可用）都已过时。
> 模块现已接入，并在接入过程中暴露并修复了 6 个真实缺陷（含 FASTA 静默读错碱基、
> k-mer 反向链键错误、`gc_sliding` 丢尾窗与坐标漂移）。
> 当前状态、契约与剩余工作见 [`rust-acceleration.md`](rust-acceleration.md)。

这既是现状也是机会 —— 见 §3.5。

---

## 2. 第一优先：先立标尺（没有基准的优化等于瞎改）

### 2.1 定义四层指标

| 层级 | 指标 | 定义 | 当前值 |
|---|---|---|---|
| L1 设计 | 约束满足率 | 返回候选满足全部硬约束的比例 | 未测 |
| L1 设计 | 设计成功率 | 给定模板能产出 ≥1 候选的比例 | 未测 |
| L2 热力学 | Tm 平均绝对误差 | vs 标准参考值（`tests/thermo_standard_values.json`，已有基础） | 未测 |
| L2 热力学 | 结构风险判对率 | hairpin/dimer 分级 vs `ntthal` 金标准 | 未测 |
| L3 特异性 | **脱靶召回率** | 已知脱靶位点中被检出的比例 | 未测 ← 最大漏洞 |
| L3 特异性 | 脱靶精确率 | 报出的脱靶中真实可扩增的比例 | 未测 |
| L4 端到端 | 湿实验一次成功率 | 实际 PCR 出单一明亮条带的比例 | 完全未测 |

### 2.2 建设三级 benchmark 集

**B1 · 合成对照（1 周，可完全自动化，立即建）**

构造已知答案的基因组：取一段 10 kb 真实序列作主模板，人工植入
① 0/1/2/3 错配位点各若干（均匀分布 + 集中在 3′ 端 5 nt 内）
② 含 1–3 bp indel 的旁系位点
③ 串联重复区（同一 subject 双结合位点）
④ 跨染色体的单向引物位点（应判为不扩增）
每个位点标注 `ground_truth: will_amplify | will_not_amplify`。

这是唯一能在 CI 里跑、能精确算召回率/精确率的集合。**先建它，再用它驱动 P0/P1 的每一个修改。**

**B2 · 公开数据集（2–3 周）**

- **RTPrimerDB** — 经实验验证的 qPCR 引物对（阳性集）
- **Primer3 自带 example/test 输入**（`tests/input_files/` 已有部分）
- **MFEprimer / Primer-BLAST 论文中的脱靶案例**（阴性集）
- 人类基因组重复序列区（如 Alu、LINE）设计引物 → 应被判高脱靶风险

**B3 · 湿实验回流（长期，最重要）**

在导出结果中加一个可选的「实验反馈」字段：条带数、是否有非特异带、Ct 值、退火温度。
累积 100 对以上后，即可做真正的模型校准。**没有 B3，所有打分都只是启发式。**

### 2.3 建立回归门禁

```
tests/benchmark/
  conftest.py              # 加载 B1/B2 数据集
  metrics.py               # recall/precision/MAE 计算
  test_b1_offtarget.py     # 断言召回率 ≥ 基线，下降即 fail
  test_b2_public.py
  baselines.json           # 每次提升后人工 review 再更新
```

CI 规则：指标低于 `baselines.json` → 直接 fail，不允许"差不多"。

---

## 3. 优化方案

### 3.1 P0 止血：让"不知道"显示为"不知道"（预计 1 周，风险极低）

**3.1.1 引入三态，消灭 50 分默认值**

```python
# design_service.py
SPECIFICITY_UNKNOWN = None          # 不再用 50.0

# _multi_factor_validation 中：
if specificity_score is None:
    components["specificity"] = None
    # 权重按剩余分量重新归一化，并强制 status 降级
    status = "not_screened"          # 新增状态，禁止 pass
```

配套新增状态枚举：`pass / warning / fail / not_screened`。
`not_screened` 的候选在排序中**置底**（不是按 50 分混排），UI 灰标 + 文案「未检测」。

**3.1.2 特异性一票否决**

```python
# design_service.py _multi_factor_validation
hard_fail = (
    specificity.get("product_count", 0) > 1
    or bowtie.get("target_status") == "off_target_only"
    or "high" in risks
)
if hard_fail:
    status = "fail"      # 不再参与加权求和
```

理由：多产物扩增是**实验失败**，不是"扣点"。加权模型里它只扣 0.07×50 = 3.5 分，
这是设计缺陷而非数值问题。

**3.1.3 统一键与冲突处理**

- 后端：`blast_service.py:702` 与 `bowtie_service.py:647-651` 统一输出 `pair_id`（字符串）。
- 前端：`specificityRanking.js:120-122` 统一用 `pair_id` 建索引；`报告数 ≠ 候选数` 时显式告警。
- 合并策略改为 `min(bowtie_score, blast_score)` + `conflict: true` 标记，而不是 BLAST 覆盖。

**3.1.4 补截断标志**

`bowtie_service.py` 报告增加 `hits_truncated` / `amplicons_truncated`（BLAST 侧 `:715` 已有），
前端在截断时标红。

**验收**：B1 数据集上，`not_screened` 候选 100% 不出现在 `pass` 分组；
原 88 分 pass 用例（3 脱靶产物）现在必须为 `fail`。

---

### 3.2 P1：修复特异性引擎的漏检（预计 2–3 周）

| 改动 | 位置 | 从 | 到 |
|---|---|---|---|
| 去掉 `--strata` | `bowtie_service.py:559` | `-a --best --strata -v 3` | `-a --best -v 3`，分层统计 `hit_count_by_mismatch: {0:n,1:n,2:n,3:n}` |
| 错配预算统一 | `bowtie_service.py:588` / `blast_service.py:606` / `schemas/design.py:60` | 2 / 0 / 0 | 统一默认 **3 / 2 / 2**，且 BLAST 单独设 `max_gaps=1` |
| `max_hsps` | `schemas/specificity.py:33` | 1 | ≥3 |
| 产物上界 | `bowtie_service.py:522` | 无 | 增加 `max_amplicon_length`，默认 5000（与 BLAST 对齐），按实验体系可调 |
| 配对边界 | 三处 | 不一致 | 统一 `rp >= left.end` |
| 单调性 | `blast_service.py:598` | 依赖 `right.end` 对 `right.start` 单调（`break`） | 改为按 `right.start` 上界二分，或建 `end` 前缀索引 |

> `--strata` 去掉后 hit 数会显著上升。用 `crates/primer-core` 的 k-mer 预筛先过滤
> （见 §3.5），或把 `site_limit` 提高并加 `-k` 上限，避免内存爆炸。

**验收**：B1 上脱靶召回率从基线提升，且精确率不下降（用 `baselines.json` 卡）。

---

### 3.3 P1+：把判据从"错配计数"升级为"结合自由能"（预计 3–4 周，收益最大）

这是**准确率提升最实质的一步**。

现行模型（`bowtie_service.py:34`，`100/80/55/25`，3′ 错配固定 -10）的根本问题是：
**错配数量相同、位置不同的两个位点，真实扩增风险可差一个数量级。**
生物学上决定非特异扩增的是：

1. **3′ 端连续匹配长度** —— 3′ 端最后 5 nt 必须近乎完全匹配，聚合酶才能延伸。
   一个 3 错配但都落在 5′ 端的位点几乎不会扩增；一个 1 错配但落在 3′ 端倒数第 2 位的位点会。
2. **杂交自由能 ΔG** —— MFEprimer-3.1 的核心判据，用 nearest-neighbor 模型算
   primer–target 双链 ΔG，比数错配准确得多。

**落地路径**（`primer3-py` 的 `thermoanalysis` 已具备 nearest-neighbor 能力，无需新依赖）：

```python
# 新模块 primer3/web/thermo/hybridization.py
def binding_risk(primer: str, target: str) -> dict:
    three_prime_match = longest_suffix_match(primer, target)   # 3' 端连续匹配长度
    dg = calc_hybridization_dg(primer, target)                 # nearest-neighbor ΔG
    return {
        "three_prime_match_len": three_prime_match,
        "dg_kcal_per_mol": dg,
        "extendable": three_prime_match >= 5 and dg <= DG_THRESHOLD,
    }
```

- 保留 Bowtie/BLAST 做**位点搜索**（快，全基因组可行）
- 用 ΔG + 3′ 匹配长度做**风险判定**（准）
- 打分从 `100/80/55/25` 改为 `f(three_prime_match_len, ΔG, multiplicity)`

### 3.3.1 参数已校准 —— 见 [parameter-calibration.md](parameter-calibration.md)

本节的判据形式与关键数值**不是推测**，有两个独立文献来源印证：

- **Rychlik, *OLIGO 7 Primer Analysis Software*, in Yuryev (ed.) *PCR Primer Design*,
  Methods in Molecular Biology, 2007, §3.5 / §3.7**（本书 PDF 就在本项目 `docs/` 内）：
  - OLIGO 的 PE（priming efficiency）值由「引物-模板双链 ΔG + 距 3′ 端距离 +  bulge loop +
    错配及其距 3′ 端距离 + 引物总长」构成 —— 即本文提出的模型。
  - 并明确结论：**按 PE 匹配引物比按 Tm 匹配效果更好**。
  - OLIGO 结果表直接把 **3′ 端五聚体（pentamer）ΔG 列为 specificity 指标**。
- **BMC Genomics 2012;12:170**（Ahringer *C. elegans* RNAi 文库可靠性分析，16,256 对引物经测序验证）：
  3′ 端**最后 5 个残基** ΔG **< −9 kcal/mol** 即判为会产生大量非特异扩增，直接丢弃。

据此校准（完整取值表与出处见 `parameter-calibration.md` §2）：

| 项 | 当前 | 校准为 | 出处 |
|---|---|---|---|
| 3′ 种子窗口 | 5 nt（`blast_service.py:500`、`bowtie_service.py:390`） | **9 nt** | MFEprimer-3.1 `-k 9` / `--misEnd 9` |
| 3′ 端首位碱基 | 无特殊处理 | **必须完全匹配** | MFEprimer-3.0 (NAR 2019) 摘要 |
| 3′ pentamer ΔG 判据 | 无 | **< −9 kcal/mol → 判为可延伸** | BMC Genomics 2012（测序验证） |
| 3′ 罚分 | 固定 −10（`bowtie_service.py:419-420`） | `f(3′ 连续匹配长度, ΔG)` | Rychlik 2007 §3.5 |
| 结合位点 Tm 下限 | 无 | **> 30 °C** | MFEprimer-3.1 `-t` |
| 产物上界 | BLAST 5000 / Bowtie 无 | **2000 bp，两引擎一致** | MFEprimer-3.1 `-S` |

**边界声明**：−9 kcal/mol 是在 58 °C 退火、*C. elegans* 体系下验证的经验值，**不是普适常数**。
实现为可配置，初值 −9 → B1 合成集网格搜索 → B2 公开集验证 → **B3 湿实验数据回归**。
在拿到 B3 之前，不得对外宣称"已校准"。

同样地，**排序权重（0.20/0.15/0.13…）、pass/warning 分界（70/45）、multiplicity 罚分上限（30）
没有任何文献能给出普适值**，只能靠 B3 自测。物理量纲明确的判据用文献定，工程权重用自己的数据定，
两者必须分开对待（`parameter-calibration.md` §7）。

---

### 3.4 P2：坐标、注释与热力学参数（预计 2 周）

**3.4.1 坐标单一真源**

引入显式类型，禁止裸 int 坐标在层间传递：

```python
# primer3/web/genome/coords.py
class Frame(Enum):
    ZERO_HALF_OPEN = "bed/primer3"
    ONE_CLOSED     = "gff/gtf"

@dataclass(frozen=True)
class Interval:
    start: int
    end: int
    frame: Frame
    strand: Literal["+", "-", "."]

    def to(self, frame: Frame) -> "Interval": ...   # 唯一转换入口
```

- 删除前端 `PrimerDesignPage.jsx:557-563` 的 source 启发式，转换只在解析层做一次。
- `read_sequence` 公开 API（`:208-211`）改为越界抛错，内部调用才钳制。

**3.4.2 promoter 修复**

`promoter.py` 钳制后回写真实值：

```python
if seq_length is not None:
    clamped_start = max(1, p_start); clamped_end = min(seq_length, p_end)
    truncated = (clamped_start, clamped_end) != (p_start, p_end)
    p_start, p_end = clamped_start, clamped_end
    if strand == "+":
        actual_upstream = cds_start - p_start          # 回写
    ...
    return PromoterRegion(..., upstream_bp=actual_upstream, truncated=truncated)
```

`build_primer_design_args` 用 `actual_upstream` 定位靶区，响应返回 `truncated` 标志。

**3.4.3 转录本选择规则统一**

后端实现与 `docs/bowtie-primer-specificity.md:59` 一致的规则
（按基因分组取首个 mRNA，优先 MANE / 最长 CDS），并把选中的 `transcript_id` 回传前端，
消除 #14 的 `feature_id` 歧义与前后端不一致。

**3.4.4 FASTA 与序列保真**

- 重名 entry 索引时**报错**而非静默覆盖（`:91-92` / `:132`）
- 索引时校验各行 `line_width` 一致，不一致退化为 `_read_sequence_unwrapped`（`:117-119`）
- 保留大小写，新增 `soft_masked` 开关，让 Primer3 lowercase masking 可用（`:236-237`）
- `strand in "+-"` → `strand in ("+", "-")`（`:49/93/119`）

**3.4.5 chemistry 显式化**

6 个 preset 的 `global_args` 补上 `PRIMER_SALT_MONOVALENT` / `PRIMER_SALT_DIVALENT` /
`PRIMER_DNTP_CONC` / `PRIMER_DNA_CONC`，并在设计页顶部常驻显示「当前生效：
KCl 50 mM / Mg²⁺ 1.5 mM / dNTP 0.6 mM」+ 可覆盖入口（参数已在
`primer3-design-params.js:96-104` 登记，只是藏在高级区）。

**已校准**（`parameter-calibration.md` §3）：与 MFEprimer-3.1 官方默认逐项对照，
`mv_conc 50 mM`、`dv_conc 1.5 mM`、`dna_conc 50 nM` **三项均一致，无需改动**；
唯一需改的是 **`dntp_conc: 0.6 → 0.25 mM`**（`thermo_service.py:20`，MFEprimer `--dntp` 默认 0.25）。

> ⚠️ 改这一项会**改变所有历史 Tm 结果**，属行为变更：必须在 CHANGELOG 注明，
> 并在 B1/B2 基准集上跑一遍确认指标不回退。

**二级结构 ΔG 分级**另有校准（`parameter-calibration.md` §4）：当前
`thermo_service.py:38-43` 对发夹、末端二聚体、非末端二聚体共用 −3/−6 一套阈值，
导致**对发夹过松、对非末端二聚体过严**。建议按结构类型分档为 −2 / −5 / −10，
并让后端返回 `severity` 字段（与 §3.6 的「前端不再猜 severity」是同一件事的两端）。

---

### 3.5 P2：把 Rust 层从"可选加速"变成准确率链路的一部分

`crates/primer-core` 已有 `kmer.rs`（k-mer 索引）、`seq.rs`（Hamming 距离）、
`orf.rs`、`fasta.rs`，但完全没接入（`primer3/**/*.py` 零 import）。

建议按此顺序接入，**用 Rust 承担能并行化的热点，把省下的预算投给更准的算法**：

1. **k-mer 预筛**（收益最高）—— 去 `--strata` 后 hit 数暴涨，先用 k-mer 索引
   剔除明显不候选的位点，再交给 Bowtie/BLAST 精算。
2. **全基因组 Hamming 滑动窗口** —— 直接算 0–3 错配位点，不依赖 Bowtie 的 `-v` 语义限制，
   可作为 Bowtie 未安装时的**一等公民降级路径**（当前降级是直接不检测，属静默通过）。
3. **GC 滑动窗口 / ORF 扫描** —— 替换对应 Python 热点。

验收：Rust 与 Python 结果必须逐位一致（cargo test 已有 CPU 参考实现，GPU 路径以 CPU 为准）。

---

### 3.6 P3：前端判读透明化（预计 1–2 周）

| 改动 | 位置 | 说明 |
|---|---|---|
| 排序双轨 + 依据可见 | `ResultsPanel.jsx:795` | 卡片并列显示 `pair_penalty`（Primer3 热力学）与 `validation_score`（加权分），提供「按 Primer3 penalty 排序」开关，并标注当前排序依据 |
| severity 由后端下发 | `QualityReviewPage.jsx:49-54` / `:726-728` | 后端返回 `severity: high/warning/ok`，前端不再按 ΔG 或子串猜测 |
| 数值符号与精度 | `ResultsPanel.jsx:64-72` | 删除负值 fallback，仅用 `*_kcal_per_mol`，缺值显示灰色 `—` |
| null 不染红 | `QualityReviewPage.jsx:608-610` | `tm_diff == null` → 灰色 `—`，非红色 |
| GC 取整 | `QualityReviewPage.jsx:657` | 统一 `toFixed(1)` |
| preset 默认值对齐 | `PrimerDesignPage.jsx:221` | 从 `GET /api/v1/presets` 拉取，删除硬编码；补 promoter preset |
| 打分常量集中下发 | `specificityRanking.js:1-37` | 后端随响应下发权重，前端不再硬编码 |

---

## 4. 实施路线

```text
第 1 周   [P0 + B1]  三态改造 / 一票否决 / 键对齐 / 截断标志  +  B1 合成基准集
          └─ 门禁：B1 上 not_screened 100% 不判 pass；3 脱靶产物用例必须 fail
第 2–3 周 [P1]      去 --strata / 错配预算统一 / max_hsps / 产物上界 / 配对边界
          └─ 门禁：B1 脱靶召回率 ≥ 基线，精确率不下降
第 4–6 周 [P1+]     ΔG + 3′ 匹配长度判据，网格搜索定阈值；启动 B2 公开集建设
第 5–7 周 [P2]      坐标单一真源 / promoter / transcript / FASTA / chemistry
第 6–8 周 [P3]      前端判读透明化；Rust k-mer 预筛接入
持续      [B3]      导出结果加实验反馈字段，累积湿实验数据用于模型校准
```

优先级判断依据：**P0 先于一切** —— 它不提升模型精度，但阻止用户被错误结果误导，
且改动小、风险低、可立即验证。

---

## 5. 验收标准

方案完成时，以下必须全部成立：

1. **可度量**：`tests/benchmark/` 存在，CI 每次运行输出 L1–L3 各层指标，`baselines.json` 卡住回归。
2. **不撒谎**：任何未被检测的维度显示 `not_screened`，绝不显示为通过。
3. **可溯源**：每条风险提示能展开看到证据（位点坐标、错配位置、ΔG 值、命中序列）。
4. **可解释**：排序依据对用户可见，Primer3 penalty 与加权分并列展示。
5. **单一真源**：打分常量只在后端定义一次；坐标只在解析层转换一次。
6. **B1 基线达成**：脱靶召回率与精确率有明确数字，且优于改动前基线。

---

## 6. 风险与「不做的事」

**风险**

- 去掉 `--strata` 后 hit 量可能增加 1–2 个数量级 → 必须先有 k-mer 预筛或 `-k` 上限，否则大基因组会 OOM。**先做性能压测再改。**
- ΔG 阈值初期只能靠文献初值 + 合成集标定，**在拿到 B3 湿实验数据前不得宣称"已校准"**。
- P0 会把一部分当前显示 pass 的候选变成 `not_screened`/`fail`，用户体验上"变差"了 ——
  这是**正确**的，需要同步更新文档与 UI 文案说明原因。

**明确不做**

- 不重写 Primer3 核心引擎 —— 它是领域金标准，自己做不会更准。
- 不引入机器学习模型 —— 在 B3 数据量 < 500 对之前，可解释的物理化学判据优于黑盒模型。
- 不在本轮做多用户/权限改造 —— 与准确率无关，且会放大改动面。
- 不改已核验正确的部分（BLAST `-task blastn-short` 参数选择、Bowtie 反向链方向、
  10 KB 阈值边界、`qseq` 坐标方向）—— 避免"修复"出新的 bug。
