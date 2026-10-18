# 2026-10-18（第 3 轮）性能优化：wrapped 索引构建与模板库列表

> 日期：2026-10-18（第 3 轮，承接同日第 2 轮性能主线）
> 状态：**已实施并通过本地门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 科学边界：未修改 Tm 模型、3′ 规则、评分常数、坐标语义或默认设计参数；索引 JSON 格式与列表 API 既有字段兼容
> 用户指示（2026-10-18，延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线

## 1. 性能优化（均已量化验证）

| 优化 | 变更 | 结果 | 证据 |
|---|---|---|---|
| wrapped FASTA 索引构建块级计数 | 在逐行状态机前加块级快路径：完整的行块用带区间 `bytes.count`（memchr）精确扣换行/空白/CR；头部、混合终止符、行内 CR、几何未知一律回退逐行；chunk 内失败后不再重试，避免二次复杂度 | 128 MiB/60 列 单条 **1,370 → 397 ms（3.45×）**；20 条 **1,341 → 396 ms（3.39×）**；32 MiB+末行短 **331 → 100 ms（3.32×）**；单行大染色体 166.8 → 166.5 ms（无回退）；差分 36 输入 × 8 chunk = **288 次比较 0 差异** | [wrapped-index-fast](../optimization/evidence/2026-10-18-wrapped-index-fast/README.md) |
| 模板库列表刷新签名缓存 | 每 genome 以 `(genome_meta.json (mtime,size), 基因组目录 mtime)` 为签名；签名未变直接返回已刷新快照，跳过 manifest 重算；列表用字符串路径 `os.stat` 快速校验并只复制顶层 dict；`_list_cache` 只存 id | 10,000 行服务层热 **1,205–1,315 → 155–168 ms（7.8×）**；冷 2,626 → 2,018 ms | [genome-list-fast](../optimization/evidence/2026-10-18-genome-list-fast/README.md) |
| 列表 API 分页/过滤 | `GET /api/v1/genomes` 新增可选 `limit`(1..500)/`offset`/`q`（大小写不敏感，匹配 name/filename/annotation 文件名）；响应新增 `total/limit/offset`；无参数保持全量兼容 | HTTP 全量 10,000 行 **2,002 → 546 ms（3.7×）**；`?limit=50` **211 ms / 27,952 B**；越界 offset、非法参数 422、q 过滤均有回归测试 | 同上 |

## 2. 正确性

- 索引：提交回归覆盖 4 宽度 × 2 换行 × 6 chunk 的几何与独立朴素解析逐字段一致；空格/不规则行/空行；块级计数函数被真实调用；
  既有区域读取/有界读取/单行/BGZF 测试全部通过。`.tool-tmp/index-fast/parity.py` 对 36 种输入 × 8 chunk 与变更前模块做差分，
  含重复 ID 异常类型/消息一致。
- 列表：新增 `tests/test_genome_list_pagination.py`（10 项）覆盖排序/缓存复用、元数据重写后刷新、外部新增 annotation partition
  （仅目录 mtime 变化）后 `features_count`/`has_gff` 刷新、rename 失效、分页/过滤/422、跨页同名冲突按全库计算。
- 定向回归（新分页 + 删除并发 + registry 压力 + 同名冲突 + 派生模板持久化 + 10,000 行库基准）：**47 passed**。

## 3. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1836 passed, 1 skipped, 34 deselected, 1 warning, 273.68 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 1/2 轮 82 files / 599 tests（本轮无前端源码改动） | 0 |

## 4. 回滚单元

- 索引块级快路径：`primer3/web/genome/fasta_stream.py` 的 `_count_clean_sequence_block` + index_fasta 中块级分支，
  与 `tests/test_fasta_indexer.py` 新增测试一起回滚（不动 `_INDEX_CHUNK`/分块读取/保存原子性）。
- 列表缓存与分页：`primer3/web/services/genome_service.py`（签名缓存/列表快速路径）与 `primer3/web/api/v1/genome.py`
  （分页参数）+ `tests/test_genome_list_pagination.py` 一起回滚；无持久化格式变化。
- 文档：本文件、各证据 README、`plan.md` §25、`docs/README.md` 可独立回滚。

## 5. 未验证 / 仍开放

- **前端尚未消费分页参数**：`GenomeLibraryPanel` 仍用全量列表做客户端分页/搜索/来源筛选，列表首屏仍支付 546 ms + 5.48 MB；
  下一步需把搜索/来源/页码状态改为受控并给 API 增加 `source` 过滤，目标 ~200 ms + ~28 KB。
- 服务端分页仍在全量结果后切片（211 ms 中约 155 ms 是全量快照）；按页构建可再降到 <100 ms。
- 列表冷首调仍 ~2.0 s（一次进程生命周期）；未做跨进程缓存。
- 目录 mtime 只反映目录项变化；外部工具原地改写分区文件内容而不改目录项时刷新可能延迟。
- 索引剩余 ~400 ms 为读取 + 四次区间内存扫描；未做 BGZF 大数据/冷缓存对照，未在真实 B73/烟草数据上重测。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放，不得写成已验证。
- 本轮 mm 提供商 subagent 在实现任务上再次中途失败且未留改动（已如实记录）；两项优化由 Lead 完成并补齐测试与基准。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §25。
- 证据目录：`2026-10-18-wrapped-index-fast/`、`2026-10-18-genome-list-fast/`；性能画像更新（`2026-10-18-perf-profile/`）。
