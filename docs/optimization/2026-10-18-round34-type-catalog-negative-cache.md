# 2026-10-18（第 34 轮）类型目录构建失败的负缓存（避免只读存储反复全量扫描）

> 日期：2026-10-18（第 34 轮，BUG/性能加固）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改变类型统计口径/筛选规则；只避免失败后的重复扫描

## 1. 问题

第 33 轮为旧注释存储加入惰性类型目录构建。若存储只读（或构建持续失败），每次
`GET /feature-types` 都会重新尝试扫描整条注释（B73 reference 3.8 s、repeat 9.0 s 的整轨道扫描），
形成周期性重扫描/放大请求成本。

## 2. 变更

- 构建失败（返回 None 或抛 `OSError/ValueError/TypeError`）后记录负缓存：
  key = `(genome_id, kind, seqid, manifest generation)`，TTL **60 s**，上限 32 条；
- TTL 内后续 `feature-types` 直接返回原有 `available:false + rebuild_required:true`，不再扫描；
- 重发布注释会改变 manifest generation → 新 key 立即重新尝试；成功构建不写负缓存；
- 只读存储不再被轮询反复触发 3.8–9 s 的全量扫描。

## 3. 测试

`test_feature_type_catalog_lazy.py` 的失败回退测试扩展为：构建抛 `OSError` 后连续调用两次，
断言 `available:false` 且构建函数只被调用 **1 次**。定向 `test_feature_type_catalog*.py` **11 passed**。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量） | **1922 passed / 1 skipped / 34 deselected / 1 warning，390.92 s**（首次跑出现 2 个 benchmark fixture error：`bowtie-build` 子进程失败，复跑通过；判定为宿主资源瞬态） | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 5. 回滚单元

- 代码：`genome_service.py` 的 `_TYPE_HISTOGRAM_RETRY_SECONDS`、`_type_histogram_failures*`、
  `_type_histogram_failure_key/_recently_failed/_remember_*` 与惰性分支中的判断，
  + `test_feature_type_catalog_lazy.py` 的扩展断言一起回滚；回滚后失败会每次重试扫描。
- 文档：本文件、类型目录证据补充、`plan.md` §56、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- 浏览器类型筛选交互复测再次尝试失败：宿主线程耗尽导致后端 `health:000`、Chromium
  `GLib-GIO task_pool` 断言崩溃；这是环境问题，不是产品回归（HTTP API 已在第 33 轮验证 200）。
- 整轨道首次构建 3.8–9 s 仍是一次性成本（成功后会写 complete 边车）；未做后台预构建。
- 外部手工修改分区不会使直方图边车失效（由写入器保证 gen）。
- 正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §56；类型目录证据 README 增加负缓存小节。
