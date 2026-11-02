# 代码审查消融实验（nwafu/DeepSeek-V4.1-Flash）— 2026-09-26

> 日期：2026-09-26（22:05–22:33）
> 状态：**已执行并有验证记录**；37 项发现全部经独立对抗验证 CONFIRMED，**其中 5 项 P1 已修复**（见 `p1-fixes-2026-09-26.md`），32 项 P2/P3 为已知遗留
> 基线提交：`4d18630`（`main`，工作树非干净：11 个前端源文件修改 + `primer3/web_assets` 重新生成）
> 模型：`nwafu/DeepSeek-V4.1-Flash`（全部 5 个审查 arm 与 3 个验证器同模型，唯一变量为上下文条件）
> 机器：Linux HPC20D509（共享容器，Python 3.14.6，Node v24.19.0）
> 原始产物：`.ai-memory/20260926/ablation/`（arm-{A..E}.md、verify-{V1,V2,V3}.md、复现脚本）

## 0. 一句话结论

在 8 个高风险文件上做单变量上下文消融：**没有任何单一上下文配置足够**（arm 间 Jaccard 0.059–0.400），
但**"项目契约"条件把 P1 密度从 11% 提到 33% 并独占了 2 个 P1**，**"契约 + 依赖图谱"组合独占了最关键的单点 P1**；
"既有审计账本"对新发现的边际产出最低（独有 1 项）。最终 37 项发现 **37/37 通过对抗验证**，
其中 **P1 五项**，含一个已复现的执行器**真死锁**、一个**静默返回错误序列**的 FASTA 读取、以及三个**坐标系/证据诚实**违规。

---

## 1. 消融设计（先冻结后执行）

设计文件 `.ai-memory/20260926/ablation/DESIGN.md`。

**目标集（5 个 arm 完全一致，8 文件 ≈ 7.8k 行）**

| 层 | 文件 | 行数 |
|---|---|---|
| 后端 | `primer3/web/services/design_service.py` | 1996 |
| 后端 | `primer3/web/workers/executor.py` | 1445 |
| 后端 | `primer3/web/storage/uploads.py` | 1148 |
| 后端 | `primer3/web/services/design_specificity_workflow.py` | 431 |
| 后端 | `primer3/web/genome/fasta_stream.py` | 320 |
| 后端 | `primer3/web/settings.py` | 253 |
| 前端 | `frontend/src/features/primer-design/GenomeContextPanel.jsx`（未提交修改） | 1419 |
| 前端 | `frontend/src/features/results/QualityReviewPage.jsx`（未提交修改） | 786 |

**单变量条件**

| Arm | 条件 | 相对 A 的增量 |
|---|---|---|
| A | baseline：仅源码 + 通用工程判据，禁读仓库文档 | — |
| B | A + 项目契约（`AGENTS.md`；`pi-agent-optimization-contract.md` §3） | 项目不变量 |
| C | A + 既有审计账本（`plan.md` §0/§1；`remaining-gaps.md`），逐条标 `Prior:` | 先验问题清单 |
| D | A + 依赖图谱（6 个后端文件 2 跳导入闭包，`graph-arm-d.txt`） | 结构依赖 |
| E | B + C + D 全开 | 三者组合 |

**统一约束**：审查型（只读，不改跟踪源码）；每条须有 `path:line` + 逐字原文 + **证伪尝试** + `Verify:`；
宁少勿滥；允许读目标文件的直接依赖与对应单测。

**指标**：原始发现数、严重级分布、独有发现数、arm 间 Jaccard、验证后确认率。

---

## 2. 消融结果

### 2.1 产出量

| Arm | 原始发现 | P1 | P2 | P3 | 独有簇 | 其中 P1 | 报告体积 |
|---|---|---|---|---|---|---|---|
| A (baseline) | 18 | 2 | 7 | 9 | **9** | 0 | 48 KB |
| B (契约) | 9 | **3** | 4 | 2 | 5 | **2** | 31 KB |
| C (审计账本) | 10 | 1 | 4 | 5 | 1 | 0 | 32 KB |
| D (依赖图谱) | 11 | 1 | 3 | 7 | 3 | 0 | 31 KB |
| E (B+C+D) | 13 | **3** | 5 | 5 | 5 | **1** | 32 KB |

61 条原始发现 → 按 `(file, line±25)` 聚类为 **35 簇**；**只有 1 簇被全部 5 个 arm 命中**
（`fasta_stream.py` 行内空白导致错读）。

### 2.2 重叠矩阵（Jaccard）

| | A | B | C | D | E |
|---|---|---|---|---|---|
| A | — | 0.130 | 0.286 | 0.167 | 0.200 |
| B | | — | 0.133 | **0.059** | 0.111 |
| C | | | — | 0.267 | **0.400** |
| D | | | | — | 0.158 |
| E | | | | | — |

**读数**：重叠普遍很低（0.06–0.40）。B 与 D 几乎不重叠（0.059）——契约镜头盯坐标与证据诚实，
图谱镜头盯跨模块契约与资源所有权，两者指向前端/后端**不同缺陷类**。C 与 E 重叠最高（0.400），
因为 E 含 C 的条件，且 C 主要是"确认已知"。

### 2.3 结论（对应事前假设）

- **H0（上下文无用）被否**：条件确实改变产出结构。B 的 P1 密度 3/9=33%，A 为 2/18=11%。
- **H1（每组件正收益）部分成立**：B 与 D 各有专属命中；**C 对"新发现"几乎零边际**（独有 1 项，
  且其 10 条里 1 条自标 `dup-of`）——账本的价值在**抑制重复上报**，不在发现新问题。
- **H2（组合优于单组件）不严格成立**：E 独占了最关键的单点 P1（`boundary_protection` 开关失效），
  但 **E 完全漏掉了 B 独占的 2 个 P1**（`design_service.py:1184` 倒挂坐标、`GenomeContextPanel.jsx:725` 越界候选）。

### 2.4 方法学局限（必须声明）

1. **每 arm 仅 1 次运行**。E 是 B 的超集上下文却漏掉 B 的 2 个 P1，说明差异**至少部分来自运行方差**，
   不能全部归因于上下文。结论应读作"这些条件各自值得打开"，而非"某条件因果性更好"。
2. 目标集是**刻意挑选的高风险切片**，不外推到全仓分布。
3. 严重级由 agent 判定 + 验证器复核 + captain 抽检，非同行评议。
4. 工作树非干净（11 个前端文件未提交），前端结论绑定当前工作树。

**推荐配置（给后续使用）**：`契约 + 依赖图谱` 作为默认条件；`审计账本` 仅用于结果标注 `dup-of` 以抑制重复；
**不要只跑一个 arm**——按 2.2 的低重叠，单 arm 会漏掉 40% 以上的确认项。

---

## 3. 对抗验证（Wave 3）

3 个独立验证器（同模型、只读）对 35 簇展开为 37 个待验证项，要求**先证伪**，并优先给可执行证据。

| 验证器 | 范围 | 结果 |
|---|---|---|
| V1 | 后端正确性 / 坐标 / 证据诚实（11 项） | CONFIRMED 11，REFUTED 0，UNCERTAIN 0 |
| V2 | 并发 / 资源 / IO / 配置（16 项） | CONFIRMED 16，REFUTED 0，UNCERTAIN 0 |
| V3 | 前端渲染 / a11y / 交互（10 项） | CONFIRMED 10，REFUTED 0，UNCERTAIN 0 |

**合计 37/37 CONFIRMED**，31 项附可执行复现（`verify_v1_repro*.py`、`v2_repro_*.py`、`__v3_*.test.jsx`）。

验证器对原报告的 4 处修正（已采纳）：
1. `V1-8` 措辞修正：取消被吞成引擎失败**成立**，但"取消后继续跑另一个引擎"**不成立**——第二个引擎的
   `check()` 会再次抛错并被跳过（复现显示 `BLAST.check` 未被调用）。
2. `V1-10` P2 → **P3**：缓存清空只造成重复计算，无错误结果（`_END_STABILITY_CACHE` 有 `is runner` 身份校验）。
3. `V3-1` P1 → **P2**：夹取/丢弃/不渲染全部实证，但无数据损坏，且有"全丢"兜底。
4. `V3-2` 定为 **P2**（原 A 判 P3、B 判 P1）。

**Captain 独立复核**（不依赖子 agent）：`fasta_stream` 空格错读（纯 Python 与 samtools `.fai` 两条后端均复现）；
`line_width=0` 随机读退化（29,999,999 bp 远端读 0.153 s vs 0.0001 s，**~2600×**）；
`boundary_protection` 非 dict 形态（确认前端 `PrimerDesignPage.jsx:1114` 传 `null`）；
死锁前提（亲自核对 `executor.py:547 self._condition = threading.Condition(self._lock)`，
一度误判为"仅延迟"，被 V2 的线程栈复现纠正）。

---

## 4. 确认问题清单（37 项，全部 CONFIRMED）

### P1（5 项，建议本轮修）

| # | 位置 | 问题 | 证据 |
|---|---|---|---|
| 1 | `primer3/web/genome/fasta_stream.py:117-127,229-247` | 校验层接受 FASTA 行内空格/Tab，读取按"第 j 碱基=第 j 字节"取偏移 → **静默返回错位且截短的序列**；纯 Python 与 samtools `.fai` 两条后端均复现 | V1-1 / captain 复现 |
| 2 | `primer3/web/services/design_service.py:1184-1208` | 单引物/探针模式缺 RIGHT/INTERNAL 时坐标默认 `(0,0)` → 输出 `right_genomic_start > right_genomic_end` 的倒挂区间，探针无 `internal_genomic_*` | V1-2（`pick_left_only` RG 1002>1001） |
| 3 | `primer3/web/services/design_service.py:1389-1396` | `boundary_protection` 只在 dict 形态生效；前端"关闭"时传 `null` → `settings={}` → `enabled=True`，**UI 开关完全失效**；目标贴模板边缘时直接抛 `ValidationError` 使设计失败 | V1-3（captain 核对前端 `:1114`） |
| 4 | `primer3/web/services/design_service.py:1570-1584,1719-1725` | `strict_bases_only` 默认删非 ACGTN，染色体坐标却按 strict 索引 + offset 输出 → 含简并碱基时坐标整体漂移；同响应 `template_sequence` 与 `metrics.sequence_length` 相差 1 | V1-4（真实 API 复现） |
| 5 | `primer3/web/workers/executor.py:1028,1042,636,655,1351-1353` | **真 AB-BA 死锁**：`_condition` 即 `_lock`（`:547`），持锁路径 `_persist → cleanup_expired` 等 `_history_cleanup_lock`，而并发清理线程持该锁等 `_lock`。整个执行器停止接纳/调度 | V2-1（6 线程压测抓到互等线程栈） |

### P2（16 项）

| # | 位置 | 问题 |
|---|---|---|
| 6 | `design_service.py:817-819,876-886,899` | 高危 3′ 候选被 fallback 放回 `selected`，却仍计入 `high_thermo_rejected_count`，元数据自相矛盾 |
| 7 | `design_specificity_workflow.py:263-291` | `cancellation_token.check()` 抛的 `AppError` 被 `except Exception` 吞成 `errors[engine]` |
| 8 | `executor.py:899-930` | 取消分支不写 `job.result`/`job.error`，已完成结果被丢弃 |
| 9 | `uploads.py:1126-1136` | `cleanup_old` 不持每上传锁 `rmtree`，与在途上传竞争（实测 `FileNotFoundError`） |
| 10 | `uploads.py:1030,1051-1053` | 载荷文件名恰为 `meta.json` 时被清单覆盖 |
| 11 | `executor.py:604-625` | 历史头只读前 16 KiB，`progress.message` 超限的记录永不清理 |
| 12 | `executor.py:1305-1317` | 结果已 gzip 归档，但 `job.result` 永不释放（内存常驻） |
| 13 | `uploads.py:67-72` | `_sanitize_filename` 可产出 461 字节名 → `ENAMETOOLONG` + staging 泄漏 |
| 14 | `uploads.py:233-296` | 逐字节 Python FASTA 校验 **10.28 MB/s**（3 GB ≈ 5 分钟） |
| 15 | `uploads.py:934-941` | 最终哈希比较大小写敏感（分片比较不敏感），不匹配即 rmtree 整个上传 |
| 16 | `uploads.py:1030-1033` | `exists()` + `unlink()` TOCTOU，并发同内容上传确定性报错 |
| 17 | `GenomeContextPanel.jsx:725-748,790` | 越界候选被静默夹取、窗外候选被丢弃不计数、`out_of_bounds`/`statusReason` 从不渲染 |
| 18 | `GenomeContextPanel.jsx:1339` | hover 给不存在的右引物编造区间（实测 tooltip 含 `R chr1:1–1`） |
| 19 | `GenomeContextPanel.jsx:613` | 转录本截断到 12 无依据无隐藏计数（实测 13 gene → 12 框） |
| 20 | `QualityReviewPage.jsx:766-777` | "全部通过"唯一文案落 else 分支，渲染 `XCircle text-destructive` |
| 21 | `QualityReviewPage.jsx:745-751` | 唯一漏传 `score` 的 MetricCard → 后端 0.95 渲染成 50% 黄色条 |

### P3（16 项）

| # | 位置 | 问题 |
|---|---|---|
| 22 | `design_service.py:59-95,1566` | 进程级 thermo 缓存按请求整体清空，并发设计互相清缓存 |
| 23 | `fasta_stream.py:104-105` | 上传校验接受 `> name`，`index_fasta` 却抛 `Duplicate seq_2` |
| 24 | `design_service.py:655-673` | 截断证据 + `product_count>1` 先 hard-fail 而非 `not_screened` |
| 25 | `design_service.py:349-360,692,723` | `_bowtie_target_score` 仅测试调用；`specificity_conflict` 恒 `False` |
| 26 | `uploads.py:1138-1148` | `_write_meta` 非原子，截断后分片上传不可恢复 |
| 27 | `settings.py:249-253` | `get_settings()` 无缓存，实测 1.02 ms/次 |
| 28 | `settings.py:201-204` | `Settings(thermo_cache_size=…)` 被 `extra="ignore"` 静默吞掉（→10000） |
| 29 | `settings.py:24-32,165-166` | `parents` 中间目录留 0755（叶子 0700）；`seqtols` 拼写别名 |
| 30 | `fasta_stream.py:166-167` | `save_index` 非原子写，截断即 `JSONDecodeError` |
| 31 | `executor.py:1351-1355` | 每次终态持久化全量 glob 历史目录（9.4 ms / 305 文件） |
| 32 | `executor.py:1116-1125,1146` | 无 owner 的 job 对所有 owner 可见；HTTP 恒传 owner → 无主 job 对浏览器不可见 |
| 33 | `QualityReviewPage.jsx:402-407` | 导出未挂 anchor 且同步 revoke，与 `GenomeContextPanel` 做法不一致 |
| 34 | `GenomeContextPanel.jsx:466,965` | `aria-describedby` 指向未挂载的 tooltip |
| 35 | `QualityReviewPage.jsx:43-48` | `metricColor` 两分支逐字重复，与 `scoreToTier` 阈值冲突 |
| 36 | `QualityReviewPage.jsx:105-109` | `formatPositiveDg(null)` 渲染 `+0.00 kcal/mol` |
| 37 | `QualityReviewPage.jsx:248,706` | `t()` 忽略 `defaultValue`；缺 `quality.overclamped` → 原始 key 上屏 |

**系统性问题（非单点）**：以上 5 个 P1 有 4 个**完全没有测试**。`tests/test_web.py` 的 34 个测试
（含 `test_design_endpoint_applies_boundary_protection`）带 `legacy` 标记，被 `addopts = -m 'not legacy'`
**默认排除**；`tests/test_boundary_protection_size.py` 只传 `{"enabled": True}`，从不传 `None`/`False`。
建议把 `test_web.py` 的边界/坐标用例迁出 legacy 或补非 legacy 版本。

---

## 5. 复现与验证证据

| 证据 | 命令 / 位置 | 结果 |
|---|---|---|
| 基线 ruff | `.venv/bin/python -m ruff check primer3 tests` | exit 0 |
| 基线 pytest | `.venv/bin/python -m pytest tests/ -q` | **649 passed, 34 deselected**, 100 s |
| 空格 FASTA 错读 | `.ai-memory/20260926/ablation/repro_fasta_spaces2.py` | 均匀含空格 40 bp：`[0:10]` want `ACGTACGTAC` got `ACGTACGTA` |
| samtools `.fai` 同样错读 | `repro_fai_spaces.py` | 两条后端均 `MISMATCH` |
| 随机读退化 | `repro_fasta_perf.py` | `line_width=0` 远端读 0.153 s vs 0.0001 s（~2600×） |
| V1 复现 | `verify_v1_repro{,2,3,4,5}.py` | 11/11 CONFIRMED |
| V2 复现 | `verify-V2.md` + v2 线程/FS 脚本（含 `dl_2.txt` 线程栈） | 16/16 CONFIRMED |
| V3 复现 | `__v3_quality.test.jsx`、`__v3_context.test.jsx`（jsdom，8 tests 全绿） | 10/10 CONFIRMED |
| 聚类/Jaccard | `.venv/bin/python .ai-memory/20260926/ablation/aggregate.py` | 35 簇、矩阵、独有产出 |

---

## 6. 未验证项与已知限制

1. **修复未实施**：本文只做审查，未改任何被 git 跟踪的源码。`__v3_*.test.jsx`、`repro_*.py`、
   `verify_v1_repro*.py` 均为未跟踪新文件。
2. **死锁未在真实运行时压测**：V2-1 以线程栈抓到互等，但未在 HTTP 层跑长时压测复现。
3. **前端结论绑定当前未提交工作树**；`primer3/web_assets` 处于重新生成的未提交状态，未纳入审查目标。
4. **未覆盖**：`primer3/web_assets`（构建产物）、`primer3/analysis.py`、`web_legacy.py`、`services/*`
   其余模块、`genome/` 其余文件、Docker/Compose 运行时。全仓扩展扫描（原计划 Wave 2）尚未执行。
5. **单次运行**：见 §2.4，arm 间差异含运行方差。
6. **未做浏览器/真实 AT 验证**：V3-4（悬空 `aria-describedby`）实际影响取决于辅助技术时序。

---

## 7. 交付物索引

| 文件 | 内容 |
|---|---|
| 本文 | 设计、消融指标、验证结论、37 项确认清单 |
| `.ai-memory/20260926/ablation/DESIGN.md` | 冻结的消融设计与验收口径 |
| `.ai-memory/20260926/ablation/arm-{A,B,C,D,E}.md` | 5 个 arm 原始报告（含 `Falsify:` / `Verify:`） |
| `.ai-memory/20260926/ablation/verify-{V1,V2,V3}.md` | 3 份对抗验证报告（verbatim + 复现） |
| `.ai-memory/20260926/ablation/aggregate.py` | 聚类与 Jaccard 复算脚本 |
| `.ai-memory/20260926/ablation/graph-arm-d.txt` | arm D 使用的依赖闭包 |
