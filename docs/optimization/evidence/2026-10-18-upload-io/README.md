# 2026-10-18 上传解压 IO：把扩展载荷的第二次整读合并进解压

> 基线：`main` @ `0d7c117` + 既有未提交工作树；未改变上传限额、格式校验、压缩炸弹上限、内容寻址、分片与失败清理语义。
> 数据与脚本来自本机实测；大文件与临时目录**未**纳入版本控制，本目录只保存脚本、输入指纹与结果 JSON。

## 变更

`UploadStorage._materialize_payload` 在把非 BGZF gzip 展开到 `*.decompressed` 时同步计算 SHA-256，并把摘要返回给
`_complete_upload_locked` / `save_stream`。此前这两个调用方在展开完成后用 `_sha256_file()` 把整个扩展载荷**再读一遍**求 `file_hash`。
现在扩展路径只做「解压写盘 + 逐块哈希」，第二次整读被消除；`file_hash` 与被删除的旧实现逐字节相同（测试用独立 `hashlib.sha256`
复核，且内容寻址去重、`created_directory`、`compressed_file_size`、`raw_file_hash`、BGZF/普通直通分支均不变）。
`_sha256_file` 保留为测试参考实现，生产路径不再调用。

## 输入与机器

| 项 | 值 |
|---|---|
| 未压缩大小 | 135,420,043 B（~129.15 MiB），60 bp 换行 FASTA |
| 未压缩 SHA-256 | `aea0ea2e14c7c8c8856376c424dfa008c869c91720defec319580e993878d851` |
| gzip 大小 / SHA-256 | 47,512,329 B / `91126b3f748f5888f83f631381457dfb12aed4ea8fb629ce18887480e9bb23a4` |
| 压缩比 | 2.85（配置上限 200） |
| 机器 | AMD EPYC 7763 64-core，Linux 7.0.0-38 x86_64 / glibc 2.43，Python 3.14.8，本地 ext4 |

## 结果

| 版本 | 扩展载荷读取量 | P50 / P95 |
|---|---:|---:|
| 变更前（独立运行，n=9） | 270,840,104 B = **2.000 遍**（校验 + 哈希） | 906.0 / 944.8 ms |
| 变更后（n=9，与基线交替） | 135,420,061 B = **1.000 遍**（仅校验） | 868.9 / 885.3 ms |
| 变更新旧交替（n=15，warmup 2） | 同上 | 基线 898.7 / 941.9 ms；新 887.8 / 910.3 ms；配对中位差 13.2 ms |
| 合并 24 组交替配对 | — | 新实现 18/24 更快，中位 12.2 ms，均值 11.5 ms（95% CI 4.2–18.7），约占 ~880 ms 的 1.3% |

**确定性收益是「消除一次 135,420,043 B 的完整载荷读取」**；墙钟时间收益较小且噪声大，因为本机为 warm page cache。
本记录**不主张磁盘吞吐或冷缓存收益**。所有 trial 都断言存储 SHA-256 与独立期望值一致、存储字节数正确，且新旧版本结果字段一致；
另做了普通/gzip/多成员 gzip/`.bgz`/真 BGZF/gzip BED/截断 gzip 的等价性探针，`file_hash`、存储字节、异常与残留均一致。

## 复现

```bash
# 在仓库根目录；脚本把数据写在自身目录下的 data/ 与 scratch/，不要把这些大文件提交
.venv/bin/python docs/optimization/evidence/2026-10-18-upload-io/benchmark_upload_io.py --trials 9
# 与变更前实现交替对照（uploads_baseline.py 是变更前的整份模块快照）：
.venv/bin/python docs/optimization/evidence/2026-10-18-upload-io/benchmark_upload_io.py \
  --trials 15 --warmup 2 \
  --baseline-module docs/optimization/evidence/2026-10-18-upload-io/uploads_baseline.py
```

原始 JSON：`results-before.json`、`results-after.json`、`results-after-n15.json`；数据指纹：`data-meta.json`。
回归测试见 `tests/test_upload_io_passes.py`（融合摘要等于独立 SHA-256、去重、扩展载荷只读一遍、损坏 gzip/扩展上限清理、
普通与 BGZF 直通路径不变）。

## 未验证 / 边界

- 扩展载荷仍被 `_validate_path` 完整读取一遍；本优化删除的是**第二遍**（哈希），不是全部读取。
- warm page cache；未做冷缓存/真实磁盘吞吐对照。
- BGZF 原地路径与普通直通路径刻意不变。
- 分块上传的 `expected_sha256` 校验仍基于压缩字节摘要（`raw_digest`），语义未变。
