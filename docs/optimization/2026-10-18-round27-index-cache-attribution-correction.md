# 2026-10-18（第 27 轮）索引缓存 TTL/内存真实验证与第 24–26 轮归因更正

> 日期：2026-10-18（第 27 轮，验证/文档真实性修正）
> 状态：**无产品行为变更（仅设置注释/README 描述与证据）**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改索引/坐标/校验行为；本轮只更正记录与配置说明

## 1. 本轮发现（重要更正）

第 24–26 轮把「带 SHA 指纹的索引读取」描述为「每次读取 ~3.9 s」。本轮真实数据复测发现这**不准确**：

- `payload_sha256` 自身已有**进程级摘要缓存**（key = path/size/mtime_ns/ctime_ns/inode），
  只有**进程内第一次读取（或文件 stat 变化后第一次）**才哈希整份 payload（烟草 4.4 GiB = 3,906.3 ms）；
- 关闭索引缓存（`PRIMER_INDEX_CACHE_TTL_SECONDS=0`）后，重复读取实测 **9.57 / 8.12 ms**，不是 ~3.9 s；
- 索引缓存的实际收益是：重复读取 **~8–10 ms → 0.31 ms（约 25–30×）**，并让并发首读只执行一次 `load_index`+校验；
- 第 25 轮的 `_remember_validated_index` 仍能避免「新建索引后本进程首读」的一次 SHA；这是独立的增益。

第 24–26 轮的文档、证据 README、`docs/README.md` 与 plan §46/§48 已同步更正；设置默认值与行为不变。

## 2. TTL 开关真实行为（烟草 4.4 GiB，`Chr01` 200 bp）

| 配置 | 首次读取 | 第二次读取 |
|---|---:|---:|
| 默认 TTL=30 | 3,906.3 ms（首次 SHA） | **0.32 ms** |
| `TTL=0`（关闭索引缓存） | 9.57 ms* | 8.12 ms |
| `TTL=0` 缓存条目数 | — | **0** |

\* 同进程内已由前一 service 预热了 `payload_sha256` 的摘要缓存，故首值体现的是索引加载成本。

## 3. 内存占用（三个真实基因组，LRU 8）

B73 125,287 B、烟草 810,140 B、大豆 3,332 B，合计 **≈0.9 MiB**；上限 8 时最坏为几 MiB 级，可接受。

## 4. 证据

[TTL/内存真实验证](evidence/2026-10-18-index-cache-ttl-and-memory/README.md)（`bench.py` + `result.json`）。

## 5. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `.venv/bin/python -m pytest tests/test_config_contract.py tests/test_genome_index_cache.py -q -o addopts=''` | **41 passed** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮未改前端） | 0 |
| 后端全量（本轮无产品行为变更） | 沿用第 26 轮 **1911 passed / 1 skipped / 34 deselected, exit 0** | 0 |

## 6. 回滚单元

- 本轮无产品行为变更；回滚 = 删除本文件与 TTL/内存证据、还原文档中的更正表述、还原 settings/README/.env 注释。

## 7. 未验证 / 仍开放

- 真实烟草上「文件 stat 变化后首读重新 SHA」的端到端 HTTP 复测未做；未测 8 个超大索引的 LRU 内存上限。
- 第 23 轮注释特性加载后的悬停/筛选交互、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 8. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §49；第 24–26 轮文档/证据与索引缓存证据 README 已更正。
