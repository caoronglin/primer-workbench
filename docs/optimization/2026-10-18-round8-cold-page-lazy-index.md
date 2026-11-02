# 2026-10-18（第 8 轮）模板库冷启动首页懒加载索引

> 日期：2026-10-18（第 8 轮，承接性能主线）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：列表字段、排序、冲突标记、`q`/`source` 过滤语义、全量 `list_genomes()` 即时刷新语义均不变

## 1. 问题与变更

TTL 快照让热路径降到毫秒级，但**冷进程首次**打开库页仍要 2.18 s：为了排序/过滤 10,000 行，代码对每一行都跑
`get_genome_info` 的完整 manifest 刷新，而 UI 只返回 50 行。第 8 轮增加**懒加载索引**：

- `_lazy_genome_records()`：冷启动只扫描目录 + 读每行 `genome_meta.json` 的轻量字段用于排序、过滤、同名冲突计数；
- 待刷新记录打 `_PENDING_SNAPSHOT` 标记（不进入 API 响应），只对实际返回页行做完整刷新，并用刷新快照替换缓存记录；
- 已有 `_genome_meta` 且元数据版本未变时直接复用；全量 `list_genomes()` 仍走 eager 刷新；
- 2 s TTL 与服务层变更立即失效语义沿用；`get_genome_info` 的删除窗口守卫等不受影响。

## 2. 结果（10,000 行合成库，fresh process，HTTP）

| 指标 | 变更前 | 变更后 |
|---|---:|---:|
| 冷进程首页 `?limit=50` | **2,175.7 / 2,230.9 ms** | **600.8 / 681.2 ms（约 3.2–3.6×）** |
| 第二页（TTL 内） | 7.7 ms | 15.8 ms |
| TTL 过期后首页 | — | 461.9 ms |
| 首页行字段完整性 | 完整 | 完整（返回行仍完整刷新；测试与全量列表逐字段对照） |

代价：冷首页不再顺带预热全量列表；后续全量 `GET /genomes` 需自己的冷加载（与从未打开库页一致）。全量路径代码未变，
本轮独立 fresh-process 测得 4.4 s，与第 3 轮 2.0–2.2 s 不可直接比较（本轮同机全量门禁 462 s vs 早前 273 s，宿主负载明显更高）。
证据：[冷启动首页证据](evidence/2026-10-18-library-cold-page/README.md)。

## 3. 测试

`tests/test_genome_list_pagination.py` 新增 4 项（共 **18 passed**）：

- 冷首页只刷新返回行（3 行库/limit=1：`_genome_meta` 仅 1 条；返回行 `features_count`/`has_gff` 为刷新后值；无 `_PENDING_SNAPSHOT` 泄漏）；
- 冷页行与 eager 全量列表的 id/name/冲突/features 一致；
- 冷页 `source=reference`/`upload` 过滤使用轻量元数据里的 resource 标记；
- 冷页同名冲突计数在刷新前完成。

既有列表/删除并发/同名冲突/feature store 定向回归 60 passed；TTL 语义测试（复用、过期、服务变更立即失效、全量仍即时）继续通过。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1853 passed, 1 skipped, 34 deselected, 1 warning, 275.74 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 4/5 轮 84 files / 609 tests、lint/build/预算通过 | 0 |

## 5. 回滚单元

- 代码：`primer3/web/services/genome_service.py` 的 `_scan_genome_ids`/`_read_index_metadata`/`_lazy_genome_records`、
  `_PENDING_SNAPSHOT` 标记与 `_page_rows` 的按行刷新，与 `tests/test_genome_list_pagination.py` 新增 4 项一起回滚；
  回滚后页请求恢复「全量 eager 索引 + TTL」行为。
- 文档：本文件、冷启动证据、`2026-10-18-genome-list-fast/README.md` 冷启动小节、`plan.md` §30、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- warm page cache、单机；慢盘/冷盘下 10,000 个 `genome_meta.json` 读取更慢，未测；真实库仅 3 行，未体现 10k 真实库。
- 未在真实浏览器测首屏 LCP；未测并发库页请求。
- 冷首页不再预热全量列表：若有调用方依赖「打开库页后全量 GET 变快」，需重新评估（当前无此依赖）。
- 后续可选：TTL 过期后的重建改为「按元数据版本复用旧索引」（当前 461.9 ms），进一步降到百毫秒级。
- 列表冷全量（eager）路径仍是 ~2 s 量级（宿主负载相关）；未优化。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §30；列表证据 README 增加冷启动小节；新证据目录 `2026-10-18-library-cold-page/`。
