# 2026-10-18（第 28 轮）特征分区缓存预算可配置并提高默认值：B73 chr1 窗口查询 1,350 ms → 37 ms

> 日期：2026-10-18（第 28 轮，性能/配置）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改注释解析/坐标语义/科学参数；仅改变特征分区常驻缓存预算与配置入口

## 1. 问题

第 23 轮浏览器观察「注释特性仍在加载」追查到：`GenomeService` 特征分区缓存预算硬编码 **200 MiB**；
B73 chr1 参考注释分区 **173,974 条 / 估算常驻 286.4 MiB**，超预算 → 每次窗口查询重新解析 50.7 MB JSON +
重新估算（~700 ms），4 个窗口每次 **1.35 s**，同一套注释无法复用。

## 2. 变更

- `Settings.feature_cache_max_mb`（env `PRIMER_FEATURE_CACHE_MAX_MB`，默认 **512**，非负；`0` 禁用常驻）
  替代硬编码 200 MiB；service 构造时读取（`getattr` 兼容既有测试替身）；
- `README.md` 配置表、`.env.example` 同步；配置契约测试通过；
- 新增 `test_feature_cache_budget_follows_settings`（0 预算不常驻、128 预算正确换算）。

## 3. 结果（真实 B73 chr1，`track=reference`，4 个窗口）

| 预算 | 缓存条目 | 第 1 次 | 第 2 次 | 第 3 次 | 第 4 次 |
|---|---:|---:|---:|---:|---:|
| 200 MiB（旧） | 0 | 1,372.8 ms | 1,344.6 ms | 1,354.0 ms | 1,351.5 ms |
| 512 MiB（新默认） | 1（286.4 MiB） | 1,414.9 ms | **36.8 ms** | **36.8 ms** | **37.1 ms** |

后续窗口查询 **~36–37 ms（约 36×）**；额外常驻 RSS 约 160 MB（进程 117.1 → 277.6 MB）。
证据：[特征分区缓存](evidence/2026-10-18-feature-partition-cache/README.md)。

## 3b. 后续（第 30 轮）

第 30 轮引入持久化字节偏移窗口索引后，坐标窗口查询不再依赖把整条分区常驻（repeat 窗口 6–8 ms）；
本轮的常驻预算对「整分区读取/分页」仍有意义。

## 4. 限制

- repeat 分区更大（B73 chr1 估算 518.1 MiB > 512 预算），仍 read-through（~2.1 s/次）；bucket 索引/更高预算留作后续。
- 不显式传 `track=reference` 时 `get_features` 会同时加载 gff+repeat；前端上下文查询已显式传 reference。
- 未测 10 条以上大染色体的总内存；未做 HTTP/浏览器端到端复测（service 层同一路径）。

## 5. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量） | **1912 passed, 1 skipped, 34 deselected, 1 warning, 472.31 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 6. 回滚单元

- 代码：`settings.py` 的 `feature_cache_max_mb` 字段/校验、`genome_service.py` 构造时读取、
  `test_feature_cache_budget_follows_settings`、README/.env.example 行一起回滚；回滚后恢复硬编码 200 MiB。
- 文档：本文件、特征分区缓存证据、`plan.md` §50、`docs/README.md` 可独立回滚。

## 7. 未验证 / 仍开放

- repeat 轨道分区常驻（需要更高预算或窗口桶索引）；不传 track 时的重复加载；
- 浏览器端上下文面板端到端复测（特性加载 1.4 s 首查 + 37 ms 后续，是否改善实际观感）；
- 高并发/LRU 内存、真实烟草「新建索引→首读」、注释交互、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 8. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §50；新证据目录 `2026-10-18-feature-partition-cache/`。
