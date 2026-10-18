# 2026-10-18（第 13 轮）基因组列表 summary 视图：模板选择器冷加载 5.5×

> 日期：2026-10-18（第 13 轮，承接性能主线）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：全量/分页 API 行为、列表字段、刷新语义不变；summary 是**新增可选视图**，选择器语义明确

## 1. 问题与变更

第 12 轮实测设计页在 10,000 行库上冷加载全量 `/api/v1/genomes` 需 **4,172 ms / 5,575,519 B**，而模板选择器实际只用
`genome_id/name/indexed/sequence_count/seqids` 等身份字段，且全量路径每行都要做 manifest 刷新。

- **后端**：新增 `GET /api/v1/genomes?view=summary`（`limit/offset/q/source` 同全量页），复用 TTL/懒加载记录索引，
  **不做逐行 manifest 刷新**，只投影选择器字段（id/name/indexed/sequence_count/seqids/has_gff/has_bed/has_fai/has_repeat/
  fai_filename/resource_id/is_demo_resource/status + 同名冲突计数）。
- **前端**：`useGenomes()`（无参、6 个页面的模板选择器）改请求 summary；`{limit,offset,q,source}` 分页模式仍走完整行
  （库页需要完整字段）；选中模板后的详情仍由 `useGenome(id)` 获取，`seqids` 保留在 summary 中。

## 2. 结果

| 端点 / 场景 | 第 12 轮 | 第 13 轮 |
|---|---:|---:|
| 全量 `GET /gens`（10k 合成库，冷） | 3,884–4,172 ms / 5,575,219 B | 不变（仍 3,884 ms / 5,575,219 B，兼容路径） |
| `?view=summary` 冷首调 | — | **747.6 ms**，payload **2,480,963 B（−55.5%）** |
| `?view=summary` 热（TTL 内） | — | **146.2 ms** |
| 真实浏览器设计页列表请求 | 4,172 ms / 5,575,519 B | **764 ms / 2,481,263 B（约 5.5×）** |
| FCP（设计页） | 196 ms | 200 ms |
| 真实库 summary `seqids` 长度 | — | 20 / 4,748 / 685（B73/烟草/大豆，curl 验证） |

证据：[summary 基准](../optimization/evidence/2026-10-18-genome-list-summary/README.md)、[10k 浏览器证据](../optimization/evidence/2026-10-18-browser-10k-library/README.md)。

## 3. 测试

- 后端 `tests/test_genome_list_pagination.py` 新增 3 项（共 **27 passed**）：summary 与全量行在 selector 字段逐值一致；
  `q`/`source`/分页/`total` 正确；未知 `view` 422；summary 不做 manifest 刷新（分区 manifest 存在时 `has_gff` 保持持久化值，
  全量页会刷新为 True）；summary 省略 `specificity_indexes`/`annotation_feature_counts`/`annotation_filenames`。
- 前端默认 hook URL 改为 summary（hooks 测试更新）；全量前端 **84 files / 609 tests**、lint/build/资源同步/预算通过
  （gzip +10,342 B，上限 15,360 B）。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1891 passed, 1 skipped, 34 deselected, 1 warning, 420.87 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（已重新构建并同步） | 0 |
| 前端全量 / lint / build / budget | 84 files / 609 tests；+10,342 B（上限 15,360 B） | 0 |

## 5. 回滚单元

- 后端：`primer3/web/services/genome_service.py` 的 `_filter_records`/`_SUMMARY_FIELDS`/`list_genomes_summary_page` 与
  `primer3/web/api/v1/genome.py` 的 `view` 参数 + 3 项测试一起回滚；全量/分页行为不受回滚影响。
- 前端：`hooks.js::useGenomes` 默认 URL 改回 `/api/v1/genomes` + hooks 测试；重新构建同步 `web_assets`。
- 文档：本文件、summary 证据、浏览器证据小节、`plan.md` §35、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- summary 的 `has_gff/has_bed/has_fai` 来自持久化元数据、不做 manifest 对账（选择器只判断「有没有」）；展示派生状态的界面仍走全量/详情。
- payload 仍含 `seqids`（真实大基因组单行数十 KB），真实库收益小于合成 10k 库；未在真实 10k 行库测量。
- 真实浏览器「选中模板→染色体下拉」功能复核因 CDP 超时未完成，下轮重试；INP/移动端/多标签未测。
- 慢盘/冷盘、summary 并发、真实 10k 库统计分布未测。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §35；summary 证据目录与浏览器证据 README 已更新。
