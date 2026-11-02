# 2026-10-18（第 49 轮）gene CDS 内存预算 / 模拟远程 RTT / 远程 gzip / 10k 冷热列表 / 密集注释浏览器

> 日期：2026-10-18（第 49 轮，性能与验证）
> 状态：**部分完成**：gene CDS 有界内存、远程 RTT 上传、远程 gzip、10k 冷热列表、密集注释/类型筛选已验证；
> 键盘可访问性与正式 INP 未取得；慢盘未验证。工作树已提交基线 `573ed9c`，本轮改动未提交（待 Lead 验收后提交）。
> 用户指示：继续用 subagent，Lead 决策；Docker/跨平台不做；不改科学判据。

## 1. gene CDS 有界内存回退（subagent 实现，Lead 验收）

- 新设置 `PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS`（默认 500000，非负；0=始终 two-pass）；
  服务端从 gff 分区 manifest `type_counts`（或完整 type histogram 边车）估算 CDS 行数，估算不扫描注释；
- 估算超阈值时 two-pass：第一遍只收 gene/transcript 行，第二遍只对能入 bucket 的 CDS 建列；
  选择/排序/phase/坐标/错误文案与单遍共用同一段拼装代码（未改）。
- 真实 B73（每模式独立进程 ×3 样本）：`Zm00001eb000010` 单遍 **5.095 s / 302.9 MiB** → two-pass **8.809 s / 227.3 MiB（−25%）**；
  三个基因两模式 FASTA SHA-256 完全一致。B73 403,367 行 CDS < 默认 500,000，**默认行为仍是单遍**。
- 测试：`tests/test_gene_cds.py`+`test_config_contract.py` **76 passed**；证据
  [基因内存预算](evidence/2026-10-18-gene-cds-memory-budget/README.md)。

## 2. 模拟远程 RTT 的分片上传（subagent）

真实后端 + 自写 TCP 延迟代理（每方向每 64 KiB 延迟 25ms，实测 RTT P50 **77.39 ms**；直连 1.10 ms）：

| 载荷 | 串行 P50 | 有界 4 并发 P50 | 倍数 | 失败 |
|---|---:|---:|---:|---:|
| 12×256 KiB | 2.128 s | **0.593 s** | 3.59× | 0 |
| 8×1 MiB | 3.879 s | **1.029 s** | 3.77× | 0 |
| loopback 对照 12×256 KiB | 0.094 s | 0.100 s | 0.94× | 0 |

乱序到达 `[8,10,9,…,0]` → `/complete` 202 → job completed → samtools fai 成功 → DELETE 后列表 total=0。
**这是模拟 RTT**，非真实网络；无带宽整形/丢包/TLS。8×1 MiB 在实际前端仍低于并发阈值（9 块）会串行。

## 3. 远程 gzip 墙钟（subagent，ASGI 非真实网络）

`ASGITransport(client=("10.0.0.5",…))` 对真实 3 基因组库：`/genomes` 80,465→15,280 B（5.27×）、summary 78,429→14,338 B（5.47×）、
features 172,175→7,566 B（22.76×）、2 MB region 2,000,278→512,882 B（3.90×）；loopback 4 端点全部未压缩，Vary 正确。
2 MB DNA 载荷 compression CPU **1,366 ms**，把 23 ms 响应变成 **1,448 ms**（盈亏平衡仅 ~8.7 Mbit/s）；
列表 JSON 压缩 CPU 1.5–4 ms，盈亏平衡 ~330–350 Mbit/s。
**真实跨网端到端墙钟仍未验证**（ASGITransport 无 RTT/带宽/TCP/TLS）。

## 4. 合成 10k 库冷/热列表（Lead）

用 benchmark 生成器构造 10,000 个基因组元数据目录，`posix_fadvise(DONTNEED)` 后测量：

| 调用 | 冷缓存 | 热 P50 |
|---|---:|---:|
| `list_genomes()` 全量 10k | 2,126.5 ms | 183.7 ms |
| `list_genomes_page(limit=50)` | 123.4 ms | 0.5 ms |
| `list_genomes_summary_page(limit=50)` | 0.8 ms | 0.5 ms |

**慢盘未验证；冷缓存已于第 51 轮更正**：本机无 root，无法 drop caches 或注入 I/O 延迟。
> **第 51 轮更正**：本机 `posix_fadvise(POSIX_FADV_DONTNEED)` **不驱逐任何页**（`mincore` 驻留 1.0 → 1.0；
> 用 `O_DIRECT` 写出的控制文件驻留为 0.0，证明探针本身可信）。因此本节与下面 10k 库一节的「冷缓存」数字
> 实际是**热缓存**。真实冷缓存（cgroup v2 `memory.reclaim`）与设备基线（O_DIRECT 210.2 MB/s vs buffered
> 11,603.2 MB/s）见 [慢盘/冷缓存证据](evidence/2026-10-18-slow-disk-cold-cache/README.md)。
证据 [10k 冷热列表](evidence/2026-10-18-real-10k-storage/README.md)。

## 5. 浏览器：密集注释与类型筛选（部分完成）

subagent 的完整 driver 因选择器错误（`#design-coordinate-position` 实为 `#coordinate-position`）未到达提取步骤，
`result.json` 四项 FAILED；Lead 修正后单次 eval 验证：
chr1:1,000,000 → 1,001 bp、**49** 个特性节点；reference 窗口 34 条、repeat(TE) 轨道 4 条；
类型选项 8 项；选 `gene (5,892)` 后 `[data-feature-id]` **49 → 4**。
repeat 只有 4 条（无分页控件）；键盘可访问性未通过（模板 combobox Tab 可达，但 ArrowDown 未打开、Escape 焦点未归还；
类型 combobox 因提取失败不存在）；Event Timing 29 条全部 `isTrusted=false`，**正式 INP 未取得**。
证据 [密集注释/键盘/INP](evidence/2026-10-18-dense-annotation-inp/README.md)。

## 6. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| 定向 gene CDS + config contract | **76 passed** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| 版本同步 / 资源对账 | in sync / 无差异 | 0 |
| 后端全量 `pytest tests/ -q -rs`（清代理变量） | **1950 passed, 1 skipped, 34 deselected, 1 warning, 542.79 s** | 0 |
| 前端（本轮无前端改动） | 沿用第 45 轮 **627 tests / 87 files** | 0 |

## 7. 回滚单元

- gene CDS：`gene_cds.py` / `genome_service.py::extract_gene_cds` / `settings.py` 新字段 / tests / README/.env.example；
  不设 env 默认 500000，或设 ≥ 库 CDS 行数退回单遍。
- 其余为证据/文档，无产品代码；浏览器与网络脚本在证据目录。

## 8. 未验证 / 仍开放

- **正式 INP**（可信输入/多轮 P50/P95）；键盘可访问性见第 50 轮（核心键盘路径通过，Tab 需 120 次；正式 INP 仍不达标）。
- **真实跨网**上传与 gzip 墙钟（**第 51 轮已用真实网卡路径 + 真实 socket 代理完成，见 [真实网卡 gzip 证据](evidence/2026-10-18-remote-nic-gzip/README.md)**）；慢盘（无 root/FUSE/loop，未验证）；冷缓存（第 51 轮已用 cgroup `memory.reclaim` 完成）。
- repeat 分页/多次类型切换；>500k 行 CDS 的真实注释库未验证（B73 默认仍单遍）。
- 远程 RTT 下 8×1 MiB 的前端并发阈值（9 块）是否需要调整，未改产品。
