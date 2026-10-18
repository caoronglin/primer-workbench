# 2026-10-18 wrapped FASTA 索引构建块级加速

> 基线：`main` @ `0d7c117` + 既有未提交工作树。索引 JSON 格式（format_version 2）、几何字段语义、
> 重复 ID/不规则输入处理与 BGZF/单行大染色体行为均不变；不改科学判据。

## 问题（本会话性能画像实测）

128 MiB、60 列换行的 FASTA 索引构建 **1.35 s**（单行文件只 0.17 s，纯读 IO 地板约 12 ms）。
`index_fasta` 的 chunk 状态机对**每条物理行**做一次 Python 迭代 + `_count_line_segment`/`finish_sequence_line` 调用；
128 MiB/60 列约 220 万行，逐行 Python 成为主成本。真实基因组几乎都是 60–80 列换行，因此这是实际用户可见成本。

## 修复

在逐行路径之前增加**块级计数快路径**：当
- 已进入序列区（`header_line is None`、`current_entry` 存在、`at_line_start`、无跨块 CR 待定、几何已知），且
- 从当前位置到本 chunk 下一个头部（或最后一个换行）之间的完整行块，其换行符/空白/CR 组合可被精确归类时，

用带区间参数的 `bytes.count`（memchr 级）一次算出该块碱基数，跳过逐行 Python：

- LF 行：`bases = block_len - newlines - spaces - tabs`；若块内出现任何 CR 则整块回退逐行（无法证明行尾语义）。
- CRLF 行：额外要求 `CR 数 == CRLF 对数 == 行数`（排除行内 CR），再减去每行一个 CR。
- 块内含头部/混合终止符/行内 CR/几何未知时，一律回退原有逐行状态机；chunk 内一次失败后停止在本 chunk 重试，
  避免多记录文件中「逐行重扫 chunk」的二次复杂度。

该公式对**不规则行宽、空行、行内空格/tab**同样精确（空格/tab 显式扣除），因此不要求行宽均匀；几何字段仍严格来自
首条非空序列行，与旧实现逐字节一致。

## 结果

`.tool-tmp/index-fast/`（脚本、基线与结果已附本目录）：old = 变更前模块快照，new = 当前实现，交替运行，n=5。

| 场景 | 文件 | 旧 P50 | 新 P50 | 加速 |
|---|---:|---:|---:|---:|
| 单条 128 MiB / 60 列 | 136.5 MB | 1,370.4 ms | **397.5 ms** | **3.45×** |
| 20 条 128 MiB / 60 列（末条短） | 136.5 MB | 1,341.2 ms | **395.9 ms** | **3.39×** |
| 32 MiB / 60 列 + 末行短 37 bp | 34.1 MB | 330.8 ms | **99.7 ms** | **3.32×** |
| 单行 128 MiB（无换行，回归对照） | 134.2 MB | 166.8 ms | 166.5 ms | 1.00×（不回退） |

warm page cache；未做冷缓存/真实磁盘吞吐声明。

## 等价性

- 差分测试（`parity.py`，附基线模块）：36 种输入 × 8 种 `_INDEX_CHUNK`（1,2,3,5,17,4096,65536,1 MiB）=
  **288 次比较，0 差异**；覆盖宽度 1/2/7/60/61/80、LF/CRLF、末行短、多记录、空行、空格/tab、无尾换行、
  超长 header、interior CR、混合随机内容、空文件、头部前文本、重复 ID（异常类型/消息一致）。
- 新增提交回归（`tests/test_fasta_indexer.py`）：块级几何与独立朴素解析在 4 宽度 × 2 换行 × 6 chunk 下逐字段一致；
  空格/不规则行/空行；断言块级计数函数**确实被调用**（防优化静默失效）；既有 100+ 区域读取/有界读取/单行/BGZF 测试保持通过。

## 复现

```bash
.venv/bin/python -m pytest tests/test_fasta_indexer.py tests/test_p1_fasta_stream_spaces.py tests/test_p1_bgzf.py -q -o addopts=''
# 差分（基线模块已附；脚本会生成临时输入）
PYTHONPATH=<repo> .venv/bin/python docs/optimization/evidence/2026-10-18-wrapped-index-fast/parity.py
# 基准（生成 128 MiB 数据到脚本目录，勿提交）
.venv/bin/python docs/optimization/evidence/2026-10-18-wrapped-index-fast/bench.py
```

## 未验证 / 边界

- 对非换行（单行）记录无加速也无回退；极大行仍走原逐行/分块路径。
- 混合终止符或含行内 CR 的块回退逐行（该 chunk 变慢，但正确）。
- 未做 BGZF 大数据与冷缓存性能对照；未在真实 B73/烟草数据上重测（仅合成等宽/不规则数据）。
- 剩余 ~400 ms 主要来自四次区间 `bytes.count` 内存扫描 + 读取；进一步需自定义 C/缓冲聚合，本轮未做。
