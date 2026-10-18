# 2026-10-18 特征分区字节偏移窗口索引：真实 B73 chr1 窗口查询

> 状态：已实施并通过门禁；真实 `primer-data`（B73 v5）测量。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8；本轮为真实 store 生成了派生索引文件（`window_index/`）。

## 问题

窗口查询（上下文面板、按坐标浏览）此前必须反序列化整条染色体的特征分区：
B73 chr1 参考分区 173,974 条 / 50.7 MB JSON，repeat 228,387 条 / 93.7 MB JSON。
即使有 512 MiB 分区缓存，repeat 仍因 518 MiB 估算超预算而每次 read-through ~2.1 s；
提高预算到 1024 可缓存但常驻 +341 MB RSS。

## 变更

`feature_store` 写入分区时**同时写字节偏移索引**（`window_index/<seqid>.idx`，每个特征一行 `[start,end,byte_offset,length]`），
并保留 legacy 分区的**惰性索引构建**（扫描一次分区文件、原子发布索引）。
`GenomeService._iter_annotation_features` 在带 `seqid + region` 的查询中走 `read_window_features`：
按区间过滤索引条目，只 `seek/read` 命中的特征字节；进程内按 store generation 缓存解析后的索引（64 MiB 上限）。
索引缺失/损坏/只读等失败自动回退到原全分区路径。

## 结果（真实 B73 chr1）

| 场景 | 参考轨道 | repeat 轨道 |
|---|---:|---:|
| 首次窗口查询（无索引，需扫描建索引） | 1,317.6 ms | 1,866.7 ms |
| 同进程后续窗口查询 | **6.4–6.6 ms** | **8.1–8.2 ms** |
| 新进程首次查询（索引已持久化） | **91.4 ms** | **114.1 ms** |
| HTTP：服务启动后首个请求 | 139.8 ms / 6,230 B | 121.1 ms / 5,225 B |
| HTTP：后续请求 | **11.4–13.8 ms** | **12.5–13.2 ms** |

对照旧路径：参考轨道每次 1,344–1,373 ms、repeat 每次 2,302–2,418 ms（或 1024 MiB 预算下 53.9 ms + 341 MB RSS）。
索引文件大小：B73 chr1 参考 **5.9 MB**、repeat **7.8 MB**；解析后的索引在 64 MiB 进程缓存内（切轨道命中）。

正确性：6 个窗口 × 2 个轨道与「强制全分区过滤」的结果逐一对比（total 与 feature_id 集合）**全部一致**
（含跨窗口长特征、边界相接特征）。

## 限制

- 首次为 legacy 分区建索引仍要扫描一次（B73 chr1 1.3–1.9 s）；之后跨进程复用。新写入的分区直接带索引。
- 窗口索引按特征 `start`/`end` 字节偏移构造；若外部非本写入器修改分区文件导致偏移失效，
  `json.loads` 失败会回退全分区路径（不返回错误数据）。
- 未测超大单特征（跨多个窗口按偏移读取，仍是 O(命中数)）；未做 >4 线程并发压测（进程内索引缓存有锁）。
- 不传 `track` 时仍会同时查询 gff+repeat；窗口路径下两者都走索引，成本已降到 ~10–15 ms。
- 未做浏览器 INP 复测（第 29 轮浏览器交互验证为索引实施前）。

## 复现

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python docs/optimization/evidence/2026-10-18-feature-window-index/bench.py
```

原始结果：[result.json](result.json)；脚本：[bench.py](bench.py)。

## 浏览器复测（第 31 轮，索引已生效）

同一真实 B73 + Chromium 路径（B73 → chr1:100000 → 提取区域 → 等待注释特性 → 点击详情）：

| 指标 | 索引前（第 29 轮） | 索引后（第 31 轮） |
|---|---:|---:|
| 注释特性出现等待 | 3,154 ms | **100 ms** |
| `features?type=cds` | 3,927 ms | **217 ms** |
| `features?...track=reference&include_ancestors=true` | 未单独记录 | **347 ms** |
| `features?...track=repeat` | 3,831 ms | **241 ms** |
| 提取完成 | 707 ms | **202 ms** |
| 500 bp 提取 region | 691 ms | 120 ms |

截图：`design-real-b73-feature-interaction-after-index.png`（浏览器证据目录）。
说明：这些是页面上首次请求（索引解析 + 首查），后续同窗口请求按 service/HTTP 为 ~6–14 ms。
