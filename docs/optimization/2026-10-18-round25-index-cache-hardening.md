# 2026-10-18（第 25 轮）索引校验缓存加固：并发首读、新建索引、LRU 淘汰

> 日期：2026-10-18（第 25 轮）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改索引格式/坐标语义/校验规则；缓存失效仍由 index/payload stat 身份保证

## 1. 背景

第 24 轮为 `_load_index` 加了已验证索引缓存。注：`payload_sha256` 自带进程级摘要缓存，重复读取本来就只需 ~8–10 ms（`load_index`+校验），索引缓存把它降到 TTL 内 0.3 ms；进程首次读取的 4.4 GiB SHA（~3.9 s）仍只发生一次。
本轮补三个边界：

1. **并发首读**：两个请求同时首次读取同一 genome 时，此前都会 miss 并各自执行整份 SHA；新增
   `_index_cache_load_lock` 串行化 cache miss，第一个校验后写入缓存，其余线程直接命中（同一进程内只校验一次）；
2. **新建索引后首读**：`index_genome` 刚流式读完 payload 并写入 `fasta_index.json`，本进程紧接着的坐标读取不应再哈希整份 payload。
   新增 `_remember_validated_index(...)`，写完索引即写入缓存（stat 身份仍防替换/重索引）；
3. **LRU 上限**：`_INDEX_CACHE_MAX_ENTRIES = 8`，超出淘汰最久未用；被淘汰 genome 下次读取重新校验。

## 2. 测试

`tests/test_genome_index_cache.py` 新增 3 项（共 **7 passed**）：

- 4 线程并发读取同一 genome：`index_source_matches` 只被调用 **1 次**，8 次读取结果一致；
- `index_genome` 之后本进程首次坐标读取：`index_source_matches` 调用 **0 次**（索引已记住）；
- LRU 上限 2 + 3 个 genome：3 次读取各校验一次，回读第一个（已被淘汰）再校验一次（总 4 次）。

既有测试（二次读取不重复校验、索引变更失效、payload 变更仍拒绝、TTL 过期重校验）继续通过。
定向回归（索引缓存 + promoter + design 坐标 + region 序列化）：**26 passed**。

## 3. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量；首跑因宿主线程耗尽导致 pytest watchdog `unable to start watchdog thread` 崩溃，重跑去掉 faulthandler 选项后全绿） | **1910 passed, 1 skipped, 34 deselected, 1 warning, 413.62 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 4. 回滚单元

- 代码：`genome_service.py` 的 `_index_cache_load_lock`、`_remember_validated_index` 与 `index_genome` 中的调用，
  + `tests/test_genome_index_cache.py` 新增 3 项一起回滚；回滚后并发首读会重复校验、新索引首读会重新哈希。
- 文档：本文件、索引缓存证据第 25 轮小节、`plan.md` §47、`docs/README.md` 可独立回滚。

## 5. 未验证 / 仍开放

- 真实烟草索引上未复测「新建索引→首读」路径（构建 4.4 GiB 索引成本高）；以合成索引单测覆盖。
- 未做高并发压测（>4 线程）与 LRU 8 的容量/内存测量。
- 30 s TTL 的取舍（原地改写并恢复 mtime）仍需按威胁模型确认。
- 注释特性加载后的悬停/筛选交互、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 行库统计仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §47；`2026-10-18-index-validation-cache/README.md` 增加第 25 轮小节。
