# 2026-10-18 特征分区常驻缓存预算：真实 B73 chr1 窗口查询

> 状态：已实施并通过门禁；真实 `primer-data`（B73 v5）只读测量。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8；`primer-data` B73 真实注释。

## 问题

`GenomeService` 的特征分区缓存预算硬编码为 **200 MiB**。B73 chr1 参考注释分区实测
**173,974 条 / 估算常驻 286.4 MiB**，超过预算 → 每次窗口查询都重新解析 50.7 MB JSON 并重新估算：
4 个窗口查询每次 **1,344.6–1,372.8 ms**，且缓存条目始终为 0。

## 变更

`Settings.feature_cache_max_mb`（env `PRIMER_FEATURE_CACHE_MAX_MB`，默认 **512**，非负；`0` 禁用常驻）
在 service 构造时读取；`README.md`/`.env.example` 已同步，配置契约测试通过。

## 结果（B73 chr1，`annotation_track=reference`，4 个不同窗口）

| 预算 | 缓存条目 | 第 1 次 | 第 2 次 | 第 3 次 | 第 4 次 | 进程 RSS |
|---|---:|---:|---:|---:|---:|---:|
| 200 MiB（旧硬编码） | 0 | 1,372.8 ms | 1,344.6 ms | 1,354.0 ms | 1,351.5 ms | 117.1 MB |
| 512 MiB（新默认） | 1（286.4 MiB） | 1,414.9 ms | **36.8 ms** | **36.8 ms** | **37.1 ms** | 277.6 MB |

后续窗口查询 **~36–37 ms**，相比旧值 **~1,350 ms 提升约 36×**；代价是常驻约 160 MB 额外 RSS（该分区 286.4 MiB 估算）。

## 限制（诚实记录）

- 重复注释（repeat）分区更大：B73 chr1 实测 **228,387 条 / 估算 518.1 MiB** > 512 MiB 预算，仍为 read-through，
  每次重复轨道窗口查询约 2.1 s；提高预算或做窗口桶索引是后续选项。
- 若不显式传 `annotation_track=reference`，`get_features` 会同时加载 gff+repeat（`kinds` 含 repeat），
  窗口查询同样约 2.1–2.3 s；调用方应显式指定 track（本工作台前端上下文查询已传 `reference`）。
- 未测 10 条以上大染色体的总内存上限；512 MiB 预算是单进程缓存上限，非 RSS 硬上限。
- 未做 HTTP/浏览器端到端复测；数值来自 service 层直接调用（同一代码路径）。

## 复现

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python docs/optimization/evidence/2026-10-18-feature-partition-cache/bench.py
```

原始结果：[result.json](result.json)；脚本：[bench.py](bench.py)。
