# 2026-10-18 真实基因组数据上的索引构建与列表验证

> 数据：仓库 `primer-data/uploads/` 下已有的三个真实参考基因组（**只读**，未修改、未写入索引文件）。
> 机器/环境：AMD EPYC 7763（256 逻辑核 / 1 TB），Linux 7.0.0-38 x86_64，Python 3.14.8，本地 ext4。
> 说明：mm 提供商 subagent 在本任务上两次失败且未留下报告；本文件由 Lead 直接测量并整理。

## 1. 真实数据索引构建（当前实现，每文件独立进程）

| 文件 | 大小 | 序列数 | 总长 bp | 墙钟 | 每 GiB | 峰值 RSS | 首条目几何 |
|---|---:|---:|---:|---:|---:|---:|---|
| `Zm-B73-REFERENCE-NAM-5.0.fa` | 2,107 MiB | 685 | 2,182,075,994 | **6,437 ms** | 3,128 ms/GiB | 108.6 MiB | width 80 / bytes 81 |
| `Ntabacumvar_NtaSR1v1.0.fa` | 4,191 MiB | 4,748 | 4,321,805,543 | **12,687 ms** | 3,100 ms/GiB | 113.2 MiB | width 60 / bytes 61 |
| `Gmax_880_v6.0.fa` | 976 MiB | 20 | 1,011,128,777 | **2,984 ms** | 3,129 ms/GiB | 113.3 MiB | width 80 / bytes 81 |

- 三份文件每 GiB 墙钟高度一致（3.10–3.13 s/GiB），说明块级快路径在真实 60/80 列换行文件上稳定生效；
  内存有界在 ~110 MiB（含解释器与模块导入），不随文件大小增长。
- 首条记录 19 bp 读取与**原始文件字节**（独立 seek 读取）逐字节一致（三份均 `head19_matches_raw_file: true`）；
  末条记录 40 bp 读取成功返回（`tail40`）。未对每条 contig 做全量逐字节比对（成本=再读整个文件），属未验证边界。
- 本次为 warm/半 warm 缓存、单次运行；每 GiB 数字只应作为同机量级参考，不是跨机器承诺。

## 2. 真实数据 A/B（B73，单次配对）

| 实现 | 墙钟 | 峰值 RSS | 序列数/总长 |
|---|---:|---:|---|
| 变更前（第 3 轮前模块快照） | 17,959 ms | 108.7 MiB | 685 / 2,182,075,994 |
| 变更后（块级计数快路径） | 7,135 ms | 112.7 MiB | 685 / 2,182,075,994 |
| 加速 | **2.52×** | 基本不变 | 几何一致 |

与合成 128 MiB 基准的 3.45× 不同：真实文件更大、首轮读取与页缓存状态不同、每文件只跑一对；**2.52× 是本机单次配对的可复现值**。
未对烟草/大豆做旧实现 A/B（时间成本高），不据此外推。

## 3. 真实数据列表

`GenomeService.list_genomes()`（真实 `primer-data/uploads`，3 行）：冷 **2,855 ms**、热 P50 **0.05 ms**；
`list_genomes_page(limit=50)` **0.06 ms**（TTL 记录快照）。行数与名称正确：`Gmax_880_v6.0.fa`、`Ntabacumvar_NtaSR1v1.0.fa`、`mazie_b73_v5_gnome`。
冷首调主要花在首次读取/刷新三个大 genome 的元数据与派生状态，而非行数。

## 4. 复现

```bash
# 索引测量 + 真实列表（只读；脚本在 .tool-tmp/real-index 生成结果）
.venv/bin/python docs/optimization/evidence/2026-10-18-real-data-index-verify/measure.py
# B73 旧/新实现配对（从第 3 轮证据目录加载变更前模块快照）
.venv/bin/python docs/optimization/evidence/2026-10-18-real-data-index-verify/ab_b73.py
```
原始 JSON：[result.json](result.json)；脚本：[measure.py](measure.py)、[ab_b73.py](ab_b73.py)。

## 5. 未验证 / 限制

- 未做冷缓存对照（未清页缓存），未做磁盘吞吐声明；未在 Docker/其他 OS 上验证（按用户决定 Docker/跨平台不做）。
- 未对每条 contig/每个窗口做全量一致性比对；只验证首/末记录的小窗口与原始字节/流式读取一致性。
- 未验证 BGZF 真实大文件、极端不规则换行文件。
- 真实列表只有 3 行，不能代表 10,000 行真实库；10,000 行合成库的计时见 `../2026-10-18-genome-list-fast/README.md`。
