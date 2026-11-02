# 2026-10-18 真实规模 10k 基因组库：冷/热列表统计与慢盘限制

> 状态：实测证据；数据集为项目 benchmark 生成器构造的 10,000 个基因组元数据目录（合成库），
> 不是真实生物学 10k 行库（真实数据只有 3 个基因组）。环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8。

## 方法

- 用 `tests/benchmark/test_p1_library_scale.py::_build_library` 在 `.tool-tmp/real-10k/data` 生成 10,000 个
  64-hex 内容哈希目录（确定性种子），再通过 `GenomeService` 直接调用列表 API（不走 HTTP，避免客户端噪声）；
- **冷缓存**：对库内每个文件 best-effort `posix_fadvise(POSIX_FADV_DONTNEED)` 后立即调用；
- 热缓存：同一进程连续 5 次，报告 P50/P95；
- 冷/热分开记录；`full_list` 返回全部 10k 行，`page50`/`summary50` 为服务端分页/summary 投影。

## 结果

| 调用 | 冷缓存 | 热 P50 | 热 P95 |
|---|---:|---:|---:|
| `list_genomes()`（全量 10k） | **2,126.5 ms** | **183.7 ms** | 191.2 ms |
| `list_genomes_page(limit=50)` | **123.4 ms** | **0.5 ms** | 0.5 ms |
| `list_genomes_summary_page(limit=50)` | **0.8 ms** | **0.5 ms** | 0.5 ms |

`page_total=10000`。原始 JSON：[result.json](result.json)，脚本：[measure.py](measure.py)。

结论：10k 规模下全量列表在冷缓存时 ~2.1 s、热 ~184 ms；服务端分页/ summary 冷 123 ms / 0.8 ms、热均 ~0.5 ms，
这是前端模板库必须使用 `limit/offset` + `view=summary` 的原因（第 13–15 轮 HTTP 验证与此一致）。

## 慢盘/冷盘限制（诚实记录）

> **第 51 轮更正**：本机 `posix_fadvise(POSIX_FADV_DONTNEED)` **不驱逐任何页**（mincore 驻留 1.0 → 1.0；
> 用 `O_DIRECT` 写出的控制文件驻留为 0.0，证明探针本身可信）。因此本文件的「冷缓存」数字其实是**热缓存**。
> 真实冷缓存（cgroup v2 `memory.reclaim`）与设备基线（O_DIRECT 210.2 MB/s vs buffered 11,603.2 MB/s）见
> [慢盘/冷缓存证据](../2026-10-18-slow-disk-cold-cache/README.md)。
> 本机没有 root/块设备控制权限，无法 `drop_caches`、无法切换慢速块设备或注入 I/O 延迟；慢盘仍未验证。
真实慢盘/冷盘测量需要：可 drop caches 的主机或 cgroup/io 限制、或 `tc`/FUSE 注入延迟；
本轮未完成，不能把 fadvise 数字写成慢盘结论。

## 限制

- 合成库只有元数据目录（10k 个），无真实 FASTA/注释 bytes；列表/分页路径与真实库一致，但 I/O 规模不同。
- 单次冷启动测量（n=1）与 5 次热测量；未做多轮冷启动 P50/P95。
- 未测 HTTP/浏览器客户端；第 13–15 轮已有 10k HTTP 与浏览器证据。
