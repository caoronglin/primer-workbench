# 全仓扩展审查（Wave 2）— 2026-09-26

> 日期：2026-09-26（22:42–23:30）
> 状态：**已执行，32 项经独立对抗验证 CONFIRMED（2 项 P1）、5 项被证伪**；**2 条 P1 与 11 条 P2 已修复**（2026-09-27，见 `wave2-fixes-2026-09-27.md`），其余 P2/P3 为已知遗留（见该文 §5）
> 基线提交：`4d18630`（`main`）+ 本轮 P1 修复的未提交改动（见 `p1-fixes-2026-09-26.md`）
> 模型：`nwafu/DeepSeek-V4.1-Flash`（6 个只读审查 agent + 4 个对抗验证 agent 同模型）
> 机器：Linux HPC20D509（容器，Python 3.14.6，node v24.19.0，samtools 1.24，vendored NCBI BLAST+ 2.17.0+）
> 原始产物：`.ai-memory/20260926/ablation/wave2-R{1..6}.md`、`verify-W2-V{4..7}.md`、复现脚本 `w2r*_*.py` / `v4_*..v7_*.py`

## 0. 一句话结论

把 Wave 1 未覆盖的**其余全仓表面**（后端 services/genome/api/schemas/repositories/基础设施 + 前端全部 + `primer3` 核心与构建发布）切成 6 个只读分区扫完，得 58 条发现；
经 4 个对抗验证器逐条独立复现后，**32 条成立、5 条被证伪、其余为同簇合并**。
**审查方自评的 5 个 P1，只有 2 个经得起验证**（空格分隔 BED 静默丢数据、右引物甲基化窗口错位）——这个 2/5 的比率本身就是本轮最重要的方法学结论。

## 1. 范围与方法

| 分区 | 目标 | 行量级 |
|---|---|---|
| R1 | `services/{blast_service,bowtie_service,specificity_service}.py` | ~2.5k |
| R2 | `genome/`（除已审的 `fasta_stream.py`）7 文件 | ~1.0k |
| R3 | `app.py`/`errors.py`/`logging.py`/`input_limits.py`/`upload_limits.py`/`job_owner.py`/`maintenance.py`/`primer3_args.py`/`reference_resources.py` + `api/v1/*`(15) + `schemas/*`(9) + `repositories/*`(3) | ~4k |
| R4 | `services/` 其余 10 文件 + `storage/paths.py` | ~3.9k |
| R5 | 前端 `src/` 全部（除已审的 2 文件） | ~6k |
| R6 | `primer3/{analysis,bindings,argdefaults,p3helpers,thermoanalysis,web_legacy}.py` + `scripts/` + Docker/CI/构建配置 | ~4k |

- **写入者零重叠**：修复线只碰 5 个文件，6 个扫描分区**全部避开**这 5 个文件，因此扫描期间没有行号漂移。
- 每个扫描 agent 用的都是 Wave 1 实验**胜出的条件组合**：项目契约（`AGENTS.md` + `pi-agent-optimization-contract.md` §3）+ 先验账本（用于标 `dup-of`，不作为发现来源）。
- 每条发现必须带 `path:line` + 逐字源码 + `Falsify:`（为推翻自己做了什么）+ `Verify:` 命令。
- 验证阶段要求：**必须用与审查者不同的手段独立复现**，检查审查脚本的自证偏差，并判定**可达性**（`default` / `ui` / `opt-in` / `test-only` / `dead` / `unreachable`）、是否夸大、最终定级。

## 2. 验证结果（Wave 2 的量化结论）

| 验证器 | 范围 | 结论 |
|---|---|---|
| V4 | BLAST/Bowtie/特异性（6 项） | CONFIRMED 3 / **REFUTED 3**（R1 的 3 个 P1 全部不成立） |
| V5 | 基因组解析 + 甲基化 + 证据诚实（7 项） | CONFIRMED 5 / REFUTED 2 |
| V6 | API 契约 / 配置 / 可达性 / 打包（10 项） | CONFIRMED 10 / REFUTED 0（2 项降级） |
| V7 | 前端（13 项 + 1 补） | CONFIRMED 14 / REFUTED 0 |

**合计：32 CONFIRMED / 5 REFUTED**。验证后的定级：**P1×2、P2×15、P3×15**。

**可达性分布**（验证器逐条判定）：`default` 10、`ui` 13、`opt-in` 9、`test-only` 3、`dead` 1、`unreachable` 1。
→ 只有 **10 条走默认路径**；9 条需要显式参数或未接线；4 条在运行时不可达。

**声明 P1 的存活率：2/5 = 40%。** 被推翻的 3 条全部来自同一个审查 agent（R1），且都是同一个失败模式：**审查者的复现脚本自己制造了缺陷**
（手写 `sstart=1000` 却同时断言 `expected left_start=1001`；把 gap 放在 `sseq` 却报告成 query gap；mock 掉 `subprocess`/`_resolve_tools`/`_database`）。
这印证了 Wave 1 的结论：**上下文能提高发现面，但"自证偏差"只能由独立验证器筛掉**。

## 3. 确认缺陷清单（32 项）

`default` = 默认配置下的正常用户操作即可触发；`ui` = 前端界面可达；`opt-in` = 需显式参数或当前未接线的 API；
`test-only` / `dead` / `unreachable` = 运行时不可达（保留为代码卫生项）。

### P1（2 项，建议优先修）

| 位置 | 问题 | 证据 |
|---|---|---|
| `primer3/web/genome/gff_parser.py:109-119` | **空格分隔的 BED 被静默丢弃**：上传校验器 `uploads._validate_bed_stream:318` 用 `split("\t") if "\t" in text else stripped.split()` **接受**（实测 `{'format':'bed','records':3}`），而 `parse_bed:111` 只 `split("\t")` → `len(parts)<3` → `continue`。真实 `POST /genomes/{id}/annotations` 返回 **200 + `feature_count=0` + `has_bed=True`**，且**覆盖既有分区**、无任何告警。UCSC 与 GA4GH BED 规范都允许 whitespace 分隔 → 合规输入、静默数据丢失，违反 `AGENTS.md` 证据诚实条款 | captain 复现：同字节流校验器 3 条 / `parse_bed` 0 条（tab 版 3 条）；V5 端到端 HTTP 复现 |
| `primer3/web/services/methylation_service.py:245` | **右引物甲基化窗口整体右移 `right_length-1`**：`_annotate_pair` 把 `pair["right_start"]`（Primer3 的 **3′ 端**坐标）当 **5′ 端**切片。`cpg_sites`/`cpg_count`/`three_prime_cpg`/`non_cpg_c_count` 全部取自非结合区 → **双向翻转** `_bsp_allowed`（误收含 CpG 的引物）与 `_msp_allowed`（误拒 3′ CpG 引物），并污染 `_pair_match` 与 BSP 排序键 `cpg_preference_score` | V5：真实引擎断言 `PRIMER_RIGHT_0_SEQUENCE == rc(template[right_start-rl+1 : right_start+1])`（5/5），`rc(template[right_start:…])` 不等；BSP/MSP 过滤实测翻转；HTTP 与前端直接展示 |

### P2（15 项）

| # | 可达 | 位置 | 问题 |
|---|---|---|---|
| 3 | default | `design_specificity_workflow.py:74-82` | `queue_automatic_blast` 的 `normalized_pairs` 只留 3 键，`expected_target` 恒 `None` → 产物全 `unclassified`、`on_target_pairs=0`（`bowtie_enabled` 默认为 False，即出厂默认）。判决不反转（`:750-751` 兜底仍给 `specific=True`），但前端指标恒 0 |
| 4 | opt-in | `blast_service.py:212` | `PRIMER_BLAST_BIN` **不是 Settings 派生名**，却优先于文档值 `PRIMER_BLASTN_BIN`，且读不到 `.env`（`.env.example:76` 记的是后者）；同设两者时返回影子路径 |
| 5 | default | `gff_parser.py:32-36,77-84` | GFF3/GTF 属性按 `;` 裸切不识别引号：真实 RefSeq GTF（`note` 引号内含 `"; "`）**上传即 422**；未知后缀（`refseq.txt`）路径则截断属性且 `attributes=[]` |
| 6 | opt-in | `api/v1/batch.py:93-98` | multipart `params_json` 传 `null/[]/5/true/"str"` → `TypeError` → **500 internal_error**（应为 422） |
| 7 | opt-in | `api/v1/batch.py:114-115` | JSON `designs:["ACGT…"]` → `AttributeError 'str' has no 'get'` → 500 |
| 8 | opt-in | `api/v1/genome.py:288-307` | `/promoters/design` 的 `design_params` 直接 `global_args.update`，**绕过 `validate_raw_primer3_args`**（`primer3_args.py` 自称覆盖 "every path"）：同键在 `/design` 是同步 422，在此是 200 + 后台 job failed |
| 9 | opt-in | `genome_service.py:1422-1439` | 启动子结果坐标违反坐标显式化硬规则：`promoter_region.start/end` 是 1-based inclusive（`region.sequence == genome[start-1:end]` 实测为真），`pairs` 是 0-based half-open，payload **无 `coordinate_system`/`genome_id`**，pairs 无任何 genomic 字段 |
| 10 | default | `thermo_service.py:221-240` + `quality_service.py:220` | 端稳定性**计算失败**与"成功且无结构"在派生字段同形 → `value=0.0`/`risk="pass"`/质量分**满权 1.0**；实测 `overall_score` 与成功完全相同（97.0），而 hairpin 失败给 0.5/unknown（88.0）；同响应 warnings 却写 unavailable |
| 11 | ui | `shared/components/forms/NumberRangeInput.jsx:39` | 清空 min 后空槽位被过滤再按 `-` 拼接，槽位塌陷：`18-20-27` 清 min → 实际提交 `primer_size = 20/27/27`，**静默改写交给 Primer3 的参数** |
| 12 | ui | `features/primer-design/PrimerDesignPage.jsx:742` | 任意坐标字段变化即 `setCoordinateOffset(0)`，而模板序列未变 → 已提取区段（实测 offset 99500）归零，payload 仍带 `coordinate_seqid` 并标 `chromosome`，**染色体坐标整体偏移** |
| 13 | ui | `features/batch/BatchPage.jsx:521` | `StatusBadge` 只认 `ok/error/pending/running`，job 的 `completed/failed/cancelled` 全落回灰色转圈 + 英文原文，与同卡正确着色的 `ProgressBar` 自相矛盾 |
| 14 | ui | `features/results/ResultsPanel.jsx:507` | 客户端 CSV/TSV 导出无分隔符转义与公式中和：`sequence_name` 含逗号时表头 79 列 / 数据行 81 列、`left_seq` 落到第 4 列（服务端路径已修，客户端未修） |
| 15 | ui | `features/thermo/ThermoPage.jsx:179` | Thermo 页恒定提交 `dntp_conc=0.6`，架空后端 0.25 默认与 `PRIMER_LEGACY_DNTP`，与 `UsagePage:56` 文档矛盾 |
| 16 | opt-in | `Dockerfile:41-48,109` | amd64 分支不删归档，`COPY bin/` 把 macOS(218MB)+Windows(143MB) BLAST 归档整体复制进 runtime 镜像（未用 362MB）。已用 moby `patternmatcher` 证 `*.gz` **不匹配**嵌套 `bin/blast/*.gz`；**未跑 `docker build`**，体积为文件系统求和 |
| 17 | ui | `features/results/QualityReviewPage.jsx:289` | V7 补报：`useState(0.6)` + `:357` 无条件提交 `dntp_conc`，与 #15 同类同因 |

### P3（15 项）

| 可达 | 位置 | 问题 |
|---|---|---|
| opt-in | `blast_service.py:604-606` | `strand="plus"` 时 `_build_amplicons` 找不到 minus 侧 right 命中 → 产物恒空、`incomplete_pair`（默认 `both`，无假通过） |
| default | `app.py:221-224` | 未知 `/api/v1/*` 的 404 返回 `{"detail":...}`，无 `error.code`，违反 `docs/api/openapi.md:8-22`（前端已兼容） |
| dead | `repositories/upload_repository.py:28-36` | 第 4 形参命名 `file_hash` 实为 `format_hint` 且只传 3 个实参；**在线路由直调 storage 正确**，仅死包装层受影响 |
| opt-in | `export_service.py:313-319` | boulder 导出产物被真实 `primer3_core` 拒绝（rc=252，`Unrecognized tag: PRIMER_LEFT_0_SEQUENCE`）；嵌套数组以空格拼平的路径为死代码 |
| opt-in | `services/batch_service.py:211` | 省略 `boundary_protection` 时单设计启用、批量不启用；真引擎下引物集合**不同**（右引物 627 vs 599）——但两条 UI 路径都显式传值，仅影响省略字段的 API 客户端 |
| ui | `features/thermo/ThermoPage.jsx:271` | 导出 anchor 未挂载且同步 `revokeObjectURL`（与 `ResultsPanel`/`downloadExport` 的既有正确做法不一致） |
| ui | `features/jobs/JobHistoryPage.jsx:98` | `text-danger` 是死类：无 `--color-danger` token，构建后 CSS 出现 0 次，Cancel 按钮不变红 |
| ui | `features/primer-design/PrimerDesignPage.jsx:1392` | `aria-describedby` 引用条件挂载的 `#coordinate-interval-error`（合法区间时悬空；与 V3-4 同型） |
| unreachable | `features/primer-design/SequencePrepPage.jsx:20` | 整页无 import/无路由（仅剩 i18n 键）仍调用 legacy `/api/analyze`；另有 5 个零引用导出 |
| ui | `shared/lib/i18n.jsx:1035` | `t()` 用 `String.replace` 替换串：变量值含 `$&` 时渲染出 `{name}` 字面量、`` $` `` 泄漏前缀 |
| ui | `shared/hooks/useTheme.jsx:82` | `[theme]` effect 先写 localStorage，mount-only effect 再读即提前 return → `matchMedia` 监听器**从不注册**（冷/热挂载实测 0 次） |
| ui | `features/specificity/SpecificityPage.jsx:225` | `specific=false` 且 `status=incomplete_pair` 时渲染 danger 色"潜在非特异" + 英文原文 token（证据不完整被当成结论，违反证据诚实条款；已有未使用的翻译键） |
| ui | `shared/api/hooks.js:550` | 导出 URL 忽略 `window.__PRIMER_API_BASE__`（`docs/operations/final-handoff.md:51,65` 记载 Tauri 启动器会注入）→ sidecar 部署下下载走 SPA 源 |
| test-only | `primer3/analysis.py:1413-1414` | 流式扫描参考时用 `VALID_BASES={'ACGTN'}` 过滤，IUPAC 简并被删 → 简并引物 `site_count=0`、坐标前移。**5 种独立手段确认 `analysis.py` 不在运行时路径**（`sys.modules` 未加载、唯一 importer 是同样无人引用的 `web_legacy.py`、入口点 `primer3.web:main`、无动态导入） |
| default | `docs/README.md` | 已跟踪的 `docs/optimization/audit-2026-09-26/`（**15 个文件**）未登记进索引 —— **本轮已修**（见 §5） |

## 4. 被证伪的 5 条（诚实记录）

| 位置 | 原主张 | 推翻理由 |
|---|---|---|
| `blast_service.py:101` | 1-based `expected_left` 与"0-based" `amplicon.left_start` 恒差 1 → 命中的产物被判 `off_target` | **两者同为 1-based**。用仓库自带真实 NCBI BLAST+ 2.17.0+ 实测：0-based 1000 的引物报 `sstart=1001`，与 `left_genomic_start=offset+display_start+1` 完全相等，判 `on_target`/`specific=True`/`off_target_pairs=0`；真实 design API 50/50 候选满足 `left_genomic_start == genome.find(left_seq)+1`。审查脚本手写 `sstart=1000` 却同时断言 expected `1001`，并 mock 掉 `subprocess`/`_resolve_tools`/`_database` |
| `blast_service.py:748-751` | 上一条的放大面（`specific` 恒 False、命中计入脱靶） | 完全依赖上一条；真实 BLAST 下 `summary={specific_pairs:1, off_target_pairs:0, on_target_pairs:1}` |
| `blast_service.py:505-509` | query 侧 gap 使 `query_position` 不前进、种子错配数偏高 | query gap 与后继碱基**共用下标是正确约定**（gap 不消耗 query 碱基），每事件只 append 一次，gap/mismatch 分表计数。审查脚本实际把 gap 放在 `sseq`，真实输出与报告声称相反 |
| `fasta_indexer.py:105-123,185-190` | `.fai` 几何从不与真实 FASTA 交叉核对，陈旧 sidecar 被信任 → 读错 | 读取走 `fasta_index.json` + `index_source_matches(size/mtime)` 守卫（FASTA 变更返回 422）；本机 auto 后端用 samtools 1.24 且会重算覆盖陈旧 `.fai`；用户上传的 `.fai` 从不被读取。审查脚本用手工构造的 `FastaIndexEntry` 自造证据 |
| `gff_parser.py:161-176` | 无 `format_hint` 时嗅探兜底恒为 BED → GFF3 静默 0 条 | service **永远传非 None hint**（未知后缀兜底 `gff3`），`format_hint=None` 分支不在生产链路上；且嗅探并非恒为 BED |

另有 3 条被验证器主动声明"经查无缺陷、不必再挖"：`specificity_service._find_binding_sites` 的 chunk 边界（195/195 无漏无重）、
`genome_check` 反向位点错配帧、`promoter` 的夹取 off-by-one 与 `orf.find_orfs` 末端终止子（穷举验证正确）、`query_overlaps` 的 `break` 漏嵌套。
`R4-4` 另有机制修正（报错是 `Unrecognized tag` 而非 `Illegal PRIMER_PRODUCT_SIZE_RANGE`）、`R4-2` 措辞修正（两份 dict 非逐字段相同，只是派生字段同形）。

## 5. 系统性模式（比单点更重要）

1. **"校验器接受、解析器拒绝"的分叉**（#1、#5）：上传校验与后续解析是两套独立的列/属性切分逻辑，且解析器把错误 `continue` 静默吞掉。
   → 建议：校验与解析共用同一个解析函数；解析失败必须计入 manifest 并产生 `not_screened`/告警，禁止静默 0 条。
2. **"同名字段、不同坐标语义"**（#9、#12、#2）：`right_start`（3′ 端）被当 5′ 端、`promoter_region` 1-based 与 `pairs` 0-based 混排、payload 缺 `coordinate_system`。
   → 建议：让 `AGENTS.md` 的"命名边界函数 + payload 显式坐标系"变成可执行约束（例如响应模型强制 `coordinate_system` 字段，缺失即测试失败）。
3. **"失败与空结果同形"**（#10、#16 P3 的 `incomplete_pair` 渲染）：计算失败留下的 fallback 与"成功但无结构/证据不完整"在裁决字段上不可区分，然后被当成 `pass`。
   → 建议：失败必须留下独立的 `unavailable` 通道，`risk`/`score` 不得据此给满分（与 Wave 1 的 V1-8/V1-9 同源）。
4. **未接线/退役代码仍在仓库与打包物里**（#8 的前端侧、`SequencePrepPage`、`web_legacy.py`、`analysis.py`、`job_service.py`）：占用了审查与验证成本，也让"某条缺陷到底可达不可达"变得难以判断。
   → 建议：按 `anti-entropy` 思路决定退役或接线，不要长期悬挂。

## 6. 建议的下一步（按性价比排序）

| 优先级 | 动作 | 依据 |
|---|---|---|
| 1 | 修 2 条 P1：#1 让 `parse_bed` 与校验器共用切分并对失败计数告警；#2 用 `right_start-right_length+1` 取右引物结合窗口 | 均为 `default` 可达、影响科学结论或造成静默数据丢失 |
| 2 | 修 #8（promoter 补 `validate_raw_primer3_args`）、#6/#7（batch 补类型校验，500→422）、#9（promoter payload 补 `coordinate_system`） | 违反已声明的契约，改动小、风险低 |
| 3 | 修 #10（失败不得当 pass）、#12（坐标偏移清零） | 证据诚实与坐标纪律，属仓库硬规则 |
| 4 | 修 #11、#13、#14、#15、#17 | 前端用户可见的正确性缺陷（参数被改写、状态误显、导出串列、化学默认值不一致） |
| 5 | 修 #3（把 genomic 字段补进 `queue_automatic_blast`）、#4（改用 `settings.blastn_bin`） | 让默认路径的特异性分类有意义；**不要**按被证伪的 R1-1 方案"修"，那会引入 off-by-one |
| 6 | 卫生项：#16（构建期删非本平台归档）、#5 的 422、`text-danger`、悬空 `aria-describedby`、退役代码处置 | 打包体积、a11y、可维护性 |

## 7. 未验证项与限制

1. **修复未实施**：本文只做审查（除 §3 末行的文档登记）。所有 `w2r*_*.py`、`v4_*..v7_*.py`、`frontend/src/**/*.review.test.jsx` 均为未跟踪新文件。
2. **`docker build` 未执行**（沙箱无 docker/podman/buildah）：#16 的体积用文件系统求和，机制用移植 moby `patternmatcher` 独立确证，故标 CONFIRMED 但**镜像层未经实测**。
3. **`seqkit` 后端未在本机实测**（本机只有 samtools）。
4. **前端结论绑定当前未提交工作树**（11 个前端文件有未提交改动，另加本轮修复的 1 行）。
5. **Wave 2 未覆盖**：`primer3/web_assets`（构建产物）、vendored C 源码逐行审查、真实浏览器/AT 验证、Docker/跨源运行时、压测与长驻。
6. **仍为每分区 1 次运行**：同 Wave 1，运行方差无法与条件效应分离。

## 8. 交付物索引

| 文件 | 内容 |
|---|---|
| 本文 | 范围、验证统计、32 项确认清单、5 项证伪、系统性模式、修复优先级 |
| `.ai-memory/20260926/ablation/wave2-R{1..6}.md` | 6 份只读审查报告（含逐字源码 / Falsify / Verify） |
| `.ai-memory/20260926/ablation/verify-W2-V{4..7}.md` | 4 份对抗验证报告（含可达性判定与脚本偏差分析） |
| `.ai-memory/20260926/ablation/w2r*_*.py`、`v4_*.py`…`v7_*.py` | 复现脚本（全部 `.venv/bin/python` 可直跑） |
| `frontend/src/**/*.review.test.jsx`（6 个，共 41 条断言） | 前端确认缺陷的 jsdom 回归测试。原为验证器临时文件（`__v3_*` / `__v7_*` / `__w2r5_*`），已改为描述性文件名并加"覆盖缺陷索引"头；同时删除了 2 个与 V7 版本重复的文件（`coordinateRange`、`primerDesignForms`），并修掉 V7 测试里 mock 数据不完整导致的 2 个 unhandled exception |
| `.ai-memory/20260926/ablation/wave2-confirmed-table.md` | 机器生成的确认清单表 |
