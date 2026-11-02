# 2026-10-18（第 24 轮）FASTA 索引校验缓存：真实烟草读取从 3.9 s → 0.3 ms

> 日期：2026-10-18（第 24 轮，BUG/性能）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改索引格式/坐标语义/校验规则；仅缓存「已验证」结果并显式记录 TTL 取舍

## 1. 发现

排查第 23 轮浏览器「首次提取区域 619 ms」时，确认该数字是并发页面活动下的观测，并非服务端冷启动成本
（B73 旧索引：新进程首个 region 请求 40.7/43.7 ms，预热 3.9–5.5 ms）。但由此发现更严重的问题：

`_load_index` 每次坐标读取都会执行 `index_source_matches`；当索引记录了 `metadata.source.sha256`（新版本索引）时，
该调用会走 `payload_sha256`。**更正（第 27 轮）**：`payload_sha256` 自带进程内摘要缓存（stat 身份 key），
只有**进程内第一次读取（或文件 stat 变化后第一次）**才需要整份哈希（真实烟草 4.4 GiB = 3,712.7 ms）；
之后的读取即使不走索引缓存也只有 ~8–10 ms（`load_index` JSON 解析 + 校验调用）。
索引缓存把重复读取从 ~8–10 ms 降到 **0.3 ms**，并让并发首读只校验一次。B73/大豆旧索引无 sha 指纹，问题更小。

## 2. 修复

`GenomeService` 增加进程内**已验证索引缓存** `_index_cache`：

- key = `(genome_id, index mtime_ns/size, payload size/mtime_ns)`，`OrderedDict` LRU（上限 8）+ 锁；
- TTL 内命中直接返回，跳过 `load_index` 与整份 SHA；`_INDEX_CACHE_TTL_SECONDS = 30`；
- 重新索引/替换 payload 改变 stat → 立即失效；`delete_genome` 清理对应缓存条目；
- 取舍：原地改写 payload 并恢复旧 mtime 的情况最多滞后 30 s 被发现（原为每次读取校验），已在代码/证据中显式记录。

## 3. 结果（真实 `primer-data`，只读）

| 基因组 | sha 指纹 | 冷读取 | 缓存读取 |
|---|---:|---:|---:|
| B73 | 无 | 3.3 ms | **0.28 ms** |
| 烟草 | 有（4.4 GiB） | **3,923.2 ms**（进程首次 SHA） | **0.31 ms**（TTL=0 时 ~8–10 ms） |
| 大豆 | 无 | 0.4 ms | **0.23 ms** |

烟草进程首次读取 3.9 s（一次 SHA）；后续读取从「关闭索引缓存时 ~8–10 ms」降到 TTL 内 0.31 ms；读取内容长度一致。证据：
[索引校验缓存](evidence/2026-10-18-index-validation-cache/README.md)。

## 4. 测试

`tests/test_genome_index_cache.py` 4 项：二次读取不重复校验、索引文件变更即失效、payload 变更仍被拒绝、TTL 过期重新校验；
定向回归 **69 passed**。第 23 轮文档中的 619 ms 归因已同步更正。

## 5. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1907 passed, 1 skipped, 34 deselected, 1 warning, 376.72 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 6. 回滚单元

- 代码：`genome_service.py` 的 `_INDEX_CACHE_*`、`_index_cache`/锁与 `_load_index` 缓存逻辑、delete 清理，
  + `tests/test_genome_index_cache.py` 一起回滚；回滚后恢复「每次读取重新校验整份 SHA」（烟草每次 ~3.9 s）。
- 文档：本文件、索引校验缓存证据、第 23 轮归因更正、`plan.md` §46、`docs/README.md` 可独立回滚。

## 7. 未验证 / 仍开放

- 未做并发读取压测；未测 BGZF sha 指纹、LRU 8 淘汰、进程重启后的首读成本（仍为一次 SHA）。
- 30 s TTL 的函数级影响（比如外部 `cp -p` 原地替换）未做界外测试；需按威胁模型确认是否接受。
- 第 23 轮遗留的注释特性加载完成后的悬停/筛选交互仍未在浏览器确认。
- 正式 INP、真实远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 行库统计仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 8. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §46；新证据目录 `2026-10-18-index-validation-cache/`；
  第 23 轮「region 619 ms」归因更正。
