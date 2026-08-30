# 参数校准依据与取值表

> 配套文档：[full-stack-accuracy-plan.md](full-stack-accuracy-plan.md)
> 适用版本：v3.6.0
> 目标：把方案 §3 中"待校准"的常数，替换为有文献出处的取值。

---

## 0. 关于校准来源的说明（请先读这一段）

用户要求「用 IMA 生物信息学知识库校准参数」。**经检索，IMA 中没有生物信息学知识库。**

实际检索结果（`mcp__ima-mcp`）：

| 知识库 | 条目数 | 内容 | 可用性 |
|---|---|---|---|
| 麟.的知识库 | 43 | 酶工程、生物化学、生物进化、马原、线性代数、数学建模 | ✗ 无引物设计文献 |
| 保研 | 88 | 升学材料 | ✗ |
| 招生办 | 60 | 招生材料 | ✗ |
| 其他课程复习 | 18 | 课程资料 | ✗ |

用 `引物设计 特异性 脱靶 自由能 ΔG 判据` 和 `PCR primer design Tm salt correction mismatch off-target`
两次检索，返回的都是单字假匹配（"自由能"匹配到"能"、"引物"匹配到生化考卷里 2,3-BPG 作"引物"）。
**没有任何一条可用于校准引物特异性参数。**

因此本文改用以下来源，并逐项标注出处与可信度：

- **S1** — Rychlik W. *OLIGO 7 Primer Analysis Software*. In: Yuryev A (ed.), **PCR Primer Design**,
  Methods in Molecular Biology, Humana Press, 2007. **本项目 `docs/` 内已有该 PDF。**
- **S2** — Wang K, et al. **MFEprimer-3.0: quality control for PCR primers**.
  *Nucleic Acids Research* 2019;47(W1):W610–W613. doi:10.1093/nar/gkz351. PMID 31066442.
- **S3** — MFEprimer-3.1 命令行默认参数（`mfeprimer --help`，v3.1.0）。
- **S4** — *Reliability analysis of the Ahringer C. elegans RNAi feeding library*.
  **BMC Genomics** 2012;12:170. doi:10.1186/1471-2164-12-170.（MFEprimer 使用者，给出**经实验验证**的硬阈值）
- **S5** — multiplex_wormhole 项目的二级结构 ΔG 默认值（基于 MFEprimer 的实践配置）。

> 可信度标注：**高** = 工具官方默认或作者明确结论；**中** = 单一实践的实测阈值，依赖实验体系；
> **低** = 需要本项目自己标定。

---

## 1. 最重要的发现：ΔG 判据得到两个独立来源印证

方案 §3.3 提出「把判据从错配计数升级为 ΔG + 3′ 端匹配长度」。这不是我的推测，两个独立来源直接支持：

**S1 §3.5（p.41）—— OLIGO 的 PE（priming efficiency）值构成：**

> "The PE considers the stability (ΔG) of primer–template duplexes and their distance from the 3′-end,
> bulge loops, mismatches and their distance from the 3′-end, and the overall primer length."

并明确指出：

> "It has been determined that **matching PCR primers by their PE number gives better results than
> matching the primers by their Tm's**."

**S1 §3.7（p.42）—— OLIGO 的结果表列什么：**

> "the data table lists Tm of the oligo, **the 3′-terminal pentamer ΔG (specificity)**, and GC clamp ΔG stability"

即：**3′ 端五聚体（pentamer）的 ΔG 被直接当作 specificity 指标**。

**S4 —— 经实验验证的硬阈值：**

> "Check the Gibbs free energy (G) of the **last five residues at the 3′ end** of each primer.
> If the value of G was **less than −9 kcal/mol**, this primer set was discarded because it would
> probably result in a large number of nonspecific amplicons."
> （该研究对 16,256 个 GenePairs 引物对做了测序验证）

**结论**：pentamer（5 nt）+ ΔG 阈值 −9 kcal/mol，两个来源一致，且其中一个有测序验证。
这直接支持方案 §3.3 的 `three_prime_match_len >= 5` 设定，并给出了 ΔG 阈值的具体数值。

---

## 2. 脱靶判定参数校准

| 参数 | 当前值 | 校准值 | 出处 | 可信度 |
|---|---|---|---|---|
| 3′ 端种子长度 | `blast_service.py:500` `seed_length = min(5, qlen)`<br>`bowtie_service.py:390` 同为 5 | **9 nt** | S3：`-k 9`、`--misEnd 9`（错配容忍窗口为 3′ 端第 1–9 位） | 高 |
| 3′ 端首位碱基 | 无特殊处理 | **必须完全匹配，不允许错配** | S2 摘要："allows mismatches within the k-mer, **except for the first base at the 3′ end**" | 高 |
| 3′ 端 ΔG 阈值 | 无此判据 | **pentamer ΔG < −9 kcal/mol → 判为可延伸（高风险）** | S4（测序验证）；S1 §3.7（pentamer 作 specificity 指标） | 中 |
| 3′ 端罚分 | `bowtie_service.py:419-420` 固定 −10 | 改为 `f(3′ 连续匹配长度, ΔG)` | S1 §3.5 PE 模型 | 高（形式）/ 低（具体权重） |
| 单引物打分 | `:34` `100/80/55/25` 按错配数 | 保留为**搜索层**输出，风险判定改由 ΔG+3′ 长度决定 | S1 §3.5、S2 | 高 |
| 结合位点 Tm 过滤 | 无 | **Tm > 30 °C 才计入** | S3：`-t --tm` 默认 30 | 中 |
| 产物长度上界 | BLAST 5000（`blast_service.py:604`）<br>Bowtie **无上界** | **2000 bp**，且两引擎一致 | S3：`-S --maxSize` 默认 2000 | 高 |
| SNP 位点检查 | 无 | 建议纳入（若用户提供 dbSNP BED） | S2 特性 (iv)、S3 `--snp` | 高（价值）/ 低（优先级） |

**关于 −9 kcal/mol 的诚实说明**：S4 是在 *C. elegans* RNAi 文库、退火温度 58 °C 的体系下验证的阈值，
不是普适常数。建议实现为**可配置**，初值取 −9，再用本项目 B1 合成集网格搜索、B3 湿实验数据回归。
在拿到 B3 之前，不得对外宣称"已校准"。

---

## 3. chemistry 校准（反应条件）

| 参数 | 当前值<br>`thermo_service.py:17-31` | 校准值 | MFEprimer 默认 (S3) | 判定 |
|---|---|---|---|---|
| `mv_conc` 单价阳离子 (KCl) | 50.0 mM | **50.0 mM** | `--mono 50` | ✅ 一致 |
| `dv_conc` 二价阳离子 (MgCl₂) | 1.5 mM | **1.5 mM** | `--diva 1.5` | ✅ 一致 |
| `dna_conc` 引物浓度 | 50.0 nM | **50.0 nM** | `--oligo 50` | ✅ 一致 |
| `dntp_conc` | **0.6 mM** | **0.25 mM** | `--dntp 0.25` | ❌ **偏高，应改** |
| `tm_method` | `santalucia` | 保持 | — | ✅ |
| `salt_corrections_method` | `santalucia` | 保持 | — | ✅ |

**唯一需要改的是 `dntp_conc: 0.6 → 0.25`**（`thermo_service.py:20`）。
0.6 mM 是 Primer3 的内建默认，但 MFEprimer 与主流实践均用 0.25 mM。
在 SantaLucia 1998 盐修正下，通过 Mg²⁺ 竞争项影响 Tm，量级为亚 1 °C —— 影响不大，
但既然有权威默认值可依，就没有理由保留一个偏高且无出处的值。

> 注意：改这一项会**改变所有历史 Tm 结果**。属于行为变更，必须在 CHANGELOG 中注明，
> 并在 B1/B2 基准集上跑一遍确认指标不回退。

---

## 4. 二级结构 ΔG 分级校准（当前最明显的错配）

**当前实现**（`thermo_service.py:38-43`）：所有结构共用一套阈值 ——
`warning_dg_kcal_per_mol = -3.0` / `fail_dg_kcal_per_mol = -6.0`。

**问题**：发夹、末端二聚体、非末端二聚体，三者的危害程度差一个数量级，
用同一套阈值必然是**对发夹过松、对非末端二聚体过严**。

| 结构类型 | 当前阈值 | 校准阈值 | 出处 | 可信度 |
|---|---|---|---|---|
| 发夹 hairpin | −3 / −6 | **−2（警告）** | S5 | 中 |
| 引物末端二聚体 | −3 / −6 | **−5（失败）** | S5 | 中 |
| 非末端二聚体 | −3 / −6 | **−10（失败）** | S5 | 中 |
| 结构 Tm 上限 | 47 °C fail / 42 °C warn（`thermo_service.py:36-37`） | **45 °C** | S5 | 中 |

> 当前 47 °C 与 45 °C 接近，属同一量级，可保留或对齐到 45。
> 注释里说明它是「Primer3 默认最低引物 Tm 57 °C 减 10 °C」，逻辑自洽，不是缺陷。

**落地方式**：`THERMO_THRESHOLDS` 改为按结构类型分组，并在响应里返回 `severity` 字段
（对应方案 P3 的「前端不再按 ΔG 或子串猜 severity」）。

---

## 5. Tm 差与引物-产物 Tm 差

**S1（p.43-44）原话：**

> "Avoid a primer-product difference of more than 29° because this will produce too much competition
> between template–template and primer–template annealing."
>
> "When the selected primers have disparate Tm's (**greater than 10°**), the more stable primer does not
> work optimally because the annealing temperature has to be reduced to compensate for the less stable primer."

| 参数 | 当前值 | 文献值 | 说明 |
|---|---|---|---|
| 引物对 Tm 差 | `thermo_service.py:37` ≤2 °C pass，≤5 °C warning，>5 °C high | 文献说 **>10 °C 应避免** | 当前**比文献更严格**。保守方向正确，但可能过于严格而丢弃可用候选。建议保留 2/5 分级，但把 `high` 的边界从 5 放宽到 10，与文献对齐 |
| 引物-产物 Tm 差 | 无此检查 | **>29 °C 应避免** | 缺失项，建议新增 |

---

## 6. 汇总：代码改动对照表

| # | 文件:行号 | 改什么 | 改成 | 依据 |
|---|---|---|---|---|
| 1 | `thermo_service.py:20` | `dntp_conc: 0.6` | `0.25` | S3 |
| 2 | `blast_service.py:500` | `seed_length = min(5, qlen)` | `min(9, qlen)` | S3 `-k 9` |
| 3 | `bowtie_service.py:390` | `seed_length = min(5, len(primer))` | `min(9, len(primer))` | S3 `-k 9` |
| 4 | `bowtie_service.py:389` | `three_prime_mismatch` 按最后 3 nt | 拆分为「3′ 首位必须匹配」+「3′ 9 nt 窗口」 | S2 |
| 5 | 新增 `thermo/hybridization.py` | — | `binding_risk(primer, target)` 返回 3′ 连续匹配长度 + pentamer ΔG | S1 §3.5/§3.7、S4 |
| 6 | `bowtie_service.py:419-420` | 固定 −10 罚分 | 改为 `f(3′ 匹配长度, ΔG)` | S1 §3.5 |
| 7 | `blast_service.py:604` | `max_amplicon_length` 默认 5000 | `2000` | S3 `-S` |
| 8 | `bowtie_service.py:522` | 无产物上界 | 增加 `max_amplicon_length=2000` | S3 `-S` |
| 9 | `thermo_service.py:38-43` | 统一 −3/−6 | 按结构类型分档 −2 / −5 / −10 | S5 |
| 10 | `thermo_service.py:37` | `max_tm_difference_c` high 边界 5 | 放宽到 10 | S1 |
| 11 | 新增 | — | 引物-产物 Tm 差 >29 °C 告警 | S1 |
| 12 | `specificity.py` schema | — | 新增 `binding_site_tm_min: float = 30.0` | S3 `-t` |

---

## 7. 不能靠文献定的项（必须自测）

以下几项**没有任何文献能给出普适值**，只能靠本项目自己的基准集标定。
把它们和上面的文献值混为一谈是自欺欺人。

| 项 | 为什么文献定不了 | 怎么定 |
|---|---|---|
| `DG_THRESHOLD` 的精确取值 | S4 的 −9 是 58 °C 退火、*C. elegans* 体系下的经验值 | 初值 −9 → B1 网格搜索 → B3 回归 |
| 多因子排序权重（0.20/0.15/0.13…） | 纯工程启发式，无生物学意义 | 用 B3 湿实验成功率做目标函数优化 |
| `validation_score` 的 pass/warning 分界（70/45） | 同上 | 同上 |
| `site_limit`（100） | 性能与召回的权衡，取决于基因组大小 | 压测后按基因组规模自适应 |
| multiplicity 罚分上限（30） | 无出处 | B1 标定 |

**原则**：文献值只能定「物理量纲明确的判据」（ΔG、Tm、浓度、长度窗口）；
「排序权重」这类工程量，必须用自己的实验数据定。两者分开对待。

---

## 8. 建议：把校准依据沉淀成知识库

IMA 里没有生物信息学知识库，但有实际价值的是**建一个**：

1. 把本项目 `docs/` 里的《PCR Primer Design》(Methods in Molecular Biology, 2007) 上传
2. 补 MFEprimer-3.0 (NAR 2019)、MFEprimer-2.0 (NAR 2012)、Primer-BLAST (NAR 2012) 三篇原文
3. 加 SantaLucia 1998 热力学参数原文、Primer3 官方手册
4. 后续 B3 湿实验数据也归档进去

这样下次再调参数，就有真正可检索的依据，而不是每次重新联网搜。需要的话我可以代为上传并建库。
