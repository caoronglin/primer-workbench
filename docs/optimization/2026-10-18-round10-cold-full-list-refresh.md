# 2026-10-18（第 10 轮）全量 eager 冷加载的刷新开销优化

> 日期：2026-10-18（第 10 轮，承接性能主线）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：列表字段、刷新语义（外部注释分区/特异性索引变更仍会被全量列表发现）不变；未改变任何设计参数

## 1. 问题与变更

全量 `GET /api/v1/genomes`（设计页选择器、兼容调用方使用）仍走逐行 eager 刷新；冷启动 10,000 行在健康机器上约 2 s，
本轮宿主负载下 fresh-process HTTP 约 4.1 s。cProfile 显示每行固定开销来自：

- `_refresh_annotation_feature_count` 对 gff/bed/repeat 各做一次 `manifest.json` 存在性检查（3 stat/行，无注释时纯浪费）；
- `get_genome_info` 冷行依次做 3 次嵌套 deepcopy（当前行副本、注释刷新、特异性刷新），最后又 deepcopy 发布。

变更：

1. **注释分区检查合并**：对每个 genome 目录做 1 次 `os.listdir`，按目录名判断哪些 `*_features_by_seqid` 存在，
   仅对存在的再读 manifest 计数；`has_*`/`features_count` 语义不变（manifest 缺失仍保留持久化计数）。
2. **减少嵌套 deepcopy**：`_refresh_annotation_feature_count` / `_refresh_specificity_indexes` / `_refresh_metadata_snapshot`
   增加内部 `detach` 参数（默认 `True` 保持原有 detached 契约）；`get_genome_info` 冷行以浅顶层副本调用（helper 只替换顶层键），
   发布时缓存直接持有本次调用私有快照，返回需要时再深拷贝一次。

## 2. 结果（10,000 行合成库）

| 指标（单次冷 `list_genomes` / fresh process） | 变更前 | 变更后 |
|---|---:|---:|
| 服务层（cProfile） | 3.786 s | **3.037 s（−20%）** |
| `posix.stat` 调用 | 100,002 | **70,002** |
| `deepcopy` 调用 | 820,000 | **410,000** |
| `os.listdir` 调用 | 0 | 10,000（每 genome 一次） |
| HTTP 全量 fresh process（同脚本） | 4,313 ms（第 9 轮） | **4,057 ms（−6%）** |
| 冷首页 `?limit=50` | ~620 ms | ~620 ms（不受影响） |
| TTL 过期后首页 | ~209–213 ms | ~218 ms（不受影响） |

HTTP 墙钟受本轮宿主负载波动影响（全量门禁 485 s），**不作为干净的墙钟加速结论**；可复现的确定收益是 cProfile 的服务层 −20%、
30,000 次文件系统调用与 410,000 次 deepcopy 调用的减少。证据：[列表证据](../optimization/evidence/2026-10-18-genome-list-fast/README.md)。

## 3. 测试

`tests/test_genome_list_pagination.py` 新增 2 项（共 **22 passed**）：

- 冷全量列表对每个 genome 目录只做 **1 次** `listdir`（旧路径每行 3 次 manifest 检查）；
- 元数据未持久化计数时，磁盘上的分区 manifest 仍能被发现并刷新 `has_gff`/`features_count`。

列表/删除并发/同名冲突/feature store 定向回归 **66 passed**；既有「外部注释分区变化被全量列表发现」「特异性索引状态刷新」
「同层不同名无共享嵌套污染」等测试继续通过。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1857 passed, 1 skipped, 34 deselected, 1 warning, 378.80 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用 84 files / 609 tests、lint/build/预算通过 | 0 |

## 5. 回滚单元

- 代码：`primer3/web/services/genome_service.py` 的 listdir 分区检查、`detach` 参数与发布路径，
  + `tests/test_genome_list_pagination.py` 新增 2 项一起回滚；回滚后恢复 3 次 manifest 检查与逐行 3 次 deepcopy。
- 文档：本文件、列表证据 README 第 10 轮小节、`plan.md` §32、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- HTTP 墙钟受宿主负载影响大（−6% 不具统计意义）；未做多轮 fresh-process 配对统计。
- 慢盘/冷盘（listdir/stat 更贵）、真实 10,000 行库、真实浏览器首屏 LCP 未测。
- 缓存现在直接持有本次刷新构建的快照：返回行与缓存共享嵌套值（与既有 `copy=False` 内部契约一致），
  公开 API 层会序列化成新对象；若未来有调用方原地修改 `list_genomes()` 返回的嵌套值，需要重新评估。
- 冷全量 2–4 s 仍主要受 70,000 次 stat 与 10,000 次元数据读取限制；进一步优化需要批量/并行 IO 或改变刷新语义（未做）。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §32；列表证据 README 增加第 10 轮小节。
