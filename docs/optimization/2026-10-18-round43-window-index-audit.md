# 2026-10-18（第 43 轮）窗口索引随机对拍审计 + 损坏/未知 seqid 边界测试

> 日期：2026-10-18（第 43 轮，验证/测试）
> 状态：**新增测试与验证证据，无产品行为变更**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线

## 1. 随机对拍（真实 B73 chr1）

107 个窗口（100 随机 + 7 边界，跨度 1 bp–100 kb）× reference/repeat，窗口索引路径 vs 强制全分区路径：

| 轨道 | 查询数 | 不一致 | 窗口索引 P50 | 全分区 P50 |
|---|---:|---:|---:|---:|
| reference | 107 | **0** | **12.77 ms** | 63.90 ms |
| repeat | 107 | **0** | **7.50 ms** | 50.31 ms |

比较 `total` 与首页 `feature_id` 顺序，`include_ancestors=true`；未发现不一致。
证据：[随机对拍](evidence/2026-10-18-window-index-random-audit/README.md)。

## 2. 新增边界测试（`tests/test_feature_window_index.py` 8 passed）

- **损坏索引回退**：把 `.idx` 写成非法 JSON 后新建 service，窗口查询仍返回与全分区一致的 3 条命中并重建索引；
- **未知 seqid**：`seqid=chrZ` 窗口查询返回 `total=0/items=[]`，不抛错。

## 3. 浏览器限制（如实记录）

本轮再次尝试浏览器类型筛选交互复测：Chrome 启动仍因宿主线程耗尽失败
（`GLib-GIO g_task_thread_pool_init assertion`）。尝试 `--single-process/--no-zygote` 等降线程参数
无法与 no-sandbox 共存；已恢复原浏览器包装脚本。UI 复测继续未完成，网络/API 已在第 33/41/42 轮验证。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量） | **1927 passed, 1 skipped, 34 deselected, 1 warning, 388.79 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 5. 回滚单元

- 测试：`tests/test_feature_window_index.py` 新增 2 项；回滚即删除。无产品代码变更。
- 文档：本文件、随机审计证据、`plan.md` §65、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- 浏览器类型筛选交互复测（环境阻塞）；真实鼠标悬停/INP。
- 仅 chr1、仅 total+首页 ID 对比；未覆盖全部染色体/全部字段；未做并发对拍。
- 峰值 RSS 硬预算、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §65；新证据目录 `2026-10-18-window-index-random-audit/`。
