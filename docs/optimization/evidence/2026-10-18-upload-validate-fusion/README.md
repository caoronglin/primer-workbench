# 2026-10-18 上传解压 IO 第二步：把格式校验合并进解压（扩展载荷零额外读）

> 基线：`main` @ `0d7c117` + 既有未提交工作树。前置记录：[上传哈希融合](../2026-10-18-upload-io/README.md)。
> 不改变上传限额、格式校验语义、压缩炸弹上限、内容寻址、分片/失败清理语义与科学判据。

## 变更

非 BGZF gzip 展开路径原先为：解压写 `*.decompressed`（顺带哈希）→ `_validate_path` 重新打开扩展载荷完整读一遍做格式校验。
本轮新增 forward-only 的 `_ExpandedPayloadStream`：校验器直接读**解压中的同一字节流**，每个解压字节只被
预算检查、写盘、SHA-256 各一次；校验器提前停止时 `finish()` 继续排干并写盘/哈希，保证存储载荷完整。
两个入口（`_complete_upload_locked` 分块上传、`save_stream` multipart）都走融合路径；普通明文与真 BGZF 原地路径**不变**。

关键等价性处理：
- 校验调用等价于 `_validate_plain_claimed_stream(finished_payload, stored_filename, None, format_hint)`（去 gzip 后缀后不可能再声明 gzip）。
- 扩展预算按 1 MiB 解压块计账，与旧循环的检查点一致，错误数值/消息不变。
- **错误优先级保持**：旧顺序是「先完整解压，再校验」，因此尾部损坏/超预算优先于前缀格式错误；融合实现遇到校验错误时先
  `finish()` 排干剩余流，让尾部故障照样先抛，再抛原格式错误。
- 4 个校验器确认只用 `read`/`readline`（`seek` 会抛 `UnsupportedOperation`，有测试钉住）；读到多少都不会漏写/漏哈希。

## 等价性与测试

- A/B 等价探针（`.tool-tmp/upload-validate-fusion/equivalence_probe.py`，已附）：33 种载荷形状 × 2 入口 × 3 预算环境 =
  **198 checks / 0 mismatches**，比较返回 dict、存储字节、异常类型/消息/状态码/错误码/详情与残留文件。覆盖合法/非法
  FASTA（空、仅头、无序列、非法碱基、头部前数据、小写、注释、>1 MiB 行）、BED、GFF3/GFF/GTF（含 `##FASTA`）、
  无格式声明 gzip、MIME 仅 gzip、多成员 gzip、截断/损坏/非 gzip、真 BGZF/损坏 BGZF、极小预算与比例预算。
- 回归：`tests/test_upload_io_passes.py` 等 6 个上传/基因组文件 **156 passed**；额外安全网 473 passed / 1 skipped。
  与变更前模块对照，新测试 **21 failed / 29 passed**，融合后 **50 passed**。
- `ruff check primer3 tests`：All checks passed。

## 基准（真实，warm page cache）

数据与前置记录相同：未压缩 135,420,043 B（sha256 `aea0ea2e…78d851`），gzip 47,512,329 B（ratio 2.85），seed 20261018，
60 bp 行；`save_stream` 入口；交替运行，warmup 2–3。

| | 扩展载荷读取量 | 读/写 open 次数 | 写入量 | P50 | P95 |
|---|---:|---:|---:|---:|---:|
| 变更前（n=15） | 135,420,061 B = **1.0000 遍** | 2 / 1 | 135,420,043 B | 965.6 ms | 1149.3 ms |
| 变更后（n=15） | **18 B = 0.0000 遍** | **1** / 1 | 135,420,043 B | 926.5 ms | 1059.5 ms |
| 合并 n=40 配对 | — | — | — | 944.9 → **911.6 ms** | 1412.5 → **1059.5 ms** |

配对中位优势 **41.8 ms**（bootstrap 95% CI 31.9–54.7，约占融合版 P50 的 4.6%）；40 对中 35 对融合版更快。
存储 SHA-256 与存储字节在全部 40 次 trial 中完全一致。确定收益是**消除一次 135,420,043 B 的完整载荷读**；
本机 warm page cache，且背景有负载，**不主张磁盘吞吐或冷缓存收益**。

## 复现

```bash
# 目标测试
.venv/bin/python -m pytest tests/test_upload_io_passes.py tests/test_upload_chunk_api.py \
  tests/test_upload_storage_batch_persistence.py tests/test_p1_upload_complete_async.py \
  tests/test_p1_bgzf.py tests/test_genome_annotation_requires_genome.py -q -rs -o addopts=''
# 等价探针（需先按脚本头部说明准备数据；脚本与 uploads_baseline.py 快照已在本目录）
.venv/bin/python docs/optimization/evidence/2026-10-18-upload-validate-fusion/equivalence_probe.py
# 基准（数据写在脚本同目录 data/ 与 scratch/，不要提交大文件）
.venv/bin/python docs/optimization/evidence/2026-10-18-upload-validate-fusion/benchmark_upload_io.py --trials 15
```

原始结果：`results-fused.json` / `results-fused-n25.json` / `bench-n25.log` / `equivalence-results.json`；数据指纹 `data-meta.json`。

## 未验证 / 边界

- 普通（未压缩）与真 BGZF 载荷仍由 `_validate_path` 读一遍（BGZF 不会被展开成第二份副本；这是设计而非回退）。
- 压缩流中段损坏抛出的 `zlib.error` 仍未包装（与变更前一致），该路径的暂存目录清理也未改变。
- `_materialize_payload` 保留为「不校验的 5 元组契约」，已无生产调用方，仅测试钉住。
- warm page cache、单机；未做跨文件系统/BGZF 大文件/冷缓存的收益声明。
- 回滚单元：`primer3/web/storage/uploads.py` + `tests/test_upload_io_passes.py`；无迁移、无持久化格式变化。
