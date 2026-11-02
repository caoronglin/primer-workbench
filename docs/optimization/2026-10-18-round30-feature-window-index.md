# 2026-10-18（第 30 轮）特征分区字节偏移窗口索引：B73 窗口查询 1.35 s/2.4 s → 6–14 ms

> 日期：2026-10-18（第 30 轮，性能/架构）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改注释解析/坐标语义/科学参数；窗口重叠谓词与原全分区过滤逐字节一致（已对拍）

## 1. 问题

窗口查询（上下文面板、按坐标浏览）必须反序列化整条染色体分区：B73 chr1 参考 173,974 条 / 50.7 MB，
repeat 228,387 条 / 93.7 MB。第 28/29 轮靠提高常驻预算缓解，但 repeat 仍为 read-through ~2.1–2.4 s/次，
把预算提到 1024 可到 53.9 ms，代价 +341 MB RSS——不是好扩展路径。

## 2. 变更

- `feature_store` 写分区时**同步写字节偏移索引** `window_index/<seqid>.idx`：每个特征一行
  `[start, end, byte_offset, length]`，与分区文件在同一临时目录内原子发布；分区文件改为二进制写出以保证偏移精确。
- legacy 分区（无索引）**惰性构建**：扫描一次分区文件（每行一个紧凑 JSON）得到偏移，原子发布索引。
- `GenomeService` 窗口查询走 `read_window_features`：按区间过滤索引条目，只 `seek/read` 命中特征字节；
  进程内按 store generation 缓存解析后的索引（64 MiB 上限）；索引缺失/损坏/只读时自动回退原全分区路径。
- 非窗口查询（分页/全文扫描）保持原分区缓存路径不变；`include_ancestors` 的窗口层次查询同样受益。

## 3. 结果（真实 B73 chr1）

| 场景 | 参考轨道 | repeat 轨道 |
|---|---:|---:|
| 首次窗口查询（扫描建索引） | 1,317.6 ms | 1,866.7 ms |
| 同进程后续窗口查询 | **6.4–6.6 ms** | **8.1–8.2 ms** |
| 新进程首次查询（索引已持久化） | **91.4 ms** | **114.1 ms** |
| HTTP 首请求（服务启动后） | 139.8 ms | 121.1 ms |
| HTTP 后续请求 | **11.4–13.8 ms** | **12.5–13.2 ms** |

对照：旧全分区路径参考 1,344–1,373 ms/次、repeat 2,302–2,418 ms/次（或 1024 MiB 预算下 53.9 ms + 341 MB RSS）。
索引磁盘：B73 chr1 参考 5.9 MB、repeat 7.8 MB。正确性对拍：6 窗口 × 2 轨道 vs 强制全分区过滤，
total 与 feature_id 集合全部一致。证据：[窗口索引](evidence/2026-10-18-feature-window-index/README.md)。

## 4. 测试

新增 `tests/test_feature_window_index.py` 4 项：写索引后只读命中特征（含跨窗口长特征）、legacy 惰性构建可复用、
service 窗口查询不加载整个 gff 分区、分区 generation 变化后索引失效重读。

## 5. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量） | **1916 passed, 1 skipped, 34 deselected, 1 warning, 360.91 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 6. 回滚单元

- 代码：`feature_store.py` 的索引写入/构建/读取、`genome_service.py` 的窗口索引缓存与 `_iter_annotation_features`
  窗口分支、`tests/test_feature_window_index.py` 一起回滚；回滚后窗口查询回到全分区路径（第 28/29 轮状态）。
  已生成的 `window_index/` 派生文件可安全删除，不影响分区。
- 文档：本文件、窗口索引证据、`plan.md` §52、`docs/README.md` 可独立回滚。

## 7. 未验证 / 仍开放

- 未做浏览器 INP/交互复测（第 29 轮浏览器验证在索引之前）；首次建索引仍需一次扫描（legacy 分区 1.3–1.9 s）。
- 未测超大单特征跨多窗口的极端情况；>4 线程并发压测未做；索引缓存 64 MiB 的 LRU 行为未测边界。
- 未测只读数据目录下惰性建索引失败的回退（代码有回退路径但无直接测试）。
- 正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 8. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §52；新证据目录 `2026-10-18-feature-window-index/`；
  第 28/29 轮「提高预算换常驻」的说明补充窗口索引已替代该路径。
