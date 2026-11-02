# 2026-10-18（第 36 轮）分区流式读取替代单体 JSON：gene CDS 提取 148.9 s → 12.4 s

> 日期：2026-10-18（第 36 轮，性能）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：只改变读取来源/解析路径，不改 GFF 解析、坐标语义与 CDS 选择逻辑（新旧结果已对拍一致）

## 1. 问题

`gff_features.json` / `repeat_features.json` 是单行 363 MB / 716 MB JSON；旧 `iter_feature_json`
字符缓冲扫描（每条约切片大缓冲）实测 reference **50.2 s**、repeat **54.3 s**。
依赖它的整基因组流式路径（gene CDS 三次扫描、repeat 全基因组分页）非常慢：
真实 B73 gene CDS 提取实测 **148,938.5 ms**。

## 2. 变更

- `feature_store.iter_feature_store(partition_dir, source_path)`：有分区 manifest 时按 seqid 顺序流式读取分区；
  无分区时回退单体 JSON（迁移/异常场景）；分区逐行格式由 `iter_feature_json` 新的逐行快速路径解析，
  任意格式自动回退旧扫描器。
- `GenomeService.extract_gene_cds` 与 repeat 全基因组分页改用 `iter_feature_store`。

## 3. 结果（真实 B73）

| 操作 | 旧 | 新 | 提升 |
|---|---:|---:|---:|
| reference 特征流式读取（1,143,803 条） | 50.2 s | **3.79 s** | ~13× |
| repeat 特征流式读取（1,776,802 条） | 54.3 s | **7.22 s** | ~7.5× |
| gene CDS 提取（`Zm00001eb000010`，3 次扫描） | **148,938.5 ms** | **12,411.9 ms** | **12.0×** |
| 新旧提取结果 | — | FASTA 序列完全一致（仅 header annotation_revision 不同） | — |

证据：[分区流式读取](evidence/2026-10-18-feature-json-partition-stream/README.md)。

## 4. 测试

`tests/test_feature_store_stream.py` 2 项：分区流式读取全部记录、分区缺失回退单体 JSON；
repeat 全基因组分页在单体文件被禁用时仍从分区读取全部记录。完整提取一致性由真实数据对拍（见上）。

## 5. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs`（清代理变量） | **1925 passed, 1 skipped, 34 deselected, 1 warning, 496.62 s** | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 23 轮 87 files / 625 tests | 0 |

## 6. 回滚单元

- 代码：`feature_store.py` 的 `iter_feature_store`/逐行快速路径、`genome_service.py` 两处调用替换、
  `tests/test_feature_store_stream.py` 一起回滚；回滚后回到单体 JSON 扫描（慢但兼容）。
- 文档：本文件、分区流式证据、`plan.md` §58、`docs/README.md` 可独立回滚。

## 7. 未验证 / 仍开放

- gene CDS 仍为 3 次扫描（科学逻辑要求），未合并单遍；未做真实浏览器/任务面板端到端复测。
- repeat 全基因组分页的其他调用方未逐一压测；并发提取未压测。
- 浏览器类型筛选交互复测仍受宿主线程耗尽阻塞（health:000 / Chromium GLib 断言，非产品回归）。
- 正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 8. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §58；新证据目录 `2026-10-18-feature-json-partition-stream/`。
