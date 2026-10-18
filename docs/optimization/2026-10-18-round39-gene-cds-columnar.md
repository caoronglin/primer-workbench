# 2026-10-18（第 39 轮）gene CDS 列式存储：5.8 s → 5.0 s，峰值 RSS 441.7→318.2 MB

> 日期：2026-10-18（第 39 轮，性能/内存）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：选择规则/排序/错误条件不变；真实数据输出逐字节一致

## 1. 背景

第 38 轮单次扫描把 gene CDS 提取降到 5.7 s，但为每行 CDS 保存 tuple+frozenset 使峰值 RSS 达 441.7 MB。

## 2. 变更

列式保存 CDS 字段（`seqid/start/end/strand/phase/parent_text/gene_id/transcript_id` 数组），
`seqid`/`strand`/`gene_id`/`transcript_id` 字符串 intern；分组只存命中行索引，拼装时才构造
5 字段 `_CdsRecord`；父关系按需 split，不再为每行建 frozenset。

## 3. 真实 B73 结果（5 基因，含 2 个无 CDS 错误路径）

| 基因 | 结果一致 | 第 38 轮 | 本轮 | 提速 |
|---|---:|---:|---:|---:|
| Zm00001eb000010 | 是 | 5,877.3 ms | **5,011.3 ms** | 1.17× |
| Zm00001eb100000 | 是 | 5,718.9 | **4,968.1** | 1.15× |
| Zm00001eb300000 | 是 | 5,810.4 | **4,995.6** | 1.16× |
| Zm00001eb500000（无 CDS） | 是 | 5,661.9 | **4,831.3** | 1.17× |
| Zm00001eb700000（无 CDS） | 是 | 5,582.3 | **4,897.1** | 1.14× |

峰值 RSS **441.7 → 318.2 MB（−28%）**；相对第 36 轮优化前单体 JSON 路径（148.9 s）累计约 **30×**。
证据：[列式存储](evidence/2026-10-18-gene-cds-columnar/README.md)。

## 4. 测试

`tests/test_gene_cds.py` **20 passed**；真实数据 5 基因对拍（含无 CDS 错误路径）。

## 5. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量） | **1925 passed, 1 skipped, 34 deselected, 1 warning, 350.84 s**（首跑 1 个 name-conflict 测试顺序性失败，单跑与复跑通过，判定瞬态） | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 6. 回滚单元

- 代码：`gene_cds.py` 列式存储/分组索引/拼装适配 + 证据一起回滚；回滚后恢复第 38 轮 tuple 存储（5.8 s、441.7 MB）。
- 文档：本文件、列式存储证据、`plan.md` §61、`docs/README.md` 可独立回滚。

## 7. 未验证 / 仍开放

- 峰值 RSS 仍随 CDS 行数增长（非硬 RSS 界）；未做并发提取压测。
- 真实 HTTP/任务面板端到端、浏览器类型筛选交互复测（环境阻塞）未做。
- 正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 8. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §61；新证据目录 `2026-10-18-gene-cds-columnar/`。
