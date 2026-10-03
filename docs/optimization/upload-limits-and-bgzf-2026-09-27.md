# 上传限制调高 + BGZF 压缩支持 — 2026-09-27

> 日期：2026-09-27（16:00–17:40）
> 状态：**已实施，全量门禁通过**；未提交（工作树含既有未提交改动）
> 基线提交：`4d18630`（`main`）
> 需求：用户提出"上传限制解除，支持更多压缩文件格式"
> 确认口径（用户选择）：上传上限**开到 8 GiB**；四项限制全部调高；压缩格式**只加 BGZF**；**保留**解压炸弹"解压后总量 + 压缩比"双上限
> 派发方式：每轮写入者一组文件、零重叠；每个单元 TDD 先红后绿；完成后由**独立验证器**对抗验证，验证结论再反哺收口
> 参与单元：6 个实施 agent（A/B/C/D/E + F1/F2 收口）+ 2 个验证 agent（V12/V13）

## 0. 一句话结论

**"解除"按"调高 + 可配置 + 保留安全边界"实施**（字面无限会让这些路径 OOM 或打满磁盘）。新增 **BGZF** 支持并做到**原地随机访问**（不必把整份文件展开成可 seek 载荷，省一倍临时磁盘），同时补上了解压炸弹双上限与"外部比对工具读不了 BGZF"这个功能缺口。
对抗验证：**后端 8/10 CONFIRMED（2 项 PARTIAL）、前端 12/12 VERIFIED、两轮均未发现断言被放宽**；查出并修复了 **1 条 medium-high 静默数据损坏风险（S1）**、**1 条会直接挡掉 8 GiB 的 nginx 数值**、以及 7 条低危缺口。

## 1. 限制数值（应用 / Compose / 反向代理三层已对齐）

| 项 | 旧 | 新 | 说明 |
|---|---|---|---|
| `PRIMER_MAX_UPLOAD_SIZE` | 4 GiB | **8 GiB**（8589934592） | 存储型流式上传上限；同时是全局请求体上限（`RequestBodyLimitMiddleware`） |
| Compose 覆盖值 | 500 MB | **8 GiB** | 原与默认值不一致，现已对齐 |
| `PRIMER_MAX_PARSE_SIZE` | 64 MiB | **256 MiB** | 物化型解析路径上限；**受内存约束，见 §6 预警** |
| `PRIMER_MAX_EXPANDED_SIZE`（新） | — | **8 GiB** | 解压后总字节上限 |
| `PRIMER_MAX_COMPRESSION_RATIO`（新） | — | **200** | 解压后/压缩后 比值上限（压缩后 <1 MiB 不判比值，理由见 §3.2） |
| 前端直传/分片阈值 | 8 MiB | **64 MiB** | 这是"直传 vs 分片"的**策略切换点**，不是安全上限 |
| 前端 header 快速设计 | 8 MiB | **64 MiB** | 客户端内存路径，仍低于后端 256 MiB 解析上限 |
| `MAX_REQUEST_SEQUENCE_LENGTH` | 1,000,000 | **10,000,000** | JSON body 序列文本；`MAX_DESIGN_SEQUENCE_LENGTH` 派生跟随 |
| `MAX_SPECIFICITY_PAIR_PAYLOAD_CHARS` | 1,000,000 | **10,000,000** | 同类 JSON body 上限，保持一致 |

三层对齐已实测：`README.md` / `.env.example` / `docs/operations/{development,capacity-and-runtime,large-files}.md` / `docs/api/openapi.md` / `docs/api/backend-reference.md`（脚本重生成）/ `docker-compose.yml` / `plan.md` 的 Compose 与 nginx 示例 / 前端构建产物 —— 无旧值残留。
`plan.md:204` 的"（默认 4 GiB）"**按 V12 建议保留**：那是历史审计结论的记录，不是当前配置指引。

## 2. BGZF 支持（能力清单）

| 能力 | 实现 | 证据 |
|---|---|---|
| 上传接受 `.bgz`/`.bgzf`（FASTA/GFF3/GTF/BED） | `uploads._GZIP_SUFFIXES`；`.gff3.bgz` → 推断 gff3 | 上传校验与解析器同源 |
| **原地随机访问**（核心收益） | 新增 `primer3/web/genome/bgzf.py`：解析 BGZF 块（gzip + `FEXTRA` 的 `BC`/`BSIZE`），建**紧凑块索引**（建索引**不解压**，只读块头 + `ISIZE`），`BgzfReader` 按窗口只解压覆盖的块 | 84 个原始字节窗口 + 33 个序列窗口与普通 FASTA **逐字节相等**；5000 次读取 RSS 增量 **0.24 MB**（流式而非整体入内存） |
| **不落展开副本** | `_materialize_payload` 对真 BGZF 原地存储 | `.decompressed` 计数 **0**，tmp 零残留；落盘字节 == 上传压缩字节 |
| HTTP 端到端 | `POST /genomes` → 索引 → `GET /region` | 11 个窗口 BGZF == plain == 源序列（含跨块 `position=65000±200`） |
| 容错 | EOF 空 member 存在/缺失、尾部 <12B 碎片、截断、篡改 `BSIZE` | 后两者给**明确错误**，不静默截断 |
| 回退 | 非 BGZF（普通单成员 gzip 命名为 `.bgz`）→ 走既有展开路径 | 有测试钉住 |
| **外部比对工具** | 新增 `bgzf.plain_fasta_for_tools()` contextmanager：非 BGZF **原样返回**（零开销）；BGZF 则**流式**落一份临时纯 FASTA 给 `makeblastdb`/`bowtie-build`，用完即删 | 真实 `makeblastdb` 由 `status="error"` 变为 **`status="ready"`**；真实 `bowtie-build` 同样 ready；普通 FASTA 路径 tmp **零文件** |
| `samtools` 显式后端 | 无需改：htslib 原生读 BGZF | `samtools faidx ref.fa.bgz` 产出的 `.fai` 与 `fasta_stream` 的 BGZF 索引**逐字段相等** |
| 前端 | accept 列表（基因组/注释/参考序列/快速设计）、客户端校验、文案、用户文档 | `accept` 与本地校验**共用同一常量**（避免"宣传了打不开"）；BGZF 分块解压（见 §3.3） |

## 3. 关键设计与理由

### 3.1 为什么 BGZF 值得单独支持
普通 gzip 是**不可随机访问**的流：FASTA 要按坐标随机读取，就必须先把整份文件展开成可 seek 的载荷（临时磁盘翻倍）。BGZF 是**块级 gzip**（每块 ≤64 KiB，块头含 `BSIZE`），可以建块索引后**只解压覆盖目标窗口的块**，因此既省磁盘又省时间。实测：5 MB FASTA → 79 块，落盘仍为压缩字节。

### 3.2 解压炸弹双上限（四条路径全覆盖，且不可绕过）
- 路径：①BGZF 原地块索引总长 ②普通 gzip 展开 ③流式校验 `_validate_claimed_stream` ④`plain_fasta_for_tools`。
- 上限全部从**调用时** `get_settings()` 读取（无硬编码），实测改 env 后行为随之变化。
- 26/26 项对抗测试通过：绝对上限与比值上限都拒绝，且 uploads / tmp / `blastdb/` **零残留**。
- **比值下限 1 MiB 的论证**：deflate 物理最大膨胀实测 **1026×**，故"压缩后 <1 MiB 不判比值"的最坏情况膨胀约 **1.00 GiB**，远低于 8 GiB 绝对上限；**绝对上限在任何大小下始终先生效**。因此下限不是可利用漏洞（V12 独立复核确认）。

### 3.3 前端解压：一个被验证纠正的技术错误（诚实留档）
我在任务书里断言"BGZF 是合法 gzip 流，单个 `DecompressionStream('gzip')` 就够"。**该断言是错的**：真实 BGZF 是**多个 gzip member 的拼接**（数据块 + 强制 28 字节 EOF 空 member），而 WHATWG Compression 规范要求 trailing data 必须报错 → `DecompressionStream` 抛 `Trailing junk found after the end of the compressed stream`（Node v24 实测；[whatwg/compression#76](https://github.com/whatwg/compression/issues/76)）。
实施 agent 用**真实 `bgzip` 产物**推翻了我的断言，我据此裁决改用"**按 `BSIZE` 逐块解压**"方案。最终实现（`frontend/src/shared/lib/sequenceFile.js`）：
- **按内容**判定 BGZF（遍历 `FEXTRA` 子字段找 `BC`，不只看扩展名）；
- BGZF → 按块解压拼接（保持流式）；
- 普通 gzip → 单流；多 member 普通 gzip → 给出**专门提示**（而非通用读失败）；
- **边解压边计数**，解压后超 64 MiB 即中止且**不写入任何文本**；
- `DecompressionStream` 缺失 → 明确报错，**绝不**回退 `file.text()`（那正是原 bug 的失效模式）。

### 3.4 容器：把 multipart 暂存从内存挪到磁盘
放宽到 8 GiB 后，`docker-compose.yml` 原有的两个隐患会变成真问题：
- `tmpfs: [/tmp]` **未设上界**（Docker 默认吃宿主一半内存），而 Starlette 的 multipart 暂存跟随 `TMPDIR`（默认 `/tmp` → RAM）。→ 已设 `TMPDIR=/data/primer-data/tmp`（数据卷磁盘，由 `Settings.ensure_dirs()` 在请求前创建）并把 `/tmp` 显式限制为 `1g`。
- `tests/test_deployment_hardening.py` 已同步并**加强**：断言 `/tmp` 必须带 `size=`、`TMPDIR` 必须指向数据卷 —— 防止将来回退。

### 3.5 S1：索引后原位篡改会静默返回平移序列（已修）
V12 发现（medium-high）：BGZF 随机访问依赖块表累计 `ISIZE`，而 `ISIZE` **不在 gzip 成员 CRC32 覆盖范围内**；索引来源匹配只比 `size`+`mtime_ns`，所以"就地改写中间成员的 `ISIZE` 且还原 mtime"（bit rot、`cp -p`、`rsync -t`）会让索引被误判有效 → 后续读取 HTTP 200 但**序列整体平移**（实测 99 B）。
修法（`fasta_indexer.py` / `fasta_stream.py` / `bgzf.py`）：
1. **索引复用加内容指纹**：索引 `source` 记录存储载荷的 **SHA-256**（复用上传期既有哈希），复用前比对；不一致即重建。旧索引无指纹 → 沿用历史语义（已知残余）。
2. **块表流式校验**：`build_block_index(..., verify=True)` 做一次 O(1) 内存的逐成员解压校验；`BgzfReader(verify=True)` 为**生产读路径默认**。
3. **缓存键加入 `ctime_ns` + `st_ino`**：原位篡改后必然重扫，重扫即校验即报错。
4. 读路径自检：块解压后实际长度 ≠ 记录的 `ISIZE` → 抛明确错误。
**上传路径本来就安全**（逐 member 校验 CRC+ISIZE → 422 零残留），故远程不可利用。

## 4. 门禁（全量）

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m pytest tests/ -q` | **817 passed, 34 deselected**，exit 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed，exit 0 |
| `cd frontend && npm run lint` | exit 0 |
| `cd frontend && npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **45 files / 323 tests passed**，exit 0 |
| `cd frontend && npm run build` | exit 0 |
| `node scripts/sync-web-assets.mjs` + `diff -rq frontend/dist primer3/web_assets` | **IDENTICAL** |

测试数量对账：后端 `763 → 817`（新增 BGZF / 索引完整性 / 比对工具 / 限制契约等）；前端 `288 → 323`。

## 5. 对抗验证成绩单

| 验证器 | 范围 | 结论 |
|---|---|---|
| V12 | 限制数值与三层对齐、BGZF 随机访问、炸弹防护、比对工具、证据链 | **8 CONFIRMED / 2 PARTIAL**，0 断言放宽；查出 S1（medium-high，已修）+ 4 条低危 + 4 条不一致（已处理 3 条） |
| V13 | Header 压缩读取、accept vs 校验、i18n、文档诚实性、同类缺口 | **12/12 VERIFIED**，0 断言放宽；查出 5 条低危缺口（G1/G3/G4/G5 已修，G2 留作残余） |

**"断言是否被放宽"两轮结论都是否**：验证器逐断言审计确认无 `assert True`、无删除拒绝契约、无 mock 被测逻辑；新测试在修复前 HEAD 上是真红（后端 collection ImportError×2 + 8 条行为断言失败；前端 11 failed），既有拒绝性契约被端到端复核保留。

**验证反哺的实施**（不是事前计划的一部分）：
- **S1 → F1**：索引源完整性（§3.5）
- **I1 → 我**：`plan.md` 的 nginx `client_max_body_size 500m` **会直接挡掉 8 GiB**，已改为 `8g` 并把 Compose 示例/说明同步
- **I2 → 我**：容量文档补 256 MiB 解析上限的内存预警
- **I4 → F1**：两个新配置项的专门 env-read 断言
- **G1/G3/G4/G5 → F2**：前端接受 BC 非首位、应用内说明补 BGZF、**同类真 bug**（另两个文本 picker 经"所有文件"选压缩文件会静默乱码 → 抽出共享模块 `sequenceFile.js` 统一解压）、扩展名清单同源
- **G2 留作残余**：多 member 普通 gzip 的错误分类依赖引擎文案，跨浏览器未验证

## 6. 残余风险与未验证（诚实清单）

1. **内存（最重要）**：`PRIMER_MAX_PARSE_SIZE=256 MiB` 使物化型解析路径峰值约为输入 **3 倍**（实测线性：64 MiB→192 MiB、128 MiB→384 MiB），单请求瞬时约 **768 MiB**；256 MiB CSV 批处理叠加 DataFrame 副本约 0.75–1.5 GiB。**2 核 / 4 GB 档位不再安全** —— 已写入 `docs/operations/capacity-and-runtime.md`，需按机型下调或加内存。未做并发压测与 RSS 实测。
2. **`docker build` 未执行**（沙箱无 docker）：`TMPDIR`/tmpfs 改动只做了静态与契约级验证；真实容器端到端 8 GiB 上传与 413 行为未验。
3. **真实浏览器未跑**：前端压缩读取、accept 过滤、多 member 提示均只在 jsdom 验证；jsdom 的 `Blob.stream` polyfill 会先整体读入压缩文件，真实浏览器的磁盘流式路径未覆盖。
4. **多 GB 级实测缺失**：真实 `bgzip` 止于 5 MB/17 块；BGZF 峰值内存为代码级论证 + 「解压块数 ≤2」断言，未测 RSS；块索引不落盘（每进程首读重扫一次）。
5. **`seqkit` 显式后端 + BGZF 未验证**（本机无 seqkit）；`samtools` 路径已实测一致。
6. **前端比后端更宽容**：`bgzf.is_bgzf_bytes` 只读 18 字节头，`XLEN>6` 且 `BC` 非首位时后端**判否**（退回普通 gzip 展开路径，功能正确但失去原地随机访问），前端已按子字段遍历判定。真实 `bgzip` 总把 `BC` 放首位，影响低。
7. **索引完整性对旧索引**：本版本之前生成的索引无 `sha256` 字段，沿用历史 `size`+`mtime` 语义 —— 属已知残余，重建索引即修复。
8. **配额语义**：双上限是"每上传"，无跨请求/跨用户聚合配额（既有语义，非本次引入）。
9. `plan.md:204` 的历史审计文字仍写"默认 4 GiB"（按建议保留为历史记录）。

## 7. 回滚单元

| 组 | 回滚 |
|---|---|
| 限制数值 | `git checkout -- primer3/web/settings.py primer3/web/schemas/common.py primer3/web/schemas/specificity.py docker-compose.yml frontend/src/shared/api/hooks.js frontend/src/shared/components/layout/Header.jsx frontend/src/shared/lib/upload-utils.js frontend/src/shared/lib/i18n.jsx README.md .env.example plan.md docs/operations/*.md docs/api/openapi.md` + 重跑 docgen |
| BGZF 核心 | `git checkout -- primer3/web/storage/uploads.py primer3/web/genome/{fasta_stream,fasta_indexer}.py primer3/web/services/genome_service.py`；删 `primer3/web/genome/bgzf.py`、`tests/test_p1_bgzf.py` |
| 比对工具 | `git checkout -- primer3/web/services/{blast_service,bowtie_service}.py`；删 `tests/test_p1_bgzf_aligners.py`、`bgzf.plain_fasta_for_tools` |
| 索引完整性 | `git checkout -- primer3/web/genome/{fasta_indexer,fasta_stream,bgzf}.py`；删 `tests/test_p1_bgzf_index_integrity.py` |
| 前端压缩读取 | `git checkout -- frontend/src/shared/lib/sequenceFile.js`（删）、`frontend/src/shared/components/layout/Header.jsx`、`frontend/src/features/primer-design/{PrimerDesignPage,SequencePrepPage}.jsx`、`frontend/src/features/results/UsagePage.jsx` |
| 容器加固 | `git checkout -- docker-compose.yml tests/test_deployment_hardening.py` |

## 8. 交付物索引

| 文件 | 内容 |
|---|---|
| 本文 | 口径、数值、能力清单、关键设计、门禁、验证成绩单、残余风险 |
| `.ai-memory/20260926/fixes/LIMITS-A.md`、`BGZF-{B,C,D,E,F1,F2}.md`、`HEADER-D.md` | 7 份实施记录（改动 / 命令 / 红绿证据 / 残余风险） |
| `.ai-memory/20260926/ablation/verify-BGZF-V{12,13}.md` | 2 份对抗验证报告（含 S1 复现与 5 条前端缺口） |
| `tests/test_p1_bgzf.py`、`tests/test_p1_bgzf_aligners.py`、`tests/test_p1_bgzf_index_integrity.py` | 后端回归测试（BGZF 访问 / 比对工具 / 索引完整性） |
| `frontend/src/shared/lib/sequenceFile.js` | 前端共享压缩读取（BGZF 分块 + 普通 gzip + 上限 + 明确报错） |
| `frontend/src/**/*.review.test.jsx` | 前端回归测试（含 `HeaderCompressed`、`BgzfAccept`、`SequenceFilePick`、`UsagePage`） |
