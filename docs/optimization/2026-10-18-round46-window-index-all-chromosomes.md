# 2026-10-18（第 46 轮）窗口索引全染色体随机对拍审计（subagent 执行）

> 日期：2026-10-18（第 46 轮，验证；subagent 执行、Lead 复核归档）
> 状态：**验证完成，无产品代码变更**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示：配额恢复后继续 dispatch subagent 推进；Docker/跨平台项不做
> 科学边界：只读审计，不改产品代码/坐标语义

## 1. 任务与分工

Lead 派 2 个 subagent（mm provider / MiniMax-M3.1-Flash-Preview）：
1. **全染色体窗口索引对拍审计**（本轮完成，产出 `audit.py` + `result.json`，Lead 复核归档）；
2. **浏览器注释类型筛选/INP 复测**（独立进行，见后续轮次记录）。

## 2. 审计结果（真实 B73 v5）

| 轨道 | 测试序列 | 查询数 | 不一致 | 跳过 | 错误 | 窗口 P50 | 全分区 P50 | 耗时 | 峰值 RSS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| reference | 190 | 4,370 | **0** | 0 | 0 | 1.90 ms | 1.34 ms | 46.6 s | 363.4 MB |
| repeat | 685 | 15,755 | **0** | 0 | 0 | 1.06 ms | 0.60 ms | 101.9 s | 604.3 MB |
| **合计** | **875** | **20,125** | **0** | **0** | **0** | — | — | — | 604.3 MB |

- 比较 `total` 与首页 `feature_id` 顺序（`page=1,page_size=50,include_ancestors=true`），20,125 次全部一致；
- **路径区分自检**：窗口臂由 `read_window_features` 真实服务（reference=gff、repeat=repeat，0 回退），
  全分区臂 0 次触碰窗口索引；
- 大分区收益：chr1 reference 窗口 **15.2 vs 66.47 ms**、repeat **11.22 vs 55.6 ms**；
  小分区上全分区路径更快（P50 合并值不能解读为「窗口索引处处更快」）；
- 只读保护：真实 `primer-data/uploads` 未写入，审计用工作区符号链接 overlay（仅 `window_index/` 为真实目录）。

证据：[全染色体对拍](evidence/2026-10-18-window-index-all-chromosomes/README.md)（含 `result.json`、`audit.py`）。

## 3. 门禁

本轮无产品/测试代码变更；门禁沿用第 45 轮结果：
- 前端 **627 tests / 87 files**、lint/build/资源同步/预算通过（第 45 轮）；
- 后端沿用第 44 轮 **1927 passed / 1 skipped / 34 deselected, exit 0**；
- 文档链接/Ruff/版本同步在归档时复核。

## 4. 回滚单元

- 无代码变更；回滚 = 删除本文件与全染色体对拍证据、清理 `primer-data-audit-overlay/`。

## 5. 未验证 / 仍开放

- 审计为顺序单进程；未做并发对拍；Lead 未逐条重跑 20,125 次查询（复核 summary/tracks/path_distinctness）。
- 小分区 P50 显示全分区更快：是否按 seqid 大小选择路径是后续可考虑的性能策略，本轮未改代码。
- 浏览器类型筛选/INP 仍由另一个 subagent 进行，结果见后续记录。
- gene CDS 峰值 RSS 硬预算、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §68；新证据目录 `2026-10-18-window-index-all-chromosomes/`。
