# 2026-10-18（第 2 轮）独立审计发现的 5 项缺陷 — 修复与验证

> 基线：`main` @ `0d7c117` + 既有未提交工作树。来源：独立只读审计（另一 subagent）针对上传/索引/任务执行器/导出等此前未独立审计的模块。
> 本轮修复其中 5 项并关闭 1 项文档契约不一致；不改变 Tm/3′/评分/坐标/上传限额/内容寻址语义。

## 汇总

| # | 严重度 | 缺陷 | 修复位置 | 状态 |
|---|---|---|---|---|
| 1 | 中 | 给不存在的 genome 上传注释返回 200，并"制造"一个以注释文件为载荷的假 genome | `genome_service.add_annotation_stream` 先解析存在性（404、零写入）；`uploads.get_path` 不再把 `.gff/.gff3.gz/.gtf/.bed/.json/.fai` 等 sidecar 当载荷 | 已修复 |
| 2 | 中 | `fasta_index.json` 原地截断写入；崩溃/并发构建留下半截 JSON，区域读取变成不透明 500 | `fasta_stream.save_index` 改为同目录临时文件 + fsync + `os.replace`，失败清理临时文件 | 已修复 |
| 3 | 中 | CSV/TSV/XLSX 导出把 `left_strand`/`right_strand` 的 `+`/`-` 加 `'` 前缀，破坏两条链列（单字符 `@` 同样） | `export_service._escape_spreadsheet_formula`：仅「恰好是 `+`/`-`/`@`」的单字符不转义；`= @ \t \r` 开头或长度 >1 的 `+/-` 仍转义 | 已修复 |
| 4 | 中 | 基因组索引任务只带 `file_hash`，删除排除注册表识别不到；删除可与运行中的索引并发，索引读到 `FileNotFoundError` | `genome/references.py` 识别 `file_hash`（内容寻址下与 `genome_id` 等价，显式 `genome_id` 仍优先） | 已修复 |
| 5 | 低–中 | 同内容重复发布时先 `unlink()` 再 move，读者存在「载荷短暂消失」窗口 | `uploads` 新增 `_replace_file_atomically`：同设备 `os.replace`，跨设备在目标目录内暂存后替换；两条写入路径删除预 unlink | 已修复 |
| 6 | 低 | SSE 终帧文档示例含 `result`，实现与回归测试明确不含（结果从 `GET /jobs/{id}` 获取） | 修正 `docs/api/openapi.md` 示例与说明（代码/测试不动） | 已关闭（文档） |
| 7 | 低（推测） | `get_genome_info` 在「读版本」与「写缓存」之间遇到删除，会以 `None == None` 永久缓存已删除 genome 的元数据 | 两处缓存写入都要求 `disk_version is not None`（读分支另加 `meta_path.exists()`） | 已加固 |

## 复现（审计阶段实际执行，修复前）

1. `POST /api/v1/genomes/eeee…/annotations`（GFF3）→ 200，随后 `GET /api/v1/genomes` 出现 `{"name":"genes.gff3","indexed":false}`；
   `get_path` 的目录扫描 fallback 把注释当载荷。
2. 写入中途截断 `fasta_index.json` → `GET /genomes/{id}/region` → 500，traceback 落在 `json.load`。
3. 导出任意一对：CSV 出现 `'+, '-`；XLSX 单元格 `"'-"`/`"'+'"`。
4. `registry.readers(<index job 的 file_hash>)` 为空；删除在索引任务运行期间返回 200，随后索引抛 `FileNotFoundError`。
5. 两条写入路径在 replace 前 `stored_path.unlink()`。
6. 文档示例与 `to_status_dict()`/`tests/test_jobs_sse.py` 不一致。

## Red → green（各修复方的失败证据摘要）

- #1 修复前新测试文件 **13 failed / 15 passed**（未知 id 断言 200 而非 404；`get_path` 返回 `genes.gff3`/`regions.csv`/`meta2.json`）；修复后 **33 passed**。修复前用旧实现进程内还原实测：POST 未知 id → 200 + `list_genomes` 出现 `genes.gff3`；修复后 404 `not_found`、目录不存在、`uploads` 树为空。
- #2 修复前 3 个新测试中 **2 failed**（部分写入后旧索引变成 `JSONDecodeError`；`os.replace` 原子发布测试因无 `os` 属性失败）；修复后 3 passed，重复 5 次均通过。
- #3 修复前 **4 failed / 68 passed**（CSV/TSV/XLSX 链列带 `'`，单字符 `@` 被转义）；修复后 **72 passed**。
- #4 修复前（用旧键元组）registry 断言 `None != hash`、执行器级 `readers == {}` 且 DELETE 返回 200；修复后 4 项新测试通过。
- #5 修复前两条路径的新测试均报 `the live payload was deleted before its atomic replacement`；修复后通过，且 `Path.unlink` 插桩证明目标文件未被预先删除。
- #7 修复前两个 delete-window 场景 `DID NOT RAISE NotFoundError`；修复后确定性通过（monkeypatch `_metadata_file_version`）。

## 验证命令（修复方与 Lead 的定向结果）

```bash
cd /mnt/data02/T25ronglin/code/primer
# 基因组/上传（注释 404、get_path、原子替换、缓存）
.venv/bin/python -m pytest tests/test_genome_annotation_requires_genome.py tests/test_upload_chunk_api.py \
  tests/test_upload_storage_batch_persistence.py tests/test_p1_upload_complete_async.py \
  tests/test_repeat_annotation_api.py tests/test_genome_delete_concurrency.py -q -rs -o addopts=''
# 110 passed, exit 0
# 原子索引
.venv/bin/python -m pytest tests/test_fasta_indexer.py tests/test_p1_bgzf_index_integrity.py -q -rs -o addopts=''
# 41 passed, exit 0
# 导出
.venv/bin/python -m pytest tests/test_services.py tests/test_export_formula_escaping.py -q -rs -o addopts=''
# 72 passed, exit 0
# 删除排除
.venv/bin/python -m pytest tests/test_genome_delete_concurrency.py tests/test_genome_registry_pressure.py -q -rs -o addopts=''
# 20 passed, exit 0
# 上传 IO
.venv/bin/python -m pytest tests/test_upload_io_passes.py tests/test_upload_chunk_api.py \
  tests/test_upload_storage_batch_persistence.py tests/test_p1_upload_complete_async.py tests/test_p1_bgzf.py -q -rs -o addopts=''
# 79 passed, exit 0
.venv/bin/python -m ruff check primer3 tests   # All checks passed! exit 0
```
（全量后端与前端门禁结果见主验证记录，由 Lead 统一执行。）

## 回滚单元

每项「产品修复 + 新回归测试」独立：`genome_service.py`+`uploads.py`+`test_genome_annotation_requires_genome.py`（#1/#5/#7 同属上传/基因组存储，可整组回滚）；
`fasta_stream.save_index`+`test_fasta_indexer.py`（#2）；`export_service.py`+`test_export_formula_escaping.py`（#3）；
`references.py`+`test_genome_delete_concurrency.py`（#4）；`docs/api/openapi.md`（#6 文档）。
上传 IO 哈希融合是独立回滚单元（见 `../evidence/2026-10-18-upload-io/`）。

## 残留 / 未验证

- 注释写入与删除之间仍有非原子窗口：删除恰好落在「存在性检查通过」与「发布」之间可留下仅含注释的孤儿目录（库不可见、后续 404，但占盘）。彻底关闭需与删除引用注册表联动。
- 分块上传 finalize 任务（只带 `upload_id`，完成后才得到 hash）与内置资源安装任务（只带 `resource_id`）仍不在删除排除范围内。
- `get_genome_info` 仍存在 `meta_path.exists()` 与 `open()` 之间元数据消失的窄竞态（本轮只修永久陈旧缓存）。
- 原子替换的跨设备分支仅代码审查，未在双文件系统上实测；Windows 上打开中的文件可能阻塞替换（平台限制，未验）。
- 导出单字符例外是刻意的窄规则：恰好为 `+`/`-`/`@` 的用户文本不再转义；Excel/LibreOffice 真实运行未验（openpyxl 回读）。
- 原子索引没有目录 fsync，掉电持久性未保证；`load_index` 对外部损坏文件仍抛原始 `JSONDecodeError`（错误映射不在本任务）。
