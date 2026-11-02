# 基因组上传失败：诊断与修复 — 2026-09-27

> 日期：2026-09-27（21:15–22:15）
> 状态：**已修复，全量门禁通过，服务已重启并端到端验证**；未提交
> 触发：用户报告"基因组上传会失败"，上传对象为 `Ntabacumvar_NtaSR1v1.0.fa.gz`（1.19 GiB 压缩 → 4.09 GiB / 4748 条序列）
> 方法：从**运行中的服务日志与磁盘状态**取证据 → 定位根因 → 修复 → 端到端验证 → 重启服务

## 0. 结论先说

1. **那个基因组其实已经成功进库了**：`Ntabacumvar_NtaSR1v1.0.fa`，4.09 GiB / 4748 sequences / 4.32 Gb / GC 38.21% / `indexed=true`（samtools 1.24，`.fai` 与 `blastdb` 均已生成），区域读取正常。UI 报"失败"是**客户端侧**的表现。
2. **上传"失败"有三个真实根因，均已修复**：最终一步同步耗时 440 秒（校验器 9.9 MiB/s）→ 客户端等不住；分片被中断时服务端抛未捕获 `ClientDisconnect`（500）；前端**任何**失败都会 `DELETE` 整个上传（把已传的 1.19 GiB 全部作废）。
3. 修复后实测：`complete` **440 s → 5.73 s**（同规模端到端）；分片断连 → 干净 499，不再有 ASGI 500；瞬时失败不再毁掉上传。

## 1. 证据链（先取证据，不猜）

### 1.1 服务日志：440 秒的 `complete`
```
WARNING [primer3.web] Slow request: POST /api/v1/uploads/0393912b-.../complete took 440.375s
```

### 1.2 磁盘状态：分片与暂存完好，但记录状态仍是 uploading
`primer-data/tmp/66c75289-.../` 内有 **305 个分片 + `meta.json`（status=uploading）**，以及
`final`（1,277,578,049 B = 声明大小）与 `final.decompressed`（4,394,304,347 B）。→ 说明流程已走到 `_materialize_payload`（解压）之后。

### 1.3 真异常：未捕获的 `ClientDisconnect`（不是超时）
```
File "primer3/web/api/v1/genome.py", line 160, in upload_chunk
    staged_path, _size = await stage_request_limited(request, storage.tmp_dir, ...)
File "primer3/web/upload_limits.py", line 30, in stage_request_limited
    async for chunk in request.stream():
File "starlette/requests.py", line 251, in stream
    raise ClientDisconnect()
starlette.requests.ClientDisconnect
ERROR:    Exception in ASGI application
```
→ 用户重试产生的多个 upload id（`0393912b` / `25afe1c1` / `45b7a686` / `66c75289`）都对应这条路径。

### 1.4 量化根因：校验器 9.9 MiB/s
对磁盘上那份 4.09 GiB 解压件直接计时：
```
处理 400 MiB 用时 40.38 s → 9.9 MiB/s
外推 4.09 GiB: 423s          ← 与日志里的 440 s 吻合
```
`_validate_fasta_stream` 是**逐字节 Python 循环**，该文件有 **72,037,148 行**。这正是 Wave 2 审查已确认（V2-7）但当时**未修**的遗留项。

### 1.5 被证据否掉的假设（如实记录）
- ❌ "前端超时后 DELETE 导致记录消失"：`uploads/{id}` 本来**没有 GET 路由**，之前的 404 只代表路由不存在；且 `DELETE` 会 `rmtree` 整个目录，而目录与 `meta.json` 都在。
- ❌ "磁盘满"：数据盘 13 TB 可用。
- ❌ "字符校验拒绝"：全量扫描显示最长行 98、只有大小写碱基与 header 中的普通字符，2 个空行也被容忍 → 校验**会通过**。
- ❌ "最终哈希大小写不匹配"：前端 `complete` **不传哈希**（`post(..., null, ...)`），所以本次不是它触发（但该缺陷确实存在，已顺手修）。

## 2. 修复

| # | 根因 | 修法 | 文件 |
|---|---|---|---|
| 1 | `_validate_fasta_stream` 逐字节循环（9.9 MiB/s → 4 GiB 需 423 s） | 重写为 **8 MiB 块 + `bytes.translate` 256 项码表整块分类**（等长码流 ⇒ `find(0xFF)` 直接给出非法字节位置、`count` 计行、`rfind` 找最后 LF），仅 `>`/`;`/非法字节落 Python 分支；状态机、错误文案、行号、`records`、碱基集**逐字节保留** | `primer3/web/storage/uploads.py` |
| 2 | 分片 body 被中断 → 未捕获 `ClientDisconnect` → ASGI 500 | `stage_request_limited` 显式 `except ClientDisconnect`（清理 `.chunk-request-*.part` 后重抛）；`upload_chunk` 捕获并返回 **499**（不记成功、不留垃圾、分片可重发） | `primer3/web/upload_limits.py`、`primer3/web/api/v1/genome.py` |
| 3 | 最终哈希比较大小写敏感（V2-8） | 两边 `.lower()`，与分片级一致 | `primer3/web/storage/uploads.py` |
| 4 | 前端**任何**失败都 `DELETE` 整个上传（瞬时抖动即让 1.19 GiB 作废）；分片无重试；`complete` 无阶段提示 | 只有 `AbortError`/`signal.aborted`（用户取消）才 DELETE；分片最多 3 次重试（仅 network/5xx/429，4xx 不重试）；重试回传已提交进度不归零；`complete` 前发 `phase:"finalizing"`，UI 显示不确定态进度与阶段文案 | `frontend/src/shared/api/hooks.js`、`GenomeWorkspace.jsx`、`i18n.jsx` |

### 2.1 性能实测（同机）

| 输入 | 修复前 | 修复后 | 倍率 |
|---|---|---|---|
| 真实 4.09 GiB 基因组（4748 条） | 423 s（外推；同机复测 9.9 MiB/s） | **7.44 / 7.58 / 7.64 / 7.79 / 8.54 s**（538–589 MiB/s） | ~50× |
| 同文件前 128 MiB（同次对比） | 12.886 s = 9.9 MiB/s | 0.238 s = 537.5 MiB/s | 54.1× |
| 合成 32 MiB | 9.0 MiB/s | 450.9 MiB/s | 50.2× |
| 极端碎片化（73.6k × 200 bp） | 10.4 MiB/s | 173 MiB/s | 16.6× |

### 2.2 语义等价性（这是本次最关键的验证）
新测试 `tests/test_p1_fasta_validator_equivalence.py` 内**保留旧实现的逐字节版本**（`git show HEAD:` 原文）作 oracle，差分断言"返回值相同 **或** 异常类型+消息完全相同"：
- 40 条定向语料 × 块大小 {1,2,3,5,7,13,64,1024} + 1500 随机 + 750 结构化 + 1 MiB/8 MiB 跨块布局；
- 另做一次性 5 万例 + 优化后 3 万例全字节表模糊 → **0 分歧**。
- 覆盖：CRLF、行内 Tab/空格、`;` 注释（行首/header 前/记录间/序列行内非法）、空 header、连续 header、序列早于 header、非法碱基（`X`/`*`/数字/非 ASCII/多字节）、大小写混排、超长行、跨块边界、空文件、只有 header、只有注释、单字节、`\x00`。

## 3. 验证

### 3.1 端到端（真实 HTTP、真实分片、真实索引）
`.ai-memory/20260926/ablation/e2e_upload_proof.py`（合成约 1 GiB 基因组，走完整 chunked API，事后清理）：
```
[local]    raw=0.93 GiB  gz=296 MiB
[init]     upload_id=ade93d53… chunk_size=4 MiB (0.02s)
[chunks]   74 chunks / 296 MiB in 1.9s (154 MiB/s)
[complete] HTTP 200 in 5.73s          ← 修复前同规模约 100 s
[index]    indexed=True after 18s
[region]   HTTP 200 readable=True
[cleanup]  已删除测试基因组与本地临时文件（库已还原为 3 个基因组）
```

### 3.2 门禁
| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m pytest tests/ -q` | **1196 passed, 1 skipped, 34 deselected**，exit 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed，exit 0 |
| `cd frontend && npm run lint` | exit 0 |
| `cd frontend && npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **46 files / 332 tests passed**，exit 0 |
| 断连实测（临时 uvicorn 实例 :8137，跑完即杀） | `Exception in ASGI application` 0 次、Traceback 0 次 |

### 3.3 数据清理
- 已回收冗余人 6.5 GB 暂存（sha256 与已注册载荷**逐字节一致**：`dd3af60f…`，即 `genome_id`）→ `primer-data/tmp` 6.8 G → 285 M。
- 用户当前那次上传（`45b7a686`，71/305 分片）**未动**。
- 库内 3 个基因组全部 `indexed=True`，重启后区域读取回归通过。

## 4. 服务状态

`bash-618`：`primer3.web:main`，绑定 **0.0.0.0:8000**，数据目录 `primer-data/`，`/api/v1/ready` 全 true。
访问：http://127.0.0.1:8000 · http://10.133.20.92:8000

## 5. 尚未修（如实登记）

1. **`complete` 仍是同步请求**（可长达数十秒）。校验器已从 423 s 降到 ~8 s，但 4 GB 上传的"拼装 + 解压 + 校验 + 哈希"总和仍在几十秒量级，仍受客户端耐心约束。彻底的解法是把 finalize 做成后台作业 + 进度轮询（未做，属设计变更）。
2. **`Storage.get_genome_dir()` 无条件 `mkdir`**（`uploads.py:1566`，docstring 写着 "create if needed"）→ **任何**读取不存在 genome id 的请求都会留下空目录 `uploads/<id[:2]>/<id>`。已用证据复现（`GET /genomes/bbbb…` → 404 且新增空目录）。属 P3 整洁性问题（不影响 `list_genomes`：它 glob `genome_meta.json`）。建议修法：`get_genome_dir(..., create=False)` 作默认，写入路径显式 `create=True`；因调用点较多需逐点审计，**本轮未改**，仅清理了探测产生的空目录。
3. **`PrimerDesignPage` 走同一上传 hook 但未透出 `finalizing` 阶段**，且失败文案回退英文默认串（该文件不在 G2 的允许清单内）。
4. **`complete` 期间刷新/关闭页面仍视为用户取消** → DELETE 分片（前端无法区分"点取消"与"页面卸载"）。
5. **`ClientDisconnect` 未在运行中的服务上复测**（用等价临时实例验证，以免污染 `primer-data/`）。
6. 本次所有改动**未提交**。

## 6. 回滚单元

| 组 | 回滚 |
|---|---|
| 校验器加速 + 哈希比较 | `uploads.py` 具名 hunk：码表常量 + `_build_fasta_codes` + `_validate_fasta_stream` 函数体 + `_complete_upload_locked` 的 `.lower()` |
| 断连处理 | `upload_limits.py` 的 `ClientDisconnect` import+branch；`genome.py` 的 `JSONResponse`/`ClientDisconnect` import + `upload_chunk` 的 try/except |
| 前端重试与取消语义 | `frontend/src/shared/api/hooks.js` + 3 个 i18n 键 + `GenomeWorkspace.jsx` 阶段透出 + `hooks.test.jsx` 断言 |
| 测试 | 删除 `tests/test_p1_fasta_validator_equivalence.py`、`frontend/src/shared/api/uploadRetry.review.test.jsx` |

> 注意：`uploads.py` / `genome.py` 内含他人未提交改动（BED/GFF 文法、promoter design），**回滚请按具名 hunk，勿整文件 checkout**。
