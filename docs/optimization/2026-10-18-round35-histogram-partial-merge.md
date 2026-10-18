# 2026-10-18（第 35 轮）整轨道类型目录复用 seqid 部分边车：3,827.5 ms → 55.6 ms

> 日期：2026-10-18（第 35 轮，性能）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：只改变惰性直方图的构建来源，不改变计数口径/筛选规则

## 1. 问题

第 33/34 轮的惰性类型目录：`seqid` 级调用会写 partial 边车，但整轨道调用仍忽略它们，
重新扫描**所有**分区（B73 reference 3,827.5 ms、repeat 8,967.2 ms），即使大部分序列已被访问过。

## 2. 变更

`build_type_histogram(..., seqid=None)`（整轨道）现在逐 seqid 先加载 partial 边车；
只有没有 partial 的分区才 `_count_partition_types` 扫描。合并结果仍写 complete 边车，
partial 计数不会被冒充为整轨道目录（`complete` 标记保持）。

## 3. 真实 B73 结果

| 场景 | 耗时 |
|---|---:|
| 逐条访问前 10 大染色体（生成 partial，一次性） | 3,265.8 ms |
| 之后整轨道 reference 构建 | **55.6 ms** |
| 无 partial 时整轨道 reference 构建（第 33 轮） | 3,827.5 ms |

前 10 大染色体覆盖大部分特征，剩余 181 个小分区扫描仅 ~56 ms。证据：
[类型目录证据](evidence/2026-10-18-feature-type-catalog-lazy/README.md)。

## 4. 测试

新增 `test_whole_track_build_reuses_sequence_partial_sidecars`：两个 seqid 都已有 partial 后，
整轨道构建不再调用 `_count_partition_types`（0 次），计数仍为 4、complete 边车写出。
`tests/test_feature_type_catalog_lazy.py` **5 passed**；定向 `test_feature_type_catalog*.py` 全部通过。

## 5. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量） | **1923 passed, 1 skipped, 34 deselected, 1 warning, 431.32 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 6. 回滚单元

- 代码：`feature_store.py` `build_type_histogram` 中的 partial 复用分支 + 新增测试一起回滚；
  回滚后整轨道构建恢复全量扫描。派生 `type_histogram/` 边车可安全删除。
- 文档：本文件、类型目录证据补充、`plan.md` §57、`docs/README.md` 可独立回滚。

## 7. 未验证 / 仍开放

- 浏览器环境本轮仍不可用（后端 `health:000`、Chromium GLib `task_pool` 断言，宿主线程耗尽），
  浏览器类型筛选交互复测继续未完成；HTTP API 已在第 33 轮验证。
- 整轨道首次构建（无任何 partial）仍为 3.8–9 s；未做后台预构建。
- 外部手改分区使直方图边车失效的假设不变；正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 8. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §57；类型目录证据 README 增加部分边车复用小节。
