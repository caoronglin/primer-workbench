# 2026-10-18 旧注释存储的类型目录惰性重建（真实 B73）

> 状态：已实施并通过门禁；真实 `primer-data` B73 测量（生成了派生 `type_histogram` 边车）。
> 环境：AMD EPYC 7763 / Linux 7.0.0-38 / Python 3.14.8。

## 问题

B73 的注释分区写在「类型直方图」功能之前，`GET /feature-types` 一直返回
`available: false`、`rebuild_required: true`，前端类型筛选不可用。重发布注释文件才能得到目录，
但真实数据没有重发布。

## 变更

- 旧存储缺 `manifest.type_counts` 时，`get_feature_types` **惰性地**从分区生成类型直方图并写
  `type_histogram/` 边车（按 seqid 只扫描该分区；整轨道调用才生成 complete 边车）；
- 边车在注释写锁内原子发布；只读/失败时保持原有 `available:false + rebuild_required:true` 行为；
- 新注释发布仍走原有一次性直方图，不额外扫描。

## 真实结果（B73）

| 调用 | 首次 | 之后 | 结果 |
|---|---:|---:|---|
| `feature-types?seqid=chr1&track=reference` | **614.9 ms** | 0.5 ms | available，7 类，173,974 条 |
| `reference` 整轨道 | 3,827.5 ms | 缓存 | available，8 类，**1,143,803 条**（= manifest） |
| `feature-types?seqid=chr1&track=repeat` | **1,167.5 ms** | 0.8 ms | available，20 类，228,387 条 |
| `repeat` 整轨道 | 8,967.2 ms | 缓存 | available，20 类，**1,776,802 条**（= manifest） |

整轨道计数与 manifest 的 `feature_count` 完全一致；seqid 首次调用只扫描该分区（0.6–1.2 s），
后续 <1 ms。重启后端后的 HTTP 验证：`feature-types?seqid=chr1&track=reference` **200 / 49 ms / 485 B**（含边车加载），
`track=repeat` **200 / 4.9 ms / 1,170 B**，`types` 已填充。原始 JSON：[result.json](result.json)。

## 测试

`tests/test_feature_type_catalog_lazy.py` 4 项：seqid 级惰性构建只生成部分边车且不会被当作整轨道目录；
整轨道生成 complete 边车且计数正确；构建失败回归 `available:false + rebuild_required:true`；缺失 manifest 返回 None。

## 部分边车复用（第 35 轮）

整轨道构建会复用已访问 seqid 的 partial 边车，只扫描未访问分区：

| 场景 | 耗时 |
|---|---:|
| 逐条访问 B73 前 10 大染色体（生成 partial） | 3,265.8 ms（一次性） |
| 之后整轨道 reference 构建 | **55.6 ms**（对比无 partial 时 3,827.5 ms） |

测试 `test_whole_track_build_reuses_sequence_partial_sidecars` 断言两个 seqid 都有 partial 后，
整轨道构建**不再扫描任何分区**（`_count_partition_types` 0 次调用），计数仍正确。

## 失败负缓存（第 34 轮）

构建失败（只读/异常）后 60 s 内不会再尝试扫描：`_type_histogram_failures` 以
`(genome, kind, seqid, manifest generation)` 记忆失败；重发布改变 generation 后立即重试。
测试验证连续两次调用只触发 **1 次**构建尝试（`test_feature_type_catalog_lazy.py`）。

## 限制

- 整轨道首次构建仍需 3.8–9 s（只发生一次，之后走边车）；未做后台预构建。
- 边车保存在注释分区目录内，重发布注释（替换目录）时自动重新生成；外部手工修改分区文件不会自动失效
  （与窗口索引同一假设：偏移/直方图由本写入器生成）。
- 未做浏览器端 `feature-types` 筛选交互复测（B73 现在 available，但 UI 复测未做）。
