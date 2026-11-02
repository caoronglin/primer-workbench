# 2026-10-18 未换行大染色体随机读取快路径

> 基线：`main` @ `0d7c117` + 既有未提交工作树。坐标语义（0-based 半开、`soft_masked`、空白/CRLF 处理）与索引格式不变。

## 问题（本会话性能画像实测）

256 MiB **单行**（未换行）FASTA 上，19 bp 随机区间读取为：
首 57 µs、**中 19.8 ms、尾 43.4 ms**（n=40）。原因：`line_width == length` 时 `_read_sequence_span`
仍从物理行首顺序扫到目标位置，读取量是 O(position)（`t3_reads.json`、`t3b_prefix_scan.json`）。
wrapped 60 列文件同场景约 55–60 µs，说明差距来自「单行」。

## 修复

`read_sequence` 在进入保守扫描前尝试 `_read_sequence_direct`：仅当
`line_width == length` 且 `line_bytes - length ∈ {0,1,2}`（证明物理行只有序列本体 + 无/LF/CRLF，
没有空格/tab 撑大行宽）时，直接 `seek(offset + start)` 读恰好 `end - start` 字节；
若窗口出现任何空白/换行字节、读不满或几何不满足，**回退到原有 wrapped 扫描**。因此旧工具/异常索引
不会被不可信快路径静默读错。BGZF 仍通过 `_open_fasta_binary`，快路径同样生效。

## 结果

`.tool-tmp/read-fastpath/`（脚本与结果已附本目录）：256 MiB 单行文件，37 个位置 × 3 轮 = 111 次读取，
新旧结果逐位置断言相等。

| 路径 | P50 | P95 |
|---|---:|---:|
| 旧 wrapped 扫描 | 25,300 µs（25.3 ms） | 45,734 µs（45.7 ms） |
| 新 `read_sequence` 快路径 | **51.1 µs** | **61.5 µs** |

约 **495× / 743×**（P50 / P95）改善；尾端位置旧路径实测 44.8 ms，新路径 ~0.05 ms。
warm page cache；不主张磁盘冷缓存收益。

## 回归（新增 `tests/test_fasta_indexer.py`）

- 8 MiB 单行记录：首/中/尾窗口值正确；读取字节数 `≤ wanted + 64 KiB`、每窗口 ≤2 次 read（防止退回 O(position) 扫描）。
- 单行 + LF/CRLF/无尾换行、大小写混合、`soft_masked=True/False` 全部与切片一致。
- 几何无法证明无空白（`line_bytes > length + 2`）→ 回退扫描，结果等于 `_read_sequence_wrapped`。
- 篡改/陈旧索引：索引声称无空白但请求窗口内实际含空格 → 快路径拒绝并回退，结果不含空白。
- BGZF 单行记录快路径正确。
- 既有区域读取/有界读取/克隆酶切测试保持通过：目标批次 **223 passed**。

## 复现

```bash
.venv/bin/python -m pytest tests/test_fasta_indexer.py tests/test_p1_fasta_stream_spaces.py tests/test_p1_bgzf.py tests/test_cloning_digest.py -q -o addopts=''
# 基准（256 MiB 文件写在脚本同目录，勿提交）
.venv/bin/python docs/optimization/evidence/2026-10-18-read-fastpath/bench_read.py
```

## 未验证 / 边界

- 含空格/tab 的「未换行」行仍走扫描路径（O(position)）；本次只优化可证明无空白的记录。
- 多行但等宽且恰好 `length == line_width` 的记录不可能存在（length 是总长），条件不会误判。
- 快路径依赖索引几何；若索引被外部工具写坏到"看似无空白"，仅能靠窗口内空白检查兜底（行外空白无法廉价证明）。
- 未做冷缓存、BGZF 压缩块跨越边界的极端性能测量。
