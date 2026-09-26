# A3 特异性功能缺口分析（粘贴模板 → 特异性检测 / 保存为模板）

- 日期：2026-09-26
- 状态：已实施（read-only 分析，未改代码）
- 基线提交：`e203250`（docs: reconcile plan §7/§11 …）
- 范围：仅分析，遵循 brief「Read-only、每条结论带 path:line、不改源码」

---

## 1. 现状

### 1.1 用户在哪里粘贴模板序列

| 位置 | 文件:行 | 说明 |
|---|---|---|
| 特异性检查页（本地检查卡片） | `frontend/src/features/specificity/SpecificityPage.jsx:657-668` | `spec.templateSeq` 文本框，placeholder「粘贴模板 DNA 序列…」，用于本地单引物/引物对特异性扫描 |
| 引物设计页（单） | `frontend/src/features/primer-design/PrimerDesignPage.jsx:1336-1353` | `register("sequence")` 设计模板文本框，`id="design-sequence"`，placeholder `sequence.placeholder` |
| 序列预处理页 | `frontend/src/features/primer-design/SequencePrepPage.jsx:184-190` | 「DNA 序列」文本框，`value={sequence}` |

基因组/本地数据导入**不支持粘贴原始序列**：
- 模板库（Template Library = 基因组库）只能**文件上传**：`primer3/web/api/v1/genome.py:38`（`POST /genomes` multipart FASTA）与 `primer3/web/api/v1/genome.py:76`（`POST /uploads` 分块上传），二者都先经 `_validate_fasta_upload`（`primer3/web/api/v1/genome.py:23`）校验 FASTA。
- 本地数据目录仅**只读目录扫描**：`primer3/web/api/v1/local_data.py:9`（`POST /local-data/catalog`）→ `catalog_local_data`（`primer3/web/services/local_data_service.py:31`），无写路径。

### 1.2 后端特异性能力

- `POST /api/v1/specificity/local`（`primer3/web/api/v1/specificity.py:71-88`）：根据请求体自动分流
  - 单引物 → `SpecificityService.check_local_single(primer, template, max_mismatches)`（`primer3/web/services/specificity_service.py:144`）
  - 引物对 → `SpecificityService.local_check(template, pairs, max_mismatches)`（`primer3/web/services/specificity_service.py:220`）
- 基因组级引擎：`POST /specificity/blast`（`specificity.py:120`）、`POST /specificity/bowtie`（`specificity.py:147`）依赖已索引的 `genome_id`。

### 1.3 前端特异性接线

- Hooks：`useLocalSpecificity`（`frontend/src/shared/api/hooks.js:469`）、`useLocalPairSpecificity`（`hooks.js:480`）。
- 特异性页：单/对两种模式，`localMode` 切换（`SpecificityPage.jsx:629`），`runCheck` 调 `specMutation`/`localPairMutation`（`SpecificityPage.jsx:357-386`）。
- 设计页：`useLocalPairSpecificity`（`PrimerDesignPage.jsx:503`）；当 `screen_specificity && !selectedGenomeId` 且设计出候选后，用**设计页粘贴的模板**（`sequence: cleaned`）跑本地对特异性（`PrimerDesignPage.jsx:1060-1066`）。

---

## 2. 需求映射矩阵

需求原文：「加入特异性检测，粘贴的『模板序列』也可以进行特异性检测，也可以保存称为模板，他可能就是一个质粒。」

| 需求 | 当前支持 | 缺口 |
|---|---|---|
| (a) 对粘贴的模板序列做特异性检测 | 部分支持。设计页在「设计后 + 勾选 screen_specificity + 未选基因组」时对粘贴模板跑**引物对**本地特异性（`PrimerDesignPage.jsx:1060-1066`）；特异性页有独立「本地检查」模板框（`SpecificityPage.jsx:657`）支持单/对 | ① 设计页只支持**引物对**、且必须**先出设计结果**，无法对粘贴模板**直接/单引物**检测；② 特异性页的模板框与设计页粘贴的模板是**两份独立 state**，需二次粘贴；③ 无「粘贴模板 → 一步检测」入口 |
| (b) 把粘贴序列保存为可复用模板 | **不存在**。Preset 只存 Primer3 参数（`primer3/web/repositories/preset_repository.py:309` `create_preset` 只写 `global_args`/`template_type`，不存序列）；模板库=基因组库只能文件上传（`genome.py:38/76`）；本地数据目录只读（`local_data_service.py:31`） | 缺「粘贴序列 → 存为模板（进模板库/可被 BLAST/Bowtie 复用）」的**后端端点 + 前端入口** |
| (c) 质粒语义 | 本地扫描把模板当**线性字符串**（`_find_binding_sites`，`specificity_service.py:67`）线性滑动 | 环状质粒跨起点（origin）的扩增子不会被检出；无 `circular` 标记 |

结论：核心缺的是 **(b) 保存为模板**（完全缺失）+ (a) 的**直达入口/单引物补全**；(c) 属语义边界，列为待确认。

---

## 3. 最小实现方案（文件级）

### 3.1 后端（新增「粘贴序列 → 模板」能力，复用基因组索引管线）

1. `primer3/web/schemas/genome.py` — 新增 `SequenceTemplateCreateRequest`：
   - `name: str`（展示名，非空）
   - `sequence: str`（ACGTN/IUPAC，长度上限复用 `MAX_REQUEST_SEQUENCE_LENGTH=1_000_000`，`primer3/web/schemas/common.py:12`）
   - 可选 `circular: bool = False`（先落盘、暂不参与特异性扫描）
2. `primer3/web/api/v1/genome.py` — 新增 `POST /genomes/from-sequence`（放在 `upload_genome`（`genome.py:38`）旁）：
   - 清洗序列（复用 `sequence_service.clean_sequence`）
   - 包装为单 contig FASTA 字节（`>name\nsequence\n`）
   - `UploadRepository.save_file(name + ".fa", fasta_bytes, "text/plain")`（`upload_repository.py:65`）→ 得到 `file_hash`
   - 提交 `index_genome` 任务（镜像 `upload_genome` 的 `executor.submit`，`genome.py:58-67`，`dedupe_key=f"genome-index:{file_hash}"`），返回 `{genome_id, index_job}`
   - 首次元数据 `name` 需传入（当前 `index_genome` 的 `name` 默认取 `fasta_path.name`，`genome_service.py:494`），可在保存前预写 `genome_meta.json` 的 `name` 或给 `index_genome` 增加 `name` 参数
3. `primer3/web/services/genome_service.py` — 可选：新增 `save_sequence_as_genome(name, sequence)` 薄封装（调用 `save_file` + 提交索引），或直接放在 API 层。

> 说明：质粒 = 单 contig FASTA，`index_genome`（`genome_service.py:451`）与 BLAST/Bowtie 索引（`_prepare_specificity_indexes`，`genome_service.py:415`）已支持单条序列，无需新索引类型。

### 3.2 前端

4. `frontend/src/shared/api/hooks.js` — 新增 `useSaveTemplate`（`useUploadGenome`（`hooks.js:327`）旁）：`mutationFn: ({ name, sequence }) => apiClient.post("/api/v1/genomes/from-sequence", { name, sequence })`；`onSuccess` 使 `useGenomes`（`hooks.js:247`）失效。
5. `frontend/src/features/specificity/SpecificityPage.jsx` — 在本地检查模板框（`SpecificityPage.jsx:657`）旁加「保存为模板」按钮：读取 `templateSeq`（清洗后）→ 弹名称输入（或直接用序列 ID）→ `useSaveTemplate`。
6. `frontend/src/features/primer-design/PrimerDesignPage.jsx` — 在序列文本框（`PrimerDesignPage.jsx:1336`）旁加同款「保存为模板」按钮，保存 `cleaned`。
7. `frontend/src/shared/lib/i18n.jsx` — 新增 `spec.saveAsTemplate` / `design.saveAsTemplate` 等中英文字段。

### 3.3 测试

8. 后端：`tests/test_specificity_biology.py`（本地扫描已有用例）之外新增 `tests/test_genome_from_sequence.py`（或并入现有 genome API 测试）：
   - 空序列 / 非 DNA 字符 / 超长（>1MB）被拒
   - 正常序列 → 返回 `genome_id` + `index_job.job_id`，`list_genomes` 可见，`name` 正确
   - 相同序列去重（`file_hash` 一致，`dedupe_key` 复用）
9. 前端：hooks 单测（`useSaveTemplate` 请求体）+ `SpecificityPage.test.jsx`/`PrimerDesignPage.test.jsx` 的保存按钮交互（mock `useSaveTemplate`）。

### 3.4 直接检测补全（可选，低成本）

10. `PrimerDesignPage.jsx` 增加「对粘贴模板检测（单引物/对）」入口：把设计页 `cleaned` 作为 `templateSeq` 传入 `useLocalSpecificity`/`useLocalPairSpecificity`（复用 `hooks.js:469/480`），消除二次粘贴。属 UX 补全，非 (b) 的阻塞项。

---

## 4. 验收口径

- **保存**：在特异性页或设计页粘贴一段质粒/模板序列 → 「保存为模板」→ 模板库（`#/genome`）出现该条目，`useGenomes` 刷新可见；保存后可直接被 `POST /specificity/blast`、`/specificity/bowtie` 选用（`genome_id` 有效）。
- **检测**：同一粘贴模板，无需二次粘贴即可（至少）跑本地引物对/单引物特异性，返回 `binding_sites`/`reports`（`specificity_service.py:205/322`）。
- **回归**：`not_screened`/`unavailable`/`truncated`/失败证据不得显示为「通过」（AGENTS.md 硬约束）；特异性阈值、Tm 模型、3′ 规则不得改动。
- **坐标**：本地单引物检测输出 1-based 显示坐标（`to_display_coordinates`，`specificity_service.py:170`）；保存为模板后进入基因组管线，坐标口径沿用 FASTA/基因组侧约定，不得混用。

---

## 5. 风险

1. **坐标系统**：粘贴模板在「本地检测」是 0-based 半开扫描后 +1 显示（`specificity_service.py:170-171`）；保存进模板库后走基因组/BLAST/Bowtie 的坐标口径。跨功能复用同一序列时必须保留各自显式口径，不得隐式换算。
2. **大小上限**：`MAX_REQUEST_SEQUENCE_LENGTH=1_000_000`（`schemas/common.py:12`）对质粒（~3–15 kb）足够，但保存端点必须显式套用，避免绕过设计模板上限（`MAX_DESIGN_SEQUENCE_LENGTH`，`schemas/design.py:23`）。
3. **去重**：内容哈希 `file_hash` 作为 `genome_id`（`upload_repository.py:74-120`），索引任务 `dedupe_key=f"genome-index:{file_hash}"`（`genome.py:62`），重复保存同序列自动去重；名称仅展示（`rename_genome`，`genome.py:202`）。
4. **持久化格式**：复用 FASTA + `genome_meta.json`（`genome_service.py:325-337`）；需保证粘贴保存时 `name` 正确落盘（`index_genome` 默认取 `fasta_path.name`，`genome_service.py:494`），否则展示名为临时文件名。
5. **质粒 vs 基因组语义**：当前本地/基因组特异性均按线性处理（`_find_binding_sites`，`specificity_service.py:67`），环状质粒跨 origin 的产物会漏检；`circular` 语义需单独设计（旋转扫描/双端拼接），本方案**不实现**，列为待确认。

---

## 6. 待确认

1. 「保存为模板」应进**模板库（基因组库）** 还是新建独立「模板」概念？本方案复用基因组库（最小改动），但 UI 上质粒会与基因组混列，是否需要 `kind`/`template_type` 区分标签。
2. 是否要求**环状质粒**跨 origin 的特异性检测（当前线性模型不覆盖）。
3. 保存入口覆盖范围：仅特异性页，还是设计页 + 序列预处理页都要（本方案给三处，成本低）。
4. 粘贴模板检测是否要求**单引物模式**从设计页直达，还是仅复用现有特异性页即可。
5. 模板命名是否复用 FASTA header（`>name`）还是强制用户输入展示名。
