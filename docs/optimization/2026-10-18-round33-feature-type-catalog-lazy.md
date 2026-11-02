# 2026-10-18（第 33 轮）旧注释存储类型目录惰性重建：B73 类型筛选从不可用变为可用

> 日期：2026-10-18（第 33 轮，功能/数据兼容）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：只从既有分区统计类型计数，不改注释解析/坐标语义/筛选规则

## 1. 问题

B73 的注释分区写在「类型直方图」功能之前，`GET /feature-types` 一直返回
`available: false` / `rebuild_required: true`，前端类型筛选不可用；真实数据没有重发布注释。

## 2. 变更

- 旧存储缺 `manifest.type_counts` 时，`get_feature_types` **惰性**从分区生成类型直方图并写
  `type_histogram/` 边车：按 seqid 调用只扫描该分区（partial 边车），整轨道调用才生成 complete 边车；
- 边车在注释写锁内原子发布；只读/构建失败时保持原有 `available:false + rebuild_required:true`；
- 构建失败异常被捕获（不会 500）；新注释发布仍走原有一次性直方图，不额外扫描。

## 3. 真实结果（B73）

| 调用 | 首次 | 之后 | 结果 |
|---|---:|---:|---|
| `feature-types?seqid=chr1&track=reference` | **614.9 ms** | 0.5 ms | available，7 类，173,974 条 |
| `reference` 整轨道 | 3,827.5 ms | 缓存 | available，8 类，**1,143,803 条**（= manifest） |
| `feature-types?seqid=chr1&track=repeat` | **1,167.5 ms** | 0.8 ms | available，20 类，228,387 条 |
| `repeat` 整轨道 | 8,967.2 ms | 缓存 | available，20 类，**1,776,802 条**（= manifest） |

重启后端后的 HTTP 验证：`feature-types?seqid=chr1&track=reference` **200 / 49 ms / 485 B**（含边车加载），
`track=repeat` **200 / 4.9 ms / 1,170 B**，响应 `types` 已填充。

证据：[惰性类型目录](evidence/2026-10-18-feature-type-catalog-lazy/README.md)。

## 4. 测试

新增 `tests/test_feature_type_catalog_lazy.py` 4 项；既有 `test_legacy_store_without_a_histogram_says_so_instead_of_scanning` 按新契约改为 `..._builds_one_lazily`（断言 available/计数与边车）。测试：seqid 级只生成部分边车且不会被当作整轨道目录；
整轨道生成 complete 且计数正确；构建失败回归 `available:false + rebuild_required:true`；缺失 manifest 返回 None。

## 5. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量） | **1922 passed, 1 skipped, 34 deselected, 1 warning, 491.80 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 6. 回滚单元

- 代码：`feature_store.py` 的 `type_histogram_*` 函数、`genome_service.py` 的惰性分支与异常捕获、
  `tests/test_feature_type_catalog_lazy.py` 一起回滚；回滚后旧存储恢复 `available:false`。
  派生 `type_histogram/` 边车可安全删除，不影响注释分区。
- 文档：本文件、惰性类型目录证据、`plan.md` §55、`docs/README.md` 可独立回滚。

## 7. 未验证 / 仍开放

- 整轨道首次构建 3.8–9 s（一次性）；未做后台预构建/进度提示。
- 未做浏览器端类型筛选交互复测（B73 现已 available）；外部手工修改分区不会使直方图边车失效（由写入器保证）。
- 本轮另尝试用 CDP 可信输入测正式 INP，因宿主线程耗尽与 agent-browser 会话退化未取得（第 32 轮已记录同类限制）。
- 正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 8. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §55；新证据目录 `2026-10-18-feature-type-catalog-lazy/`。
