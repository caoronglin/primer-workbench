# 2026-10-18 分块上传完成阶段单遍流式（去掉压缩暂存副本）

> 状态：已实施并通过上传相关回归；本轮不改变前端、存储格式、内容寻址或校验语义。
> 基线：`0d7c117` + 既有未提交工作树（第 2 轮已把 SHA-256/格式校验融合进解压；本轮再省掉压缩字节的暂存写+读）。
> 机器：AMD EPYC 7763，Linux 7.0.0-38，Python 3.14.8，本地 ext4；页缓存 warm，非冷盘测量。

## 问题

分块上传完成（`complete_upload`）对 gzip 非 BGZF 文件的两条旧路径：

1. 逐 chunk 拼接 → **写** `tmp/<upload_id>/final`（压缩字节，46.0 MiB）并顺便算压缩哈希；
2. 再从 `final` **读回**解压+校验（第 2 轮已把校验融合进解压，但这次读仍在）；
3. 最终把展开文件 move 到内容寻址目录，删除 `final`。

即：压缩字节被写一次、读一次，纯属为了解压；而解压器可以直接按顺序消费 chunk 文件。

## 变更

`primer3/web/storage/uploads.py`：

- 新增 `_ConcatenatedChunkStream`（前向只读、内部 1 MiB 缓冲、跨 chunk 顺序读取）；
- 抽出 `_expand_gzip_stream()` 共用解压+哈希+校验+预算+清理核心（`_materialize` 与 chunk 路径行为完全一致）；
- 新增 `_materialize_from_chunks()` / `_hash_chunk_stream()`；
- `_complete_upload_locked()`：
  - 先按 chunk 文件大小（`stat`）校验声明总大小 → 保留「大小错误先于解压」的既有错误顺序；
  - 读取首个 chunk 的 18 字节判断是否为 BGZF；**非 BGZF gzip** 走单遍路径：
    有客户端 `expected_sha256` 时先单独流式校验压缩哈希（保留「哈希错误先于解压错误」的优先级），
    再把 chunk 流直接喂给 `gzip.GzipFile`，解压、展开哈希、格式校验、预算控制一次完成；
  - 普通文件与真 BGZF 仍走原暂存 `final` 路径（它们的 payload 本身就是原始字节，需要原地保存）；
  - `bgzf` 探测与结果字段与原路径一致（同 18 字节 probe）。

## 结果

数据：随机 60 列/行 FASTA，未压缩 **137,520,767 B（131.1 MiB）**，`gzip.compress(level=1)` 后 **48,245,607 B（46.0 MiB）**，压缩比 2.85；4 MiB 分块、带客户端压缩哈希。

| 指标 | 旧（暂存 final） | 新（单遍） |
|---|---:|---:|
| `final` 暂存写 | **48,245,607 B** | **0 B** |
| `final` 回读 | **48,245,637 B** | **0 B** |
| CPU P50（2 轮 × 每次 5 样本，fresh process） | 952.2 ms | **901.3 ms（−5.6%）** |
| 墙钟 P50（同上） | 1,484.8 ms | 1,635.3 ms（噪声区间内，未主张改进） |
| 墙钟 min / max | 941.5 / 2,015.5 ms | 881.1 / 1,986.5 ms |
| 峰值 RSS | ~689 MiB | ~689 MiB |
| 存储/哈希正确性 | 全部校验通过 | 全部校验通过（展开 SHA-256 与内容逐字节一致） |

- 进程内交替采样（n=7）两次：带哈希 1.084×、不带哈希 0.836×——墙钟受页缓存回写噪声主导，方向不稳定。
- **确定的收益**是每次 gzip 上传少写并少读 46.0 MiB（磁盘空间、写放大/SSD 磨损、慢盘/网络盘上的实际 IO 成本），以及 CPU 约 5.6% 下降；
  本机 warm page cache 下墙钟差异落在噪声内，**不宣称墙钟加速**。

## 内核级 IO 计数（确定性补充证据，同日第 7 轮）

`/proc/self/io` 只统计完成阶段（不含之前写 chunk 的阶段），每次 3 样本取中位数：

| 场景 | 旧 wchar（写字节） | 新 wchar | 旧 rchar（读字节） | 新 rchar |
|---|---:|---:|---:|---:|
| 带客户端压缩哈希 | 185,766,926 | **137,521,320（−48,245,606）** | 97,015,945 | 96,753,801 |
| 不带压缩哈希 | 185,766,926 | **137,521,320（−48,245,606）** | 97,015,945 | **48,508,194（−48,507,751）** |

- 写侧无论是否带哈希都少写 **48,245,606 B**，与压缩暂存文件 `final` 的大小一致；
- 读侧带哈希时两遍校验/解压都要读压缩字节（rchar 接近），不带哈希时少读 **48.5 MB**（旧路径多读一遍 `final`）；
- 该证据不依赖页缓存时序，是第 6 轮「消除一次压缩字节写+读」的确定性内核计数。
脚本与原始结果：[io_evidence.py](io_evidence.py)、[io_result.json](io_result.json)（`/proc/self/io` 仅统计完成阶段）。

## 测试

`tests/test_upload_io_passes.py` 新增 5 项（含参数化共 7 个用例）：

- 非 BGZF gzip 分块完成期间**不创建/不读取**名为 `final` 的暂存文件（带/不带 expected_sha256 两种）；
- 普通文件与真 BGZF 仍使用暂存 `final`（写字节数等于 payload 大小，结果与存储字节不变）；
- 压缩哈希不匹配**先于**解压错误返回 `upload_hash_mismatch`，且无残留；
- 大写客户端哈希仍被接受，展开内容哈希/字节正确。

定向回归：`test_upload_io_passes + test_upload_chunk_api + test_upload_storage_batch_persistence +
test_p1_upload_complete_async + test_p1_bgzf + test_genome_annotation_requires_genome` → **161 passed**。

## 复现

```bash
# 进程内交替 A/B（写入/回读字节计数 + 墙钟）
.venv/bin/python docs/optimization/evidence/2026-10-18-upload-single-pass/bench.py
# fresh-process 各 5 样本 × 2 轮（CPU/墙钟/RSS/正确性）
.venv/bin/python docs/optimization/evidence/2026-10-18-upload-single-pass/ab_fresh.py
.venv/bin/python -m pytest tests/test_upload_io_passes.py -q -o addopts=''
```
原始结果：[ab_result.json](ab_result.json)；脚本：[bench.py](bench.py)、[ab_fresh.py](ab_fresh.py)。

## 未验证 / 限制

- 本机 warm page cache；未在冷盘/慢盘/网络盘上测，未做 fsync 强制落盘对照；墙钟差异不显著。
- BGZF 大文件、多 gzip member、尾随垃圾字节的真实大文件未专项压测；行为与旧路径一致（尾随字节在旧路径也被 gzip 读取忽略，但大小校验按全字节）。
- 未做并发多上传竞争测量（既有并发/锁测试继续通过）。
- Docker/跨平台按既定决定不做；真实浏览器上传 UI 未在本轮重复回归（上传 API 层测试覆盖）。
