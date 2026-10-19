# 2026-10-18 真实冷缓存与磁盘基线（无 root 路径）

> 日期：2026-10-18（第 51 轮，测量）
> 状态：**真实冷缓存已验证**（cgroup v2 `memory.reclaim`，无 root）；**慢盘注入仍未验证**（本机无权限构造）
> 基线提交：`b353a19`；无产品代码改动；工作树未提交（由 Lead 统一提交）
> 工具链：Python 3.14.8 / `.venv`、Linux 7.0.0-38-generic、ext4 on `/dev/sdb`

## 0. 先更正第 49 轮

第 49 轮写「冷缓存 = `posix_fadvise(POSIX_FADV_DONTNEED)`」，数字是冷全量 2,126.5 ms / 冷 page50 123.4 ms。
本轮实测证明 **这个 fadvise 在本机完全没有驱逐任何页**：

- `raw/B0-fadvise-residency.json`：12 MB 的 `Zm-B73-REFERENCE-NAM-5.0_Zm00001eb.1.gff3.gz`
  `mincore` 驻留比例 `after_touch=1.0` → `after_fadvise_dontneed=1.0`；
- `raw/B1-direct-io-baseline.json` 里的对照证明 `mincore` 本身可信：用 `O_DIRECT` 写出的、从未被读过的控制文件
  驻留比例是 `0.0`（说明「读一次」后是 `0.0156`），所以「fadvise 后仍 1.0」不是探针失灵，是真的没驱逐。

因此第 49 轮的「冷」数字其实是**热缓存 + 多几次 syscall**，其真实含义应改读为热缓存。
本文件给出真正冷的数字。

## 1. 能不能造慢盘/冷缓存：这台机器的实际能力

| 能力 | 结果 | 原文证据 |
|---|---|---|
| `sudo` | **不可用**：`The "no new privileges" flag is set, which prevents sudo from running as root` | `raw/A1-sudo.txt` |
| FUSE 慢盘 | **不可用**：`/dev/fuse: No such file or directory`（`fusermount3` 在，但没有设备节点） | `raw/A2-fuse.txt` |
| loop 设备 + 自挂盘 | **不可用**：无 `/dev/loop*` 设备节点（`/sys/block/loop*` 存在但无节点） | `raw/A4-loop-dropcaches.txt` |
| `drop_caches`（写 `/proc/sys/vm/drop_caches`） | **不可用**（需 root） | `raw/A4-loop-dropcaches.txt` |
| cgroup v2 顶层 | 挂载为 **ro**；`io` 控制器不委派给 user unit（`io.max` 不存在） | `raw/A3-cgroup.txt`、`raw/A3d-inunit.txt` |
| cgroup v2 `memory` 控制器 | **可用**：`systemd-run --user -p MemoryMax=…` 生效，`memory.max` 可写，`memory.reclaim` 存在且可写 | `raw/A3d-inunit.txt`、`raw/B3-reclaim-truth.json` |

结论：**真实冷缓存可做，真实慢盘不可做**。前者走 cgroup 内存回收，后者需要 FUSE/loop/设备层注入，本机都没有。

## 2. 设备真实速度（O_DIRECT，绕过页缓存）

`raw/B1-direct-io-baseline.json`，2 GiB 顺序读同一个真实 FASTA：

| 方式 | 吞吐 |
|---|---:|
| `O_DIRECT`（设备本身） | **210.2 MB/s**（10.217 s） |
| buffered（页缓存命中） | **11,603.2 MB/s**（0.185 s） |

同一块盘，缓存命中与真读差 **55×**。任何"冷"结论都必须和这个量级对照。

## 3. 真实冷缓存怎么造的

关键机制：**页缓存按"第一次把它读进来的 cgroup"计费**，`memory.reclaim` 只能回收**本 cgroup 名下**的页。
因此不能复用已被别的 cgroup 缓存过的文件，否则回收请求一律 `EAGAIN`——这一点已被实测钉死：

- `raw/B3-reclaim-truth.json`：对已被缓存的 200 个文件连续 400 次 `memory.reclaim`，`chunks_issued=0`、
  全部 `EAGAIN`，而 `mincore` 仍报 `1.0`；页缓存根本没被本 cgroup 拥有。

可用的做法（`cgroup_cold_cache.py --fresh-copy`）：

1. 把 10k 合成库**复制成一份全新目录**（新 inode，必然未被缓存），
   放进 `systemd-run --user -p MemoryMax=4GiB -p MemorySwapMax=0` 的瞬态 user unit；
2. 进程内把 10,000 个 `genome_meta.json` 全部读一遍（页归本 cgroup 计费），`mincore` 驻留 = 1.0；
3. 反复向 `memory.reclaim` 写 8 MiB，直到 `mincore` 驻留 ≈ 0；
4. **只有驻留检查通过才继续计时**，否则该轮标记为非冷样本并跳过；
5. 计时后重新预热再进入下一轮。

不采用「把进程内存撑到超过 `memory.max`」的做法：实测会直接 `oom-kill`（`status=9/KILL`，内存峰值 256M）。

## 4. 真实冷 vs 热（10k 合成元数据库，n=10 冷 / n=5 热）

数据：`tests/benchmark/test_p1_library_scale.py::_build_library` 生成的 10,000 个基因组元数据目录（确定性种子）。
原始结果：`B2-cgroup-cold.json`；每轮驻留比例见 `cold_rounds[].residency_after_reclaim`（10 轮中 8 轮 0.0、2 轮 ≤0.0225）。

| 调用 | 冷 P50 | 冷 P95 | 冷 min/max | 热 P50 | 热 P95 |
|---|---:|---:|---:|---:|---:|
| `list_genomes_page(limit=50)` | **168.24 ms** | **2,663.10 ms** | 3.78 / 2,663.10 ms | 0.51 ms | 141.39 ms |
| `list_genomes_summary_page(limit=50)` | **0.56 ms** | 0.69 ms | 0.51 / 0.69 ms | 0.53 ms | 0.55 ms |
| `list_genomes()`（全量 10k） | **127.53 ms** | **1,384.82 ms** | 108.34 / 1,384.82 ms | 116.04 ms | 123.99 ms |

读法与诚实的限制：

- **冷 page50 的 P50 比冷全量还高**（168 vs 128 ms）看着反直觉，原因是这两条路径都先触达元数据文件，
  而分页还要先过一遍按 `(name, mtime)` 的索引排序；`summary` 路径只读边车/索引，不读每条元数据，
  所以冷热都在 0.5–0.7 ms——**冷热无差别**，这是设计使然，不是缓存失效。
- 单轮冷样本方差极大（page50 从 3.78 ms 到 2,663 ms），因为 `memory.reclaim` 每次只能回收一部分页（实测单轮释放 8.2–100.7 MB），
  盘是 210 MB/s 的机械盘。P95 与 max 应一起读，不能只报 P50。
- **进程内索引仍然是热的**：这些是"页缓存冷 + 进程内状态热"。要测真正的进程冷启动（索引重建）需要每次重启进程，
  本轮没有把重启成本纳入表内。
- 第 49 轮那个 2,126.5 ms「冷全量」在此对照下更接近本轮冷全量的 **P95**（1,384.82 ms）到 max（1,384.82 ms）之间的噪声区，
  而非 P50；不能据此反推"冷缓存只有 127 ms"。

## 5. 慢盘：未验证（明确记录）

- 无法构造慢盘设备（FUSE/loop/root 全部不可用，见 §1），因此**没有任何真实慢盘数字**；
- 能给的只是量级外推依据：设备真读 210.2 MB/s、缓存命中 11,603.2 MB/s（55× 差），
  所以任何"缓存失效"场景的耗时上界由设备速度决定，而不是由 Python 代码决定；
- 要拿到真实慢盘数据需要一台有 root 的机器或一台真慢的设备，本轮不具备条件。

## 6. 复现

```bash
# 能力探测（sudo / fuse / loop / cgroup）——原文见 raw/A*.txt
bash raw/probe_capabilities.sh   # 若不存在，用 raw/A*.txt 中记录的等价命令

# 真实冷缓存测量（必须放进 transient user unit，cgroup 页面才对得上）
systemd-run --user --wait --pipe -p MemoryMax=4294967296 -p MemorySwapMax=0 \
  -E OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python docs/optimization/evidence/2026-10-18-slow-disk-cold-cache/cgroup_cold_cache.py \
  --rounds 10 --sample-files 400 --fresh-copy --out <out.json>
```

脚本：`cgroup_cold_cache.py`（主测量）、`reclaim_truth_probe.py`（证明回收对已缓存文件无效）、
`cache_residency.py`（mincore 探针）、`direct_io_baseline.py`（O_DIRECT 基线）。

## 7. 对既有文档的影响

`docs/optimization/2026-10-18-round49-memory-rtt-gzip-10k.md` §4 与 `evidence/2026-10-18-real-10k-storage/README.md`
里"冷缓存"的说法需要按本文件更正：那次是 `posix_fadvise`，本机不生效。
