# 2026-10-18 窗口索引全染色体随机对拍审计（真实 B73 v5）

> 状态：验证证据（由委派的 subagent 运行审计脚本，Lead 复核 `result.json`/`audit.py` 后归档）。
> 数据集：真实 `primer-data` B73 v5；reference 轨道 190 条序列、repeat 轨道 685 条序列。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8；随机种子规则见 `result.json.environment`。

## 方法

- 每条序列生成 20 个随机窗口（跨度 1 bp–100 kb）+ 3 个边界窗口（1、单碱基末端、末端 5 kb），
  `page=1,page_size=50,include_ancestors=true`；
- 同一窗口分别走**窗口索引路径**（`_load_feature_window` 原样）与**强制全分区路径**
  （`svc._load_feature_window = lambda *a, **k: None`），比较 `total` 与首页 `feature_id` 顺序；
- 只读保护：真实上传目录不被写入；审计使用工作区内符号链接 overlay（分区/manifest/FASTA 均指向原 inode），
  仅 `window_index/` 是 overlay 中的真实目录；独立 `.annotation-write.lock` 避免触碰真实锁；
- 路径区分自检：窗口臂必须由 `read_window_features` 真实服务（reference 命中 gff、repeat 命中 repeat），
  全分区臂不得触碰 `_load_feature_window`/`read_window_features`；
- 按 feature 数升序处理、逐序列清理缓存；`_feature_cache_max_bytes = 1 GiB`。

## 结果

| 轨道 | 测试序列 | 查询数 | 不一致 | 跳过 | 错误 | 窗口 P50 | 全分区 P50 | 耗时 | 峰值 RSS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| reference | 190 | 4,370 | **0** | 0 | 0 | 1.90 ms | 1.34 ms | 46.6 s | 363.4 MB |
| repeat | 685 | 15,755 | **0** | 0 | 0 | 1.06 ms | 0.60 ms | 101.9 s | 604.3 MB |
| **合计** | **875** | **20,125** | **0** | **0** | **0** | — | — | — | 604.3 MB |

说明：P50 是逐窗口合并值，大多数序列的分区很小，全分区路径在**小分区**上反而更快；
在最大染色体 chr1 上窗口索引明显更快：

- reference chr1：窗口 **15.2 ms** vs 全分区 **66.47 ms**（`max_total=293`）；
- repeat chr1：窗口 **11.22 ms** vs 全分区 **55.6 ms**（`max_total=112`）；
- 窗口索引对 chr1 的首次使用含建索引冷启动（reference `fast_cold_ms=72.89`，repeat `91.12`）。

路径区分自检摘录（`path_distinctness.checks`）：reference chr1 窗口臂 `gff` calls=2/fallbacks=0/features=212，
`byte_offset_reads=2`；全分区臂 `window_load_calls=0`、`window_features_returned=0`。repeat 同样由 repeat 分区服务。

## 原始数据

- [result.json](result.json)：20,125 次查询逐序列明细、P50/P95、路径自检、`mismatches=[]`、`skipped=[]`、`errors=[]`；
- [audit.py](audit.py)：可复现脚本（工作区 overlay 路径可通过 `PRIMER_AUDIT_OVERLAY` 覆盖）。

## 限制

- 审计为单进程顺序执行；未做并发。
- P50 受小分区数量影响，不能解读为「窗口索引在所有序列上都更快」；大分区收益见 chr1。
- overlay 由审计脚本创建在工作区（`primer-data-audit-overlay/`，被 `.gitignore` 的 `primer-data*/` 覆盖），
  真实 `primer-data/uploads` 未被写入；审计结束后 overlay 可安全删除。
- 该结果由委派 subagent 运行；Lead 复核了 `result.json` 的 summary/tracks/path_distinctness 并归档，
  未逐条重跑 20,125 次查询。
