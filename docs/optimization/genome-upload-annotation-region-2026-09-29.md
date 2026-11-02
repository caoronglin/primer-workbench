# 基因组上传/解压、注释类型与引物区间 — 设计方案（待确认）

> 日期：2026-09-29
> 状态：**部分实施**（2026-10-18 复核）：
> - 2026-10-02 已完成共享区间解析、批量目标/排除多区间及校验；
> - 上传 IO：G1（校验/哈希融合）、G2（拼装增量哈希）、G3（gzip 单遍展开）已完成（见第 2/6 轮性能记录）；**G4（前端分片串行）已于 2026-10-18 完成**（大文件有界 4 并发，小文件保持串行）；
> - 注释类型：G5（protein 族 kind/标签/独立色调）与 G6（`translation`/`phase` 属性标签）已于 2026-10-18 补齐，G7（feature type 筛选 UI）已存在；
> - 注释浏览器交互：2026-10-18 在真实 Chromium + B73 上验证了「模板→坐标设计→提取区域→上下文图渲染」链路，并于第 29 轮验证特性加载（5 个）与点击详情对话框；
> - 上传/注释浏览器交互仍开放。
> 新范围和消融记录见 [扩展设计](genome-extension-ablation-2026-10-02.md)。
> 基线提交：`4d18630`（工作树非干净，含尚未提交的异步 finalize 改动）
> 需求原文（所有者，2026-09-29）：
> 「优化基因组上传和解压功能；支持更多注释类型，比如说 CDS、protein 等注释；优化引物设计时的三个区间，可以支持直接设置范围，而不是单个点」

---

## 0. 已澄清口径（所有者在澄清轮次中已选定，本稿按此设计）

| 议题 | 已选定 |
|---|---|
| protein 注释来源 | **GFF3/GTF 中的 CDS、polypeptide/protein feature 与属性**（不新增 `.faa`/`.pep`，不新增 GenBank 解析） |
| protein 注释语义 | **只做 feature 与属性的展示/筛选**；本轮**不从 CDS 翻译蛋白序列** |
| 三个区间的输入方式 | **以 `start-end` 为主输入格式并明确端点语义**；`start,length` 继续兼容 |
| 普通 `.gz` 策略 | **保留现有展开兼容**，大文件推荐 BGZF（与现实现一致，不改策略） |

---

## 1. 现状取证

### 1.1 上传与解压：真实缺口是 IO 遍数与前端串行

已完成的部分（无需重做）：`POST /uploads/{id}/complete` 已是 202 + 单个 finalize+index 作业；
分片 4 MiB；BGZF 原地随机访问；FASTA 校验器 538–589 MiB/s。

`UploadStorage._complete_upload_locked`（`primer3/web/storage/uploads.py:1355-1448`）的实际字节流：

| # | 步骤 | 位置 | 4 GiB 未压缩 | 1.19 GiB `.gz`（→4.09 GiB） |
|---|---|---|---|---|
| 1 | 拼装分片 → `final` | `:1366-1373` | 读 4 GiB，写 4 GiB | 读 1.19，写 1.19 |
| 2 | `_sha256_file(final)`（仅当客户端传 `expected_sha256`） | `:1388` | 读 4 GiB | 读 1.19 |
| 3 | `_materialize_payload` | `:1399` | 未压缩**零拷贝**（直接返回 `raw_path`） | 解压：读 1.19，写 4.09 |
| 4 | `_validate_path(payload)` | `:1402` | 读 4 GiB | 读 4.09 |
| 5 | `_sha256_file(payload)` | `:1409` | **再读 4 GiB** | **再读 4.09** |
| 6 | `shutil.move` | `:1422` | 同盘 rename（无拷贝） | 同盘 rename |
| | **合计** | | **读 16 GiB / 写 8 GiB** | **读 11.75 GiB / 写 5.28 GiB** |

缺口：

- **G1｜同一份 payload 被独立读两遍**：`:1402` 校验与 `:1409` 哈希都是整份顺序读，可合并为一遍。
- **G2｜拼装与哈希分离**：`:1368-1373` 拼装时未增量哈希，第 2 步为此再整份读一遍。
- **G3｜`.gz` 三遍**：解压落盘 → 校验读 → 哈希读（`:1399` → `:1402` → `:1409`）。
- **G4｜前端严格串行**（2026-10-18 已修复）：`uploadGenomeInChunks` 对超过 8 个分块的上传使用**有界 4 并发**，
  4 GiB / 4 MiB 不再有 1024 次串行往返；≤8 个分块保持串行以保持既有顺序语义。

> 上述遍数是按代码路径推导的上界口径，**不是实测值**；实施时须用 §2.1 的计数断言与前后计时验证。

### 1.2 注释类型：解析与 API 已完备，缺口在前端分类与筛选

已完备（无需新增解析或格式）：

- 解析层接受**任意** feature type：`gff_parser.py:122` / `:185` 直接取 GFF/GTF 第 3 列。
- 属性**全量保留**：`uploads.py:701-758` 三个 `parse_*_attributes` 都是任意 `key=value` 进 dict，
  因此 `protein_id`、`translation`、`Parent`、`phase`、`exception` 均已入库。
- API 已支持筛选：`GET /genomes/{genome_id}/features`（`api/v1/genome.py:487-501`）已有
  `type`（alias `feature_type`）、`seqid`、`search`、`min_length`、`max_length`、`strand`、
  `start`/`end`、`page`/`page_size`、`include_ancestors`、`track`。
- 前端 hook 已透传：`useGenomeFeatures`（`hooks.js:641-656`）已接受 `featureType`。

缺口：

- **G5｜`featureKind()` 无 protein 族**（2026-10-18 已补齐）：新增 `protein` kind（`polypeptide`/`protein`/
  `mature_peptide`/`signal_peptide`）与 `design.contextProtein` 标签；自定义注释轨道仍按 track 分组，配色沿用默认。
- **G6｜属性标签缺 `translation`/`phase`**（2026-10-18 已补齐）：`ANNOTATION_ATTRIBUTE_LABEL_KEYS` 新增
  `translation` 与 `phase` 的中英文标签。
- **G7｜前端没有任何按 feature type 筛选的 UI**：`grep -rn feature_type frontend/src` 无命中；
  后端与 hook 的能力没有被界面用起来。

### 1.3 三个区间：主输入语法已存在，但**批量页与设计页语义冲突**

`PrimerDesignPage.jsx:139-160` 的 `parseRegions` 已经支持两种语法：

- `start,length`（`:143`、`:145-148`）
- `start-end`（`:144`、`:149-153`，接受 `-` / `–` / `—`）→ 归一为 `{start, length: end - start}`

且已支持 `;`/`；` 多区间、`invalid` / `outOfBounds` 判定（`:157-158`）与 `[start,end)` 预览
（`RegionInputFeedback`，`:162-172`）。**缺口是文案**：`i18n.jsx:261-263` 三个 placeholder 仍只教 `start,length`。

**G8（本次发现的真实缺陷）**：`BatchPage.jsx:258-263` 是第二份独立实现，把 `-`、`,`、空白
一律当分隔符（`item.split(/[-,，\s]+/)`），返回 `[start, length]`：

| 用户输入 | 设计页（`PrimerDesignPage`） | 批量页（`BatchPage`） |
|---|---|---|
| `100,150` | `{start:100, length:150}` → `[100,250)` | `[100,150]` → `[100,250)` ✅ 一致 |
| `100-250` | `{start:100, length:150}` → `[100,250)` | `[100,250]` → **`[100,350)`** ❌ 冲突 |

批量页这对数字由 `batch_service.py:167-168` **原样**写入 Primer3 `SEQUENCE_INCLUDED_REGION`
（Primer3 语义为 `start, length`），所以差异会真实改变设计结果。此外 `BatchPage.jsx:277`
只取 `included[0]`，多区间被丢弃。

---

## 2. 方案

### 2.1 需求一：上传与解压

| 编号 | 改动 | 风险 | 预期收益 |
|---|---|---|---|
| A1 | `_validate_path` 增加可选 digest 出参（或新增 `_validate_and_hash`）：在既有 8 MiB 整块流水线里顺带 `hashlib.update` | 低 | 省 1 遍 payload 全量读（4 GiB 路径 −25% 读） |
| A2 | 拼装循环（`:1368-1373`）内对每个分片增量 `sha256`，取代 `:1386-1396` 的整份重读 | 低 | 省 1 遍 `final` 全量读 |
| A3 | `.gz` 解压流式化：解压块边写边校验边哈希，免去 `.decompressed` 的二次读 | 中 | 1.19 GiB `.gz` 路径读量 11.75 → 2.38 GiB |
| A4 | 前端分片改为**有限并发**（建议 2） | 中 | 摊掉 1024 次串行 RTT |
| A5 | BGZF 原地路径保持不动 | — | — |

A1/A2/A3 的硬约束：**校验判据一字不改**（沿用 G1 那次的整块 `bytes.translate` 分类器，
状态机、错误文案、行号、records、碱基集逐字节保留），并保留"旧实现作 oracle"的差分测试
（`tests/test_p1_fasta_validator_equivalence.py`）。

A4 的依据：服务端 `_write_chunk_locked` 按 `chunk_index` 落**独立文件**，天然顺序无关；
现有的重试/退避/取消语义不变，进度按"已完成字节数"汇报而非"已发出字节数"。
需要实测：服务端写锁粒度、SSD 顺序写退化、HTTP/1.1 每源 6 连接上限。

验收（实施时）：

- 计数断言：用带计数的流包装器断言「payload 在 finalize 内只被顺序读一遍」。
- 差分：新旧校验路径同语料 0 分歧（扩展既有等价测试）。
- 计时：4 GiB 真实文件 finalize 前后对比，**P50/P95、≥3 次**，不用单次最快值。
- 前端：并发上传单测——顺序无关、分片失败重试不重复计进度、取消仍只 DELETE 一次。

### 2.2 需求二：注释类型（CDS / protein）

| 编号 | 改动 | 位置 |
|---|---|---|
| B1 | `featureKind()` 新增 `protein` 族：`/polypeptide\|protein\|mature_peptide\|signal_peptide\|chain\|domain/`；`cds` 保持独立（有 phase 语义） | `GenomeContextPanel.jsx:24-34` |
| B2 | i18n 新增 kind 标签与属性标签：protein 族 kind、`translation`（长值截断 + 可展开）、`phase` | `i18n.jsx` zh/en 各一份，不用 `defaultValue` |
| B3 | 为 protein 族在图例/配色表中给定颜色 | `GenomeContextPanel.jsx` |
| B4 | 注释面板新增**类型筛选器**，驱动 `useGenomeFeatures({featureType})` | `GenomeContextPanel.jsx` + 新端点 |
| B5 | 父子链路在 protein 族下确认：`CDS → mRNA → gene` 与 `protein_id ↔ CDS` 关联展示 | `annotationParentIdentifiers`（`:117-128`）已能推断，需补测试 |

B4 需要决策类型列表来源：

- **(a) 后端新增 `GET /genomes/{id}/features/types`** → 返回 `[{type, count}]`（推荐：准确、
  含未加载页的类型、可复用 `feature_store` 的分区清单）。
- (b) 前端从已加载页聚合 → 只反映当前页，会漏类型，**不推荐**。

明确不做：**不从 CDS 翻译蛋白序列**。`translation` 只作为**已有属性**展示；缺失时显示 "—"，
绝不静默推导，也不把它渲染成"蛋白序列"证据（遵循 AGENTS.md 的证据诚实条款）。

验收：类型直方图端点测试（空注释 / 多 type / track 过滤）；`GenomeContextPanel` review 测试——
protein 族归类、`translation` 展示、筛选切换后的查询参数、**无 `translation` 时不得出现任何推导序列**。

### 2.3 需求三：引物设计三个区间

| 编号 | 改动 | 位置 |
|---|---|---|
| C1 | 把 `parseRegions` 抽成**单一真源**共享模块（如 `shared/lib/regions.js`），两页共用 | 沿用 G4 抽 `sequenceFile.js` 的既有做法 |
| C2 | 修批量页语义：`100-250` → `{start:100, length:150}`，与设计页一致 | `BatchPage.jsx:258-263`（只改前端解析；`batch_service.py:167` 的 Primer3 `[start,length]` 契约不动） |
| C3 | 主输入改 `start-end`：三个 placeholder 换成 `start-end` 示例，并新增一行 hint 说明「0-based，`end` 为半开区间 `[start,end)`；`start,length` 仍兼容」 | `i18n.jsx:261-263` + 面板文案 |
| C4 | 批量页多区间支持 | **建议不在本轮**（需扩 `shared_included_region` 契约，另立设计） |
| C5 | 跨页一致性守卫测试：同一字符串在两页产出同一 `{start, length}` | 新增前端测试 |

验收：共享模块单测（两种语法、`-`/`–`/`—`、`;`/`；`、空值、非法、越界、`end <= start`）；
跨页一致性测试；批量页 `100-250` 端到端确认 Primer3 收到 `[100,150]`；i18n zh/en 双份。

---

## 3. 需所有者拍板

1. **A4 并发度**：建议 2（保守）；取 3 需先测服务端写锁与浏览器连接上限。
2. **B4 类型列表来源**：新增 `/features/types` 端点（推荐）还是先复用已有计数数据？
3. **C4 批量页多区间**：本轮是否一并支持？（建议不在本轮。）
4. **A3 `.gz` 流水线化**：收益最大（读量 −80%）但动到解压路径，需要更重的差分验证；本轮做还是另立？
5. **实施批次**：三项是否拆成三个独立批次（各自门禁 + 独立提交）？建议拆。

---

## 4. 本稿的取证方式与未验证项

- 所有 file:line 来自当前工作树（含未提交改动），已逐条 `read`/`grep` 确认。
- §1.1 的 IO 遍数是**代码路径推导**，非实测；实施时必须按 §2.1 的计数断言与计时复核。
- 未启动服务、未做浏览器端到端；本稿不含任何运行时结论。
- 本稿**未实施任何代码改动**（仅新增本文档）。
