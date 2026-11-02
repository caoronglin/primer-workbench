# 2026-10-18 gene CDS 提取的列式 CDS 存储（内存与速度）

> 状态：已实施并通过门禁；真实 B73 数据对比。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8。

## 变更

第 38 轮单次扫描为每行 CDS 保存一个 `_CdsRecord`（含 frozenset parents），峰值 RSS 441.7 MB。本轮改为：

- 列式数组保存 `seqid/start/end/strand/phase/parent_text/gene_id/transcript_id`；
- `seqid`/`strand`/`gene_id`/`transcript_id` 字符串 `sys.intern` 复用；
- 分组只保存命中行的索引，拼装时才为选中行构造 5 字段 `_CdsRecord`；
- 父关系在分组时按需 `split(",")`，不再为每行创建 frozenset。

## 真实 B73 结果（5 个基因，输出与第 38 轮逐字节一致）

| 基因 | 结果一致 | 第 38 轮 ms | 本轮 ms | 提速 |
|---|---:|---:|---:|---:|
| Zm00001eb000010 | 是 | 5,877.3 | 5,011.3 | 1.17× |
| Zm00001eb100000 | 是 | 5,718.9 | 4,968.1 | 1.15× |
| Zm00001eb300000 | 是 | 5,810.4 | 4,995.6 | 1.16× |
| Zm00001eb500000（无 CDS） | 是 | 5,661.9 | 4,831.3 | 1.17× |
| Zm00001eb700000（无 CDS） | 是 | 5,582.3 | 4,897.1 | 1.14× |

- 峰值 RSS：**441.7 MB → 318.2 MB（−28%）**；
- 相对第 36 轮优化前单体 JSON 路径（148.9 s），累计约 **30×**。
原始数据：[columnar.json](columnar.json)、[result.json](result.json)。

## 测试

`tests/test_gene_cds.py` **20 passed**；真实数据 5 基因对拍（含 2 个无 CDS 错误路径）。

## 限制

- 峰值 RSS 仍随 CDS 行数增长（受 `MAX_CDS_SEGMENTS` 保护，但不是硬 RSS 界）；未做并发压测。
- 未做真实 HTTP/任务面板端到端复测。
