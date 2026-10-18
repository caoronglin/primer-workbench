# Gene CDS 有界内存回退（two-pass）— 证据

日期 / 状态 / 基线提交：**2026-10-18 / 已实施并验证 / `573ed9c`**

## 问题

`primer3/web/genome/gene_cds.py::extract_gene_cds` 是单遍流式扫描，但对**全基因组每一行 CDS**
建立列式记录（`_CdsColumns` 的 8 列）。目标基因往往只有几十行 CDS，峰值内存却随注释库
规模线性增长：真实 B73（`primer-data/uploads/52`，1,143,803 行特征、403,367 行 CDS）
单基因提取峰值 RSS 约 300 MB。

## 做法

1. 新增设置 `gene_cds_max_in_memory_cds_rows`（env `PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS`，
   默认 `500000`，非负；`0` 表示始终走 two-pass）。
2. `GenomeService.extract_gene_cds` 在入口读取 GFF 分区 **manifest 的 `type_counts`** 估算
   CDS 行数；旧库（manifest 无 `type_counts`）回退到已发布的完整 type histogram
   `gff_features_by_seqid/type_histogram.json`；两者都没有时**保守保持单遍**。
   估算过程只读这两个小 JSON，不扫描注释。
3. 估算 **>** 阈值时走 two-pass：
   - 第一遍只收 gene 行与 transcript 行，不建 CDS 列；
   - 第二遍重新扫描，只对 `_belongs_to_target` 判定"能进入某个 bucket"的行建 CDS 列；
   - 判定条件（`parents ∩ transcripts` / `parents ∩ gene_keys` / `gene_id` 属性 == 目标基因）
     与 `_group_cds` 的 targets 规则**逐条等价**：不满足的行在分组时 targets 为空，
     因此丢弃它们不改变分组、片段预算（`MAX_CDS_SEGMENTS`/`MAX_TRANSCRIPTS`）或任何报错。
4. 选择规则、排序、phase/坐标语义、错误文案全部未改：`grouped` 之后的拼装代码在两条路径
   上是同一段，两条路径的返回 payload 与错误信息要求逐字相同（见测试）。

## 真实 B73 测量

机器/工具：见 `result.json`（`Linux-7.0.0-38-generic-x86_64`, Python 3.14.8, `.venv`）。
数据指纹：`gff_features_by_seqid/manifest.json` sha256
`6319a2e56ef5b49fba15ab82ff3444310f8d2b65848ad6446e4d67a2133ea4fd`，1,143,803 行特征、
190 个分区、333,714,555 B、CDS 403,367 行。

测量方法：**一次提取一个独立进程**，`time.perf_counter` 计时，
`resource.getrusage(RUSAGE_SELF).ru_maxrss / 1024` 取峰值（MiB）；每模式 3 个样本，
P50 取中位数，P95 取最慢样本（3 样本的最近秩）。`annotation_scans` 由 benchmark
对 `_scan_annotation` 计数得到，证明实际走了哪条路径。

### 主基因 `Zm00001eb000010`（T001，7 段，1842 bp）

| 模式 | 扫描次数 | 时间 P50 | 时间 min/max | 峰值 RSS P50 | 峰值 RSS min/max |
|------|---------|----------|--------------|--------------|------------------|
| 单遍（`PRIMER_…=100000000`） | 1 | **5.095 s** | 5.020 / 5.305 s | **302.9 MiB** | 302.4 / 312.6 |
| two-pass（`PRIMER_…=0`） | 2 | **8.809 s** | 8.795 / 8.943 s | **227.3 MiB** | 226.6 / 231.2 |

- 峰值 RSS **-75.6 MiB（-25%）**；扣掉提取前基线（单遍 110.9 MiB / two-pass 109.2 MiB）后，
  提取自身占用约 192 MiB → 118 MiB（**-39%**）。
- 墙钟 **+1.73×**（多一遍注释扫描）。
- 默认配置（env 不设，阈值 500000）实测：1 次扫描、5.096 s、302.7 MiB、
  与单遍同一 SHA —— B73 的 403,367 行 CDS 低于默认阈值，**默认行为不变**。

### 三个基因的 FASTA 一致性（SHA-256，两种模式各 3 次）

| Gene | 单遍 FASTA SHA-256 | two-pass FASTA SHA-256 | 一致 |
|------|--------------------|------------------------|------|
| `Zm00001eb000010` | `e4ece894cc0f9ff8bee6b3d923ddc65d43edf1a9678a7d0020b2cfd9dded3c4c` | 同左 | ✅ |
| `Zm00001eb100000` | `14619291c3259089ca40d34539ca1d881ac7c2723f83443bdbf4f5bfcca2e65a` | 同左 | ✅ |
| `Zm00001eb300000` | `9858e32e47a3cee77d428f9cd4824dfec0d642ea4888cec72cb31a117a524b76` | 同左 | ✅ |

两次提取的 `sequence` SHA-256 也逐一相同（`result.json::fasta_equivalence`）。

## 定向测试

```
.venv/bin/python -m pytest tests/test_gene_cds.py tests/test_config_contract.py -q -o addopts=''
# -> 76 passed, 1 warning，exit 0
.venv/bin/python -m ruff check primer3/web/genome/gene_cds.py primer3/web/settings.py \
    primer3/web/services/genome_service.py tests/test_gene_cds.py tests/test_config_contract.py
# -> All checks passed!，exit 0
```

新增用例（`tests/test_gene_cds.py`）：正链最长 CDS、负链反向互补、指定 transcript、
GTF 无 Parent 行、多 Parent（`Parent=t1,g1`）不并入基因伪转录本 —— 全部断言
**两条路径返回的 payload 逐字段相等**；错误路径（无 CDS、重叠、越界、未知链向、
多基因位点、CDS 越出转录本、指定 transcript 不属于该基因）断言**两边报错文案逐字相同**；
另有扫描次数矩阵（估算 ≤ 阈值 1 遍 / > 阈值 2 遍 / 无估算保守 1 遍 / 阈值 0 恒 2 遍）
与"不传预算时从 Settings 读环境变量"的用例。

## 未验证 / 已知边界

- **未验证**：全量后端测试（按分工由 Lead 跑）；浏览器端端到端；并发/多基因同时提取。
- **未验证**：超过默认阈值 500,000 行 CDS 的真实注释库（该分支只用 synthetic 与
  forced two-pass 覆盖）；本次没有为此构造一份 >500k 行的真实 GFF。
- **有意不做**：估算缺失时不主动 `build_type_histogram`（那会为了省内存先扫一遍注释）。
- 旧库若无 `type_counts` 也无 histogram sidecar，则永远单遍（保守默认）。
- 回滚单元：`primer3/web/genome/gene_cds.py` + `primer3/web/services/genome_service.py`
  的 `extract_gene_cds` + `primer3/web/settings.py` 的该字段；把
  `PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS` 设为 ≥ 该库 CDS 行数即可退回单遍行为。

## 复现

```bash
bash docs/optimization/evidence/2026-10-18-gene-cds-memory-budget/run_samples.sh   # -> raw_samples.jsonl
.venv/bin/python docs/optimization/evidence/2026-10-18-gene-cds-memory-budget/summarize.py  # -> result.json
```
