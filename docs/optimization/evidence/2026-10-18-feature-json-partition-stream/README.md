# 2026-10-18 分区流式读取替代单体 JSON：gene CDS 提取/整基因组流式读取

> 状态：已实施并通过门禁；真实 `primer-data` B73 测量。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8。

## 问题

`gff_features.json` / `repeat_features.json` 是**单行** 363 MB / 716 MB 的 JSON；旧的
`iter_feature_json` 用字符缓冲 `raw_decode`（每解析一条都要切片超大缓冲），全量流式读取实测
reference **50.2 s**、repeat **54.3 s**。依赖它的整基因组流式路径（gene CDS 三次扫描、repeat 全基因组分页）
因此非常慢。

## 变更

- 新增 `iter_feature_store(partition_dir, source_path)`：有分区 manifest 时按顺序流式读取每个 seqid 分区；
  没有分区时回退单体 JSON（迁移/异常场景）。
- 分区文件是逐行 JSON，`iter_feature_json` 新增逐行快速路径（C 解码器），任意格式自动回退旧扫描器。
- `extract_gene_cds` 与 repeat 全基因组分页改用 `iter_feature_store`。

## 结果（真实 B73）

| 操作 | 旧（单体 JSON） | 新（分区流式） | 提升 |
|---|---:|---:|---:|
| reference 特征流式读取（1,143,803 条） | 50.2 s | **3.79 s** | ~13× |
| repeat 特征流式读取（1,776,802 条） | 54.3 s | **7.22 s** | ~7.5× |
| 单次 gene CDS 提取（3 次扫描，`Zm00001eb000010`） | **148,938.5 ms** | **12,411.9 ms** | **12.0×** |
| 新旧提取结果对比 | — | **FASTA 序列完全一致**（仅 header 的 annotation_revision 字段不同） | — |

> 旧值 148,938.5 ms 是用旧单体流式解析器实际跑完整提取的耗时；新值 12,411.9 ms 为实际完整提取耗时
> （含 3 次扫描、FASTA 读取与拼接）。两者 FASTA 序列（除 header 的 annotation_revision）完全一致。
> 原始结果：[result.json](result.json)。

## 测试

`tests/test_feature_store_stream.py` 2 项：分区流式读取全部记录并在分区缺失时回退单体 JSON；
repeat 全基因组分页在单体文件被禁用时仍从分区读取全部记录。

## 限制

- 首次提取仍需 3 次流式扫描（科学逻辑要求），未合并成一次扫描。
- 单体 JSON 仍是兼容回退/迁移来源；新分区写入已带逐行格式。
- 未做并发提取压测；gene CDS 的真实浏览器/任务面板端到端未复测。
