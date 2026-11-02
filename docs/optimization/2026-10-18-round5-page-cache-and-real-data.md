# 2026-10-18（第 5 轮）页缓存 TTL 与真实数据验证

> 日期：2026-10-18（第 5 轮，承接同日性能主线）
> 状态：**已实施并通过本地门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：未修改 Tm、3′、评分、坐标语义或默认设计参数；`list_genomes()` 全量路径保持即时刷新语义

## 1. 页请求短 TTL 记录快照

第 4 轮后页请求仍有 138 ms：每次都要对全库逐条做 2 次 `os.stat` 签名校验（10,000 行 = 20,000 次）。
本轮在 `GenomeService` 增加**短 TTL 记录快照**（2 s）：

- `list_genomes_page()` 复用同一份已排序、已刷新记录索引（含同名冲突计数）；
- 任何服务层变更（上传/索引/改名/删除/注释发布/FAI）会清空 `_list_cache`，id 集变化使快照立即失效；
- `list_genomes()`（全量、既有调用方/测试路径）仍走逐请求即时刷新，语义不变；
- 直接改磁盘的编辑最多滞后 2 s，属显式取舍；已用可注入时钟测试钉住 TTL 前后与失效行为。

| 指标（10,000 行合成库） | 第 4 轮 | 第 5 轮 |
|---|---:|---:|
| 服务层 page(50) | 138 ms | **0.47 ms** |
| 服务层 page + q | ~166 ms | **8.6 ms** |
| 服务层 page + source | ~156 ms | **1.4 ms** |
| HTTP `?limit=50` | 178 ms / 27,952 B | **6.0 ms / 27,952 B** |
| HTTP `?limit=50&offset=50` | ~178 ms | **5.9 ms** |
| HTTP `?limit=50&q=…` | 206 ms / 6,178 B | **14.2 ms / 6,178 B** |
| HTTP `?limit=50&source=reference` | 206 ms | **5.0 ms** |
| HTTP 全量（兼容路径） | 546–595 ms / 5.48 MB | 356 ms / 5.48 MB |

测试新增 2 项（TTL 内复用、过期后见磁盘编辑、`rename_genome` 立即失效、全量仍即时）；`tests/test_genome_list_pagination.py` 共 **14 passed**。
证据与说明：[列表证据](../optimization/evidence/2026-10-18-genome-list-fast/README.md)。

## 2. 真实数据验证（B73 / 烟草 / 大豆，只读）

[真实数据证据](../optimization/evidence/2026-10-18-real-data-index-verify/README.md)：

| 文件 | 大小 | 序列/总长 | 当前实现墙钟 | 每 GiB | 峰值 RSS |
|---|---:|---|---:|---:|---:|
| B73 maize | 2,107 MiB | 685 / 2.182 Gbp | **6,437 ms** | 3,128 ms/GiB | 108.6 MiB |
| Tobacco | 4,191 MiB | 4,748 / 4.322 Gbp | **12,687 ms** | 3,100 ms/GiB | 113.2 MiB |
| Soybean | 976 MiB | 20 / 1.011 Gbp | **2,984 ms** | 3,129 ms/GiB | 113.3 MiB |

- 每 GiB 稳定在 3.10–3.13 s（与合成 128 MiB 基准 3.45× 的比例一致），内存有界 ~110 MiB。
- B73 旧/新实现单次配对：**17,959 → 7,135 ms（2.52×）**；几何/序列数/总长一致。
- 首条记录 19 bp 与原始文件字节独立比对一致；末条记录读取成功。真实库列表冷 2,855 ms / 热 0.05 ms / page 0.06 ms。
- 单次/半 warm 缓存测量；不主张跨机器或冷缓存承诺。

## 3. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1840 passed, 1 skipped, 34 deselected, 1 warning, 271.29 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 4 轮 84 files / 609 tests、lint/build/资源同步/预算通过 | 0 |

## 4. 回滚单元

- TTL 快照：`primer3/web/services/genome_service.py` 的 `_cached_genome_records`/`_page_rows` 与 TTL 常量，
  + `tests/test_genome_list_pagination.py` 新增 2 项一起回滚；`list_genomes()`/`get_genome_info` 语义不变。
- 文档与真实数据证据：本文件、各证据 README、`plan.md` §27、`docs/README.md` 可独立回滚。

## 5. 未验证 / 仍开放

- TTL 取舍：直接改磁盘的编辑最多滞后 2 s；服务层变更立即失效。是否有产品层更严格的即时性要求需所有者决定。
- 真实数据仅单次/半 warm 缓存；B73 旧/新只有一对；未对烟草/大豆做旧实现 A/B。
- 未对每条 contig/每个窗口做全量一致性比对；未验证 BGZF 大文件、极端不规则换行。
- 列表冷首调 ~2.0–2.9 s（一次进程生命周期）；真实浏览器未在 10,000 行真实库计时。
- 上传管线「消除压缩暂存写+读」的单遍流式改造未做（收益约一次 40–50 MiB 压缩字节写+读；需保持 hash 校验错误优先级，风险中等）。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放；mm 提供商 subagent 在本轮真实数据任务上再次失败，测量由 Lead 完成。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §27；列表证据与真实数据证据已更新。
