# 2026-10-18（第 31 轮）窗口索引后的浏览器复测 + 边界测试

> 日期：2026-10-18（第 31 轮，验证/测试）
> 状态：**无产品行为变更（浏览器证据与测试）**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线

## 1. 窗口索引后的真实浏览器复测（同一路径对比第 29 轮）

真实 `primer-data` B73 + 隔离后端 + Chromium，B73 → chr1:100000 → 提取区域 → 等待注释特性 → 点击详情：

| 指标 | 第 29 轮（索引前） | 第 31 轮（索引后） |
|---|---:|---:|
| 提取完成 | 707 ms | **202 ms** |
| 注释特性出现等待 | 3,154 ms | **100 ms** |
| 特性元素 | 5 | **6** |
| `features?type=cds` | 3,927 ms | **217 ms** |
| `features?...track=reference&include_ancestors=true` | （未单独记录） | **347 ms** |
| `features?...track=repeat` | 3,831 ms | **241 ms** |
| 10 kb 上下文 `region` | 19 ms | 22 ms |
| 500 bp 提取 `region` | 691 ms | 120 ms |
| 点击详情对话框 | 可用 | **可用**（TE 详情、坐标/链/属性） |

截图：[design-real-b73-feature-interaction-after-index.png](evidence/2026-10-18-browser-10k-library/design-real-b73-feature-interaction-after-index.png)。
结论：窗口索引把浏览器注释特性等待从 **3.15 s 降到 100 ms**，首次 API 从 3.8–3.9 s 降到 0.22–0.35 s；
后续同窗口请求按第 30 轮 service/HTTP 数据为 ~6–14 ms。第 29 轮的 repeat 预算调优在窗口路径下已不需要。

## 2. 新增边界测试（`tests/test_feature_window_index.py` 6 passed）

- **索引构建失败回退**：把 `build_window_index_from_partition` 替换为抛 `OSError`（模拟只读目录），
  窗口查询仍返回与全分区路径一致的结果（3 条命中）；
- **超大跨窗口特征**：`chr1:1–3,000,000` 的 chromosome 记录在窗口 100–200、2.9–2.95M、2.999–3.1M 中均可见
  （索引按 start/end 区间过滤，不依赖特征起点所在的单个窗口）。

## 3. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量） | **1918 passed, 1 skipped, 34 deselected, 1 warning, 517.93 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮未改前端） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 4. 回滚单元

- 本轮无产品行为变更；回滚 = 删除本文件与浏览器复测截图、删除新增 2 项测试、还原文档。

## 5. 未验证 / 仍开放

- 未做正式 INP 指标（仅端到端等待/API 资源耗时）；未测慢盘/冷 page cache 下首次索引加载。
- legacy 分区首次建索引仍需扫描（第 30 轮 1.3–1.9 s/大分区）；并发压测、超大单特征极端窗口未测。
- 正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §53；窗口索引证据 README 增加浏览器复测小节。
