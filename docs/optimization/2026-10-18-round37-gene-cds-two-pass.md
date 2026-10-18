# 2026-10-18（第 37 轮）gene CDS 提取合并扫描：12.4 s → 8.6 s

> 日期：2026-10-18（第 37 轮，性能）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：基因/转录本/CDS 选择规则与排序完全不变；真实数据逐基因对拍一致

## 1. 问题

第 36 轮把 gene CDS 提取从 148.9 s 降到 12.4 s（分区流式），但代码仍**三次完整扫描**注释：
第一次找基因、第二次找转录本、第三次收 CDS。前两次都只为收集少量候选行，却各解析一遍全量注释（B73 3.8 s/遍）。

## 2. 变更

`extract_gene_cds` 第一次与第二次扫描合并：同一遍同时收集目标基因记录和所有转录本记录
（B73 约 7.2 万行，受 `MAX_TRANSCRIPTS` 上限保护），之后用与原来完全相同的规则离线计算
`gene_loci/gene_keys/transcripts/transcript_loci`；第三次 CDS 扫描与后续拼装逻辑不变。

## 3. 真实 B73 结果（5 个基因，含 2 个无 CDS 错误路径）

| 基因 | 结果一致 | 旧 | 新 | 提速 |
|---|---:|---:|---:|---:|
| Zm00001eb000010 | 是 | 12,491.1 ms | 8,695.0 ms | 1.44× |
| Zm00001eb100000 | 是 | 12,432.5 ms | 8,653.5 ms | 1.44× |
| Zm00001eb300000 | 是 | 12,460.8 ms | 8,697.3 ms | 1.43× |
| Zm00001eb500000（无 CDS） | 是 | 12,311.7 ms | 8,601.8 ms | 1.43× |
| Zm00001eb700000（无 CDS） | 是 | 12,332.5 ms | 8,544.7 ms | 1.44× |

新旧 FASTA SHA-256 全部一致，错误路径错误信息一致；提取进程 RSS ~122.7 MB。
证据：[两次扫描](evidence/2026-10-18-gene-cds-two-pass/README.md)。

## 4. 测试

`tests/test_gene_cds.py` **20 passed**（既有正/负链、最长 CDS、指定转录本、歧义/边界用例）。
真实数据 5 基因对拍覆盖有效与“未找到 CDS”两类结果。

## 5. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量） | **1925 passed, 1 skipped, 34 deselected, 1 warning, 478.20 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 6. 回滚单元

- 代码：`gene_cds.py` 合并扫描 + 证据文件一起回滚；回滚后恢复三次扫描（12.4 s）。
- 文档：本文件、两次扫描证据、`plan.md` §59、`docs/README.md` 可独立回滚。

## 7. 未验证 / 仍开放

- 第三次 CDS 扫描未合并（需暂存数十万 CDS 行，内存/正确性风险更大，留作后续单独设计）。
- 未做并发提取压测、真实 HTTP/任务面板端到端复测。
- 浏览器类型筛选交互复测仍受宿主线程耗尽阻塞（非产品回归）。
- 正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 8. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §59；新证据目录 `2026-10-18-gene-cds-two-pass/`。
