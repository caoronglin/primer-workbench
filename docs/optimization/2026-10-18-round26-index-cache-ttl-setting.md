# 2026-10-18（第 26 轮）索引缓存 TTL 可配置（所有者可关闭缓存）

> 日期：2026-10-18（第 26 轮，配置/功能）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：默认行为与第 24/25 轮一致（30 s TTL）；新增开关只改变校验频率，不改变索引/坐标语义

## 1. 背景

第 24/25 轮的索引校验缓存把带 SHA 指纹的索引读取从「每次 ~3.9 s（烟草 4.4 GiB）」降到 TTL 内 0.3 ms，
代价是「原地改写 payload 并恢复旧 mtime」最多滞后一个 TTL 才被发现。这是产品/威胁模型取舍，不应硬编码为不可选。

## 2. 变更

- `Settings` 新增 `index_cache_ttl_seconds: float = 30.0`（env `PRIMER_INDEX_CACHE_TTL_SECONDS`），
  校验非负；`0` 表示**关闭缓存**（每次读取都 `load_index` + SHA 严格校验）；
- `GenomeService` 在构造时读取该设置（`_index_cache_ttl_seconds`），命中判断与写入都遵循它；`0` 时不写缓存；
- `README.md` 配置表、`.env.example` 同步增补；`tests/test_config_contract.py` 自动校验文档/env 映射（34 passed）。

## 3. 行为

| 配置 | 行为 |
|---|---|
| 默认（30，或不设置） | TTL 内一次校验，多次读取复用；重新索引/替换立即失效 |
| `> 0` | 使用该秒数作为 TTL |
| `0` | 关闭索引缓存；每次坐标读取都重新走 `load_index`+校验（烟草实测 ~8–10 ms/次；整份 SHA 由 `payload_sha256` 的进程级摘要缓存保证只在进程首次/文件变化后发生一次） |

测试：`test_zero_ttl_env_disables_the_cache`（`PRIMER_INDEX_CACHE_TTL_SECONDS=0` 时两次读取校验两次）；
既有 7 项索引缓存测试（含并发/新建索引/LRU）继续通过；`test_genome_index_cache.py` **8 passed**、配置契约 **34 passed**。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量） | **1911 passed, 1 skipped, 34 deselected, 1 warning, 509.25 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 4b. 门禁过程中的一个兼容修复

首次全量门禁 3 项失败：部分测试用 `SimpleNamespace(max_parse_size=…, max_upload_size=…)` 替换
`genome_service.get_settings`，该假对象没有新字段；`GenomeService.__init__` 读取 TTL 时抛 `AttributeError`。
改为 `getattr(get_settings(), "index_cache_ttl_seconds", 30.0)`（缺字段时使用文档默认值），三项测试恢复，复跑全量绿。
这是**测试替身兼容**修复，不改变真实 Settings 行为。

## 5. 回滚单元

- 代码：`settings.py` 的 `index_cache_ttl_seconds` 字段/校验、`genome_service.py` 读取与 `0` 时跳过写入、
  测试 + README/.env.example 行一起回滚；回滚后恢复硬编码 30 s。
- 文档：本文件、索引缓存证据、`plan.md` §48、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- 未在真实烟草上复测 TTL=0 的端到端 HTTP 差异（第 27 轮直接测量为 ~8–10 ms/次）与「TTL=30 → 0.3 ms」的端到端 HTTP 差异（以第 24 轮直接测量为据）。
- 设置只在 service 构造时读取；运行中修改环境变量需重建 service（与其它设置一致的进程级语义，未单独测试）。
- 高并发/LRU 内存、真实烟草新建索引首读、注释交互浏览器确认、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §48；`README.md`/`.env.example` 配置表已更新。
