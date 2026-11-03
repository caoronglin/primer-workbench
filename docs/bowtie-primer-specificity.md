# Bowtie 1 引物特异性：文献依据与案例

## 目的与边界

本项目把 Bowtie 1 用作短引物的基因组命中证据，而不是把比对结果直接等同于体外 PCR 成功率。主评分保持已确认的项目规则：

- 单条引物：0/1/2/3 个错配分别为 100/80/55/25 分；最后 3 bp 有错配再扣 10 分。
- 成对引物：只使用左引物 + 链、右引物 - 链、同一序列且右侧在下游的组合。
- 产物跨度严格使用 D = right.end - left.start + 1；D ≤ 10,000 bp 除以 2，D > 10,000 bp 除以 4。

文献用于解释风险并增加证据字段，不改变上述分数常数。最终仍需结合模板、聚合酶、退火温度、盐浓度和实验验证。

## 关键文献

| 文献 | 主要结论 | 工作台实现 |
|---|---|---|
| [Langmead et al., 2009, Bowtie 1, Genome Biology 10:R25](https://pubmed.ncbi.nlm.nih.gov/19261174/) | Bowtie 面向短 DNA 序列的快速比对；-v 按错配数限制，--best --strata 用于优先报告最佳错配层级。 | 固定 -a --best --strata -v 3 -S；报告版本、链方向、错配位置和命中数。 |
| [Bowtie 1 官方 Manual](https://bowtie-bio.sourceforge.net/manual.shtml) | 说明 -v、-a、--best、--strata 的报告语义；-v 模式不把错配质量作为权重。 | 最大 3 个错配；无 ≤3 错配命中时标记 no_hit_or_high_mismatch。 |
| [Kwok et al., 1990, Nucleic Acids Research 18:999](https://pubmed.ncbi.nlm.nih.gov/2179874/) | 错配的位置和类型会影响 PCR；靠近 3′端的错配尤其可能阻断延伸。 | 保留最后 3 bp 的 -10 规则，并增加 3′ seed 错配证据。 |
| [Huang et al., 1992, Nucleic Acids Research](https://pubmed.ncbi.nlm.nih.gov/1408771/) | Taq 对引物最末端核苷酸错配具有判别性。 | 把最末端区域作为风险提示，但不把它解释成固定实验抑制比例。 |
| [Ye et al., 2012, Primer-BLAST, BMC Bioinformatics 13:134](https://pubmed.ncbi.nlm.nih.gov/22708584/) | 特异性判断要同时检查两条引物、方向、预期大小和其他基因组产物。 | 增加 on_target、off_target、size_match 产物证据和汇总。 |
| [Schuler, 1997, Sequence mapping by electronic PCR](https://pubmed.ncbi.nlm.nih.gov/9149949/) | 电子 PCR 使用两条引物的方向、相对位置和产物区间筛选产物。 | 只构建左 +、右 -、右端下游的 amplicon。 |
| [Bustin et al., 2009, MIQE, Clinical Chemistry 55:611](https://pubmed.ncbi.nlm.nih.gov/19246619/) | qPCR 应报告引物特异性和扩增子证据，不能只报告软件分数。 | 同时记录范围、命中数、3′ seed、目标/非目标产物和参考版本。 |
| [SantaLucia, 1998, PNAS 95:1460](https://pubmed.ncbi.nlm.nih.gov/9465037/) | 最近邻热力学用于解释 Tm、GC 和末端稳定性。 | Primer3 热力学字段与 Bowtie 证据并列显示，不互相替代。 |

## 证据字段的解释

- Bowtie 1 的 -v 只统计错配，不建模 gap/indel；适合短引物错配筛查，不是完整 PCR 物理模型。
- --best --strata 让报告集中在最佳错配层级；“没有命中”只表示当前参考、方向和 v=3 设置下没有报告命中。
- 3′ seed 目前作为补充证据字段：记录最后 5 bp 的错配数和是否完全匹配，不改变固定主分数。
- on_target/off_target 只有在提供预期坐标时才判定；只有序列而没有目标坐标的手动扫描显示 unclassified 或 size_match。
- 自动设计的特异性分数只使用全基因组 BLAST 报告；Bowtie 的 pair score、目标分类和窗口规则仍可作为单独证据查看，但不参与自动设计评分或候选资格判断。BLAST 特异性分数是排序启发式，不是 PCR 成功概率校准。
- 自动设计在请求了全基因组筛查（`screen_specificity=true`）且显式设置 `bowtie_enabled=true` 时，才在持久化后台 worker 中同时运行 Bowtie 1 与 BLAST；报告完成后按 BLAST 特异性分数更新候选顺序。显式的 10 KB 窗口接口仍保留给手动/兼容场景，但不会替代 BLAST 评分。
- 产物数量达到 site_limit 时，命中列表是上限截断的；导出中应结合 amplicon_count 和范围解读。

## 可复现案例

### 案例 A：唯一的精确成对命中

F=100、R=100、D=240 bp 时，pair score=(100+100)/2=100。若命中坐标与设计坐标一致，target_status=on_target；没有其他方向正确产物时 off_target_amplicon_count=0。

### 案例 B：3′端错配

一条引物有 1 个内部错配时分数为 80；若错配落在最后 3 bp，则为 80-10=70。界面还显示 three_prime_seed_mismatches，便于区分末端风险和内部错配。

### 案例 C：重复命中

如果引物有 8 个 0-mismatch 命中，基础分 100，额外最佳层级命中惩罚封顶 30，最终为 70。成对结果另外显示 amplicon_count 和 off_target_amplicon_count，不重复施加未确认的 pair multiplicity 惩罚。

### 案例 D：10KB 阈值

D=10,000 bp 使用 ÷2；D=10,001 bp 使用 ÷4。该阈值是本项目明确的评分策略，不是 Bowtie 或 Primer-BLAST 的默认实验定律。

### 案例 E：用户提供的 Maize B73 GFF3

GFF3 使用 1-based closed 坐标，Parent 关系连接 gene、mRNA 和 UTR/CDS：

- mRNA 的 Parent 指向 gene；five_prime_UTR、CDS、three_prime_UTR 的 Parent 指向具体 transcript。
- 工作台先保留 GFF 文件原始顺序，再按 gene 分组；每个 gene 只绘制第一个出现的 mRNA。
- 如果 Zm00001eb000010_T002 在 T001 之前出现，图中显示 T002，并只连接 T002 的 UTR/CDS/exon。
- 显示坐标为染色体 1-based；Primer3 设计区间仍为模板相对的 0-based half-open。

## 推荐工作流程

1. 使用与样本一致的参考基因组及对应 GFF3/GTF。
2. 先检查 Primer3 的 Tm、GC、发卡和二聚体指标。
3. 查看 BLAST 特异性分数及其全基因组命中、产物证据；Bowtie F/R 分数和 3′ seed 作为补充信息。
4. 再查看方向、D、预期坐标、on_target/off_target 和产物数量。
5. 全基因组出现多个非目标产物时，应更换候选引物或进行实验验证，而不是只看总分。
6. 按 MIQE 思路记录参考版本、引物序列、参数、BLAST/Bowtie 版本、扫描范围和实验结果。

## 实现范围

- 显式局部评分范围：10kb_window，仅用于手动或兼容接口。
- 自动设计验证范围：whole_genome，由 Host 后台任务执行。
- 两者不混为唯一性证明；窗口得分只说明窗口内证据。
- 详细数值可从设计 JSON、CSV/TSV 导出中复核。
