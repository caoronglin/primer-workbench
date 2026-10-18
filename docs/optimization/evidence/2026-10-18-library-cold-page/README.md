# 2026-10-18 模板库冷启动首页延迟（懒加载索引）

> 状态：已实施并通过门禁；只影响 `GET /api/v1/genomes?limit=…`（UI 库页）的**冷进程首次**路径；
> `list_genomes()` 全量 API 仍是逐行即时刷新（eager）路径，语义未变。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8；10,000 个合成 genome；fresh-process；本机 warn cache，非冷盘测量。

## 问题

第 6 轮之前页请求已有 TTL 快照，但**冷进程首次**打开库页仍要 2.18 s：为了排序/过滤 10,000 行，代码对每一行都执行
`get_genome_info` 的完整 manifest 刷新（feature partition 计数、specificity 目录检查），而页面实际只返回 50 行。

## 变更

`GenomeService` 新增懒加载索引（`_lazy_genome_records`）：

- 冷启动时只扫描目录 + 读取每行 `genome_meta.json` 的**轻量字段**（name/filename/annotation 文件名/resource 标记）用于排序、`q`/`source` 过滤和同名冲突计数；
- 记录打 `_PENDING_SNAPSHOT` 标记（绝不进入 API 响应），只对**实际返回的页行**调用 `get_genome_info` 做完整刷新，并用刷新后的快照替换缓存中的待刷新记录；
- 已有 `_genome_meta` 且元数据文件版本未变时直接复用；`list_genomes()`（全量、既有调用方/测试）仍走 eager 刷新，行为不变；
- 2 s TTL 快照与「服务层变更立即失效」语义沿用。

## 结果（10,000 行合成库，fresh process，HTTP）

| 指标 | 懒加载前 | 懒加载后 |
|---|---:|---:|
| 冷进程首页 `?limit=50` | **2,175.7 / 2,230.9 ms** | **600.8 / 681.2 ms（约 3.2–3.6×）** |
| 第二页（TTL 内） | 7.7 ms | 15.8 ms |
| TTL 过期后再次首页 | — | 461.9 ms（第 8 轮；第 9 轮按元数据版本复用后 **209.4 ms**） |
| 全量 GET `/api/v1/genomes`（独立 fresh process） | 约 2.0–2.2 s（第 3 轮口径） | 4,402 ms（同机本轮负载较高；该路径代码未变，见下） |
| 首页行字段 | 完整 | 完整（返回行仍做完整刷新；测试断言 `features_count`/`has_gff`/冲突标记与全量一致） |

- 收益来自「只刷新返回页」：首页仍返回 50 行完整字段，但不再为未展示的 9,950 行做 manifest 刷新。
- 代价：冷首页顺带预热全量列表的行为没有了；后续全量 `GET /genomes` 仍需自己的冷加载（与从未打开库页时一致）。
  全量路径代码/语义未变，本轮独立 fresh-process 测得 4.4 s，与第 3 轮的 2.0–2.2 s 不可直接比较（本轮同机全量门禁也从 273 s 变为 462 s，宿主负载明显更高）。

## 测试

`tests/test_genome_list_pagination.py` 新增 4 项（共 18 项）：

- 冷首页只刷新返回行：`_genome_meta` 中只有 1 条（3 行库、limit=1），返回行 `features_count=9`/`has_gff=True`，响应不含 `_PENDING_SNAPSHOT`；
- 冷页行与 eager 全量列表的 id/name/冲突/features 一致；
- 冷页 `source=reference`/`upload` 过滤使用轻量元数据里的 resource 标记；
- 冷页同名冲突计数在刷新前就算好。

## 复现

```bash
.venv/bin/python docs/optimization/evidence/2026-10-18-library-cold-page/bench_cold.py    # 建 10k 合成库并测冷首页
.venv/bin/python docs/optimization/evidence/2026-10-18-library-cold-page/bench_cold2.py   # 独立 fresh process：冷全量 / 冷首页+TTL 后
.venv/bin/python -m pytest tests/test_genome_list_pagination.py -q -o addopts=''
```

## 未验证 / 限制

- warm page cache、单机；未在冷盘/慢盘测量（冷首页 IO 主要是 10,000 个 `genome_meta.json` 读取，慢盘会更慢）。
- 真实库只有 3 行，无法体现 10,000 行真实库的冷首页；10,000 行合成库的规模代表性有限。
- 未在真实浏览器测首屏 LCP；未测并发多个库页请求。
- 「首页顺带预热全量列表」不再发生，若有调用方依赖打开库页后的全量 GET 速度，需要重新评估（当前无此依赖）。
