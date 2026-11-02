# Gene CDS 大库（>600,000 行 CDS）— 第 49 轮 two-pass 分支的证据

日期 / 状态 / 基线提交：**2026-10-19 / 已实施并验证 / `b353a19`**

## 这份文档补的是哪一条缺口

第 49 轮（`docs/optimization/evidence/2026-10-18-gene-cds-memory-budget/README.md`）给 gene CDS
提取加了有界内存回退：设置 `PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS`（默认 `500000`，`0` = 始终
two-pass，`>= 行数` = 始终单遍），估计值来自 GFF 分区 manifest 的 `type_counts`，缺失时回退
`type_histogram.json`，两者都没有则保守单遍。那一轮的"未验证"里明确写着：

> **未验证**：超过默认阈值 500,000 行 CDS 的真实注释库（该分支只用 synthetic 与 forced two-pass 覆盖）。

真实 B73 只有 403,367 行 CDS，**永远走不到默认阈值分支**——那个分支此前只有单测覆盖，没有任何
运行期证据。本目录构造一份 **640,169 行 CDS** 的库，把默认配置真正逼进 two-pass 分支，并按
第 49 轮完全相同的测量口径（一次提取一个独立进程、`time.perf_counter`、`ru_maxrss`、
`_scan_annotation` 计数）重跑。

## ⚠️ 数据的性质：结构真实，数据合成

**这不是真实生物注释库。** GFF3 的结构（行类型、坐标、phase、链向、`Parent` 关系、UTR 边界、
CDS 挂在转录本或基因上）与 B73 形态一致，**但序列与基因模型全部来自固定 seed 的 PRNG**
（`SEED = 20261018`），不是任何真实物种的基因组或注释。可以用它判断代码走哪条内存路径、
两条路径的输出是否逐字节一致、内存与时间的量级差异；**不能**用它推断真实注释库上的性能、
内存或正确性。凡本目录出现的数字都只在这个合成库上成立。

## 生成方法

```bash
.venv/bin/python docs/optimization/evidence/2026-10-18-gene-cds-large-library/generate_large_cds_library.py \
    --target-cds 640000 --fresh
```

生成器只走产品自己的上传/索引路径，`PRIMER_DATA_DIR` 在任何产品 import 之前被重定向到
`.tool-tmp/large-cds/data`（`primer-data/` 未被触碰）：

```
.tool-tmp/large-cds/data/uploads/<hash[:2]>/<hash>/
    synthetic_large_cds.fa(.fai)  fasta_index.json  genome_meta.json  meta.json
    synthetic_large_cds.gff3      gff_features.json
    gff_features_by_seqid/  manifest.json  type_histogram.json  window_index/  <6 个分区 .json>
```

- `GenomeService.save_direct_stream` → `index_genome`（FASTA 索引）
- `GenomeService.add_annotation_stream(fmt="gff3")`（GFF3 解析 + 分区 + manifest `type_counts`）
- `build_type_histogram`（发布 `type_histogram.json` sidecar，与 B73 库同形）

布局按 contig 份额成比例铺开（chr1 34% / chr2 25% / chr3 20% / chr4 14% / scaffold1 4% /
scaffold2 3%），另埋 5 个手工形状的探针基因 `SYNPROBE01..05`：正链单转录本、负链三转录本、
正链四转录本 + 5 行直接挂在 gene 上的 CDS、scaffold 负链紧贴边界的 UTR、两条等长转录本（测平局
判定）。

## 数据指纹（`raw/stage1-library.json`）

| 项 | 值 |
|----|----|
| CDS 行数 | **640,169**（manifest `type_counts` = GFF3 源 = `type_histogram.json`，三处一致） |
| 特征总行数 | 1,519,689 |
| 基因数 | 35,379（1 转录本 14,133 / 2 个 12,312 / 3 个 6,500 / 4 个 2,434 → **21,246 个基因多转录本**） |
| 分区数 | 6（chr1 / chr2 / chr3 / chr4 / scaffold1 / scaffold2） |
| 序列 | 129,983,165 bp（份额 0.334 / 0.245 / 0.196 / 0.140 / 0.047 / 0.037） |
| 链向 | 正链 1,015,135 / 负链 504,554 行特征 |
| CDS phase | `0` 259,669 / `1` 190,599 / `2` 189,901 → **phase 非零行 380,500** |
| 各类型 | CDS 640,169 / exon 640,164 / mRNA 67,993 / five_prime_UTR 67,992 / three_prime_UTR 67,992 / gene 35,379 |
| `manifest.json` sha256 | `55cd20e98279a3b2ff8307caecf79f7ce37631c245dd4c42f9f98f9dc6986198` |
| `type_histogram.json` | `complete: true`，CDS 640,169 |
| 字节 | 分区文件 489,754,909 / store 合计 1,391,933,511 / GFF3 源 195,559,021 / FASTA 源 132,149,703 |

机器：`Linux-7.0.0-38-generic-x86_64-with-glibc2.43`，Python 3.14.8，`.venv`（详见 `result.json`）。

## 三配置对拍（`raw/stage2-parity.json`）

默认（未设环境变量，阈值 500000）/ `=0`（强制 two-pass）/ `=100000000`（强制单遍），**同一批 5 个
探针基因，每个组合一个独立进程**，比较返回 FASTA 的 SHA-256：

| Gene | 三配置共同的 FASTA SHA-256 | 默认扫描数 | `=0` | `=100000000` | 一致 |
|------|---------------------------|-----------|-------|-------------|------|
| `SYNPROBE01` | `8d900979a46d4b21…0f8ccf68` | 2 | 2 | 1 | ✅ |
| `SYNPROBE02` | `07dc8994fdad3340…724b8a5d` | 2 | 2 | 1 | ✅ |
| `SYNPROBE03` | `1d5bccf6658848cd…afb06cf9` | 2 | 2 | 1 | ✅ |
| `SYNPROBE04` | `31e5523771d45259…d160e589` | 2 | 2 | 1 | ✅ |
| `SYNPROBE05` | `cc8ca35e5c4e4444…2df84425` | 2 | 2 | 1 | ✅ |

不仅 FASTA 一致：裸 `sequence` 的 SHA-256、以及整个返回 payload（含 `segments`、`transcript_id`、
`annotation_revision` 等）的 SHA-256 也三配置相同（`result.json::parity`）。

## 默认配置确实走了 two-pass（`raw/stage3-paths.json`）

做法沿用第 49 轮：**在自己的 bench 进程里把 `primer3.web.genome.gene_cds._scan_annotation` 包成
计数函数，产品代码一行未改**，扫描次数是观测值不是推算值。

- 现场从 `Settings` 读回默认值：`gene_cds_max_in_memory_cds_rows = 500000`
- 库发布估计：manifest `type_counts` → **640,169** 行 CDS → `640169 > 500000` → 走 two-pass
- 7 个基因（5 个探针 + `SYNchr1g00023`、`SYNchr3g00007`）**全部实测 2 次扫描**；
  `=0` 全部 2 次；`=100000000` 全部 1 次
- 附带的错误路径对拍：不存在的基因 `SYNchr1g99999` 在三配置下报出**逐字相同**的
  `ValidationError: 未找到该 Gene ID 的 CDS。…`

**这就是第 49 轮在 B73 上永远走不到的那个分支，现在有运行期证据了。**

## 资源测量（`raw/stage4-resources.jsonl`，18 个样本）

每个样本一个独立进程；`time.perf_counter` 计时；峰值 RSS 取
`resource.getrusage(RUSAGE_SELF).ru_maxrss / 1024`；`基线 RSS` 是提取开始前同一次调用读到的值。
每配置 **3 个样本**，P50 取中位数。

| 基因 | 配置 | 扫描数 | 时间 P50 (s) | 时间 min/max (s) | 峰值 RSS P50 (MiB) | 峰值 min/max | 基线 RSS P50 | 峰值增量 |
|------|------|-------|--------------|-----------------|-------------------|-------------|-------------|---------|
| `SYNPROBE03` | 单遍 `=100000000` | 1 | **7.729** | 7.678 / 7.826 | **364.5** | 362.2 / 368.6 | 111.3 | +253.2 |
| `SYNPROBE03` | **默认**（阈值 500000） | 2 | 13.472 | 13.238 / 13.509 | 243.3 | 241.3 / 243.3 | 111.3 | +132.0 |
| `SYNPROBE03` | two-pass `=0` | 2 | **13.256** | 13.247 / 13.293 | **243.3** | 240.8 / 244.6 | 110.6 | +132.7 |
| `SYNPROBE02` | 单遍 `=100000000` | 1 | **7.876** | 7.795 / 7.919 | **364.6** | 362.6 / 364.6 | 111.2 | +253.4 |
| `SYNPROBE02` | **默认**（阈值 500000） | 2 | 13.454 | 13.175 / 13.652 | 245.1 | 243.2 / 247.2 | 111.2 | +133.9 |
| `SYNPROBE02` | two-pass `=0` | 2 | **13.034** | 12.970 / 13.080 | **240.9** | 239.3 / 245.2 | 111.2 | +129.7 |

- 峰值 RSS：单遍 → two-pass **−121.2 / −123.7 MiB（−33.3% / −33.9%）**；扣掉提取前基线后，
  提取自身占用约 253 MiB → 132 MiB（**约 −48%**）。
- 墙钟：two-pass 是单遍的 **1.72× / 1.66×**（多一遍注释扫描，1.52M 行特征）。
- **默认配置与强制 two-pass 无法区分**：同扫描数、同路径，P50 峰值差 0.0% / +1.7%（在样本抖动内）。

## 边界行为（`raw/stage5-boundaries.json`，6 个用例全部符合预期）

判据：`budget == 0` → two-pass；**没有估计值** → 单遍；否则 `估计 CDS 行数 > budget`（严格大于）
→ two-pass。所有用例都跑在**生成的库的副本**上（`cp -al` 硬链接共享大分区文件，只改写小元数据
文件；`.annotation-write.lock` 被摘掉），stage1 的原库跑完后自检**未被修改**。

| 用例 | 库状态 | `PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS` | 期望 | 实测扫描数 | 结果 |
|------|--------|--------------------------------------|------|-----------|------|
| `threshold_equal` | 原样副本 | `640169`（= CDS 行数） | 单遍 | **1** | ✅ 阈值是闭区间 |
| `threshold_one_below` | 原样副本 | `640168`（= 行数 − 1） | two-pass | **2** | ✅ 严格大于才翻 |
| `manifest_without_counts` | manifest 去掉 `type_counts`，histogram 在 | 未设（500000） | two-pass | **2** | ✅ 回退到 `type_histogram.json` |
| `no_published_counts` | manifest 无 `type_counts` 且删掉 histogram | 未设（500000） | 单遍 | **1** | ✅ 无估计 → 保守单遍 |
| `budget_zero_no_counts` | 同上 | `0` | two-pass | **2** | ✅ 0 是显式开关，不需要估计 |
| `source_store_control` | 未改动的原库 | 未设（500000） | two-pass | **2** | ✅ 对照组 |

6 个用例返回的裸 `sequence` SHA-256 与对照组完全相同——改元数据只改路径选择，不改输出
（FASTA 头里带 `genome_id`，副本 id 不同所以整段 FASTA 的 SHA 不同，这是预期的）。

> 一个自我更正：第一版把对照用例写成 `budget = 行数 + 1` 并期望 two-pass，实测是 1 次扫描。
> 判据是严格 `>`，任何 ≥ 行数的预算都不可能翻转——用例已改成 `行数 − 1`，并在
> `raw/stage5-boundaries.json` 里保留了修正前的判定逻辑。

## 限制与未验证

- **数据是合成的**：结构真实、序列合成，不能当作真实注释库的性能/内存证据（见上文）。
- **样本量小**：每配置 3 个样本、每样本一个独立进程。百分位用最近秩法，**3 个样本的 P95 就是最慢
  那个样本**，不构成分布尾部的估计量；表里因此只给 P50 与 min/max，没有把 P95 当结论用。
- **覆盖面窄**：只测 2 个基因 × 3 种配置；未测并发/多基因同时提取、未测慢盘或冷缓存下的表现、
  未测两遍路径在**第二遍仍命中大量行**的极端基因（如目标基因本身占很大 CDS 份额）下的表现。
- **未验证**：真实（而非合成）注释库上超过 500,000 行 CDS 的行为；浏览器端端到端；全量后端测试。
- 生成器是本轮新写的，生成的库只用于证据，**不进入 `primer-data/`**。

## 复现

```bash
BASE=docs/optimization/evidence/2026-10-18-gene-cds-large-library
.venv/bin/python $BASE/generate_large_cds_library.py --target-cds 640000 --fresh  # 建库
.venv/bin/python $BASE/stage1_library.py        # -> raw/stage1-library.json
.venv/bin/python $BASE/stage2_parity.py         # -> raw/stage2-parity.json
.venv/bin/python $BASE/stage3_paths.py          # -> raw/stage3-paths.json
.venv/bin/python $BASE/stage4_resources.py      # -> raw/stage4-resources.jsonl (+ .summary.json)
.venv/bin/python $BASE/stage5_boundaries.py     # -> raw/stage5-boundaries.json
.venv/bin/python $BASE/summarize.py             # -> result.json
```

单个样本（一次提取一个进程）：

```bash
.venv/bin/python $BASE/bench_large_cds.py --mode default|single-pass|two-pass --gene SYNPROBE03
```

回滚单元：**本目录 + `.tool-tmp/large-cds/`**。未改任何产品代码、未改 `docs/README.md` /
`plan.md`、未做 git 操作。
