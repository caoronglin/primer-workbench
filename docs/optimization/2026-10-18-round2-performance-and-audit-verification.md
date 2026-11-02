# 2026-10-18（第 2 轮）性能优化与审计缺陷收口

> 日期：2026-10-18（第 2 轮工作在 00:00—01:30 前后完成，承接同日第 1 轮）
> 状态：**已实施并通过本地门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 科学边界：未修改 Tm 模型、3′ 规则、评分常数、坐标语义或默认设计参数
> 用户指示（2026-10-18）：**Docker/容器与跨平台环境项不做**；subagent 使用 mm 提供商模型；本轮以性能优化为主线

## 1. 性能优化（已量化验证）

| 优化 | 变更 | 结果 | 证据 |
|---|---|---|---|
| 上传扩展载荷 SHA-256 融合 | 解压写盘时同步计算摘要，删除 `_sha256_file` 的第二次整读 | 扩展载荷读取 **2.000 → 1.000 遍**；129 MiB gzip 上传墙钟中位收益约 12–14 ms（暖缓存） | [upload-io](../optimization/evidence/2026-10-18-upload-io/README.md) |
| 上传格式校验融合 | forward-only `_ExpandedPayloadStream`：校验器直接消费解压中的同一字节流；错误优先级与预算检查点保持 | 扩展载荷读取 **1.000 → 0.000 遍**；P50 944.9→911.6 ms、P95 1412.5→1059.5 ms（n=40 配对，暖缓存） | [upload-validate-fusion](../optimization/evidence/2026-10-18-upload-validate-fusion/README.md) |
| 未换行记录随机读取 | 几何可证明无空白时直接定位读取；含空白/读不满则回退扫描 | 256 MiB 单行 19 bp 读取 **P50 25.3 ms → 51 µs**、P95 45.7 ms → 61.5 µs（≈500×） | [read-fastpath](../optimization/evidence/2026-10-18-read-fastpath/README.md) |
| XLSX 导出 | 样式对象复用 + 单次行遍历（表头/对齐/隔行底色） | 1,000 对导出 **P50 2,549.9 → 978.3 ms**、P95 2,581.5 → 1,040.1 ms（2.6×）；1,001×60 单元格逐值一致 | [xlsx-export-perf](../optimization/evidence/2026-10-18-xlsx-export-perf/README.md) |

性能画像（供下一轮排序）：[2026-10-18 性能画像](../optimization/evidence/2026-10-18-perf-profile/README.md)。
剩余最大热点为 **基因组库列表 10,000 行（HTTP P50 2.0 s）**、**wrapped FASTA 索引构建（128 MiB 1.35 s）**、
引物设计服务（388 ms，其中引擎 225 ms）；已给出分页、块级索引扫描等下一步建议。该画像由 mm 提供商 subagent 采集原始数据，
其在写报告前失败退出，报告由 Lead 按原始 JSON 汇总，未复跑全部目标。

## 2. 独立审计缺陷修复（5 项 + 1 项文档契约）

详见[审计修复证据](../optimization/evidence/2026-10-18-audit-fixes-round2/README.md)：

1. 给不存在的 genome 上传注释返回 200 并"制造"假 genome → `add_annotation_stream` 先解析存在性（404、零写入）；
   `get_path` 不再把 `.gff/.gff3.gz/.gtf/.bed/.json/.fai` 等 sidecar 当载荷。
2. `fasta_index.json` 原地截断写入 → 同目录临时文件 + fsync + `os.replace`；失败保留旧索引、无临时残留。
3. CSV/TSV/XLSX 链列 `+`/`-` 被加 `'` 前缀 → 单字符 `+`/`-`/`@` 不转义；公式样式文本仍转义。
4. 基因组索引任务（`file_hash` 元数据）不在删除排除注册表 → 注册表识别 `file_hash`（与内容寻址 `genome_id` 等价，显式 `genome_id` 优先）。
5. 同内容重复发布先 `unlink()` 再 move → `_replace_file_atomically`（同设备 `os.replace`，跨设备目标目录暂存 + 替换）。
6. SSE 终帧文档示例含 `result` 而实现/回归测试明确不含 → 修正 `docs/api/openapi.md`（代码与测试不动）。
7. （加固）`get_genome_info` 删除窗口内以 `None == None` 永久缓存陈旧元数据 → 仅在 `disk_version is not None` 时写缓存。

## 3. 浏览器复核

**F3 任务轮询失败恢复**：真实 Chromium + 真实后端，用页面内 fetch 拦截精确制造 `GET /api/v1/jobs/*` 404：
页面显示「无法获取任务状态，任务可能仍在运行。请重试获取状态。」+ 重试按钮，`fieldset` 不锁死，不伪造完成/失败；
恢复真实 fetch 后点重试，错误消失并显示真实任务结果。
证据：[F3 轮询恢复复核](../optimization/evidence/2026-10-18-f3-poll-recovery/README.md)。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1776 passed, 1 skipped, 34 deselected, 1 warning, 585.91 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets`（前端源码本轮未变） | 无差异 | 0 |
| 前端全量（Node 24.12.0，`npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true`） | 82 files / 599 tests passed | 0 |
| `npm run lint` / `npm run build` | 通过 | 0 |

定向证据：上传/基因组/导出/FASTA 目标批次 223 passed；上传专项 156 passed；审计修复专项（见上）分别 110/41/72/20 passed。

## 5. 回滚单元

- 上传 IO 两阶段：`primer3/web/storage/uploads.py` + `tests/test_upload_io_passes.py`（哈希融合、校验融合可分两次回滚）。
- 未换行读取快路径：`primer3/web/genome/fasta_stream.py` 的 `_read_sequence_direct`/`read_sequence` + `tests/test_fasta_indexer.py` 新测试。
- XLSX：`primer3/web/services/export_service.py::to_xlsx` + `tests/test_export_formula_escaping.py` 新结构测试。
- 审计缺陷：按[证据文档](../optimization/evidence/2026-10-18-audit-fixes-round2/README.md)的分组回滚。
- 文档：本文件与各证据 README、`plan.md` §24、`docs/README.md`、`docs/api/openapi.md` 可独立回滚。

## 6. 未验证 / 开放项

- **按用户 2026-10-18 指示，Docker/容器、Windows/macOS 完整便携包、跨平台运行不做**，不再作为待办推进；也不得写成已验证。
- 性能剩余项（下一轮候选）：基因组库 10k 行服务端分页（HTTP P50 2.0 s → 目标 <100 ms）；wrapped FASTA 索引块级扫描
  （128 MiB 1.35 s，目标 ≥3×）；上传分块拼接与压缩暂存再省一次压缩字节写+读；引物设计 Python 包装侧约 160 ms 需谨慎评估。
- 上传校验融合仍有边界：普通/BGZF 载荷仍各读一遍；`zlib.error` 中段损坏未包装（与变更前一致）；未做冷缓存收益声明。
- 未换行快路径仅覆盖可证明无空白的记录；含空格/tab 的单行记录仍 O(position)。
- XLSX 未在真实 Excel/LibreOffice 打开验证（openpyxl 回读覆盖结构与值）；>10,000 行未测。
- 性能画像缺浏览器侧 LCP/INP、真实冷缓存、B73/烟草真实数据对照（测量 subagent 失败前未完成）。
- 前端本轮无源码变更，沿用同日第 1 轮的浏览器验收与门禁结果（`2026-10-17-browser/`、`2026-10-17-frontend-fixes/`）。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §24。
- 证据目录：`2026-10-18-upload-io/`、`2026-10-18-upload-validate-fusion/`、`2026-10-18-read-fastpath/`、
  `2026-10-18-xlsx-export-perf/`、`2026-10-18-perf-profile/`、`2026-10-18-audit-fixes-round2/`、`2026-10-18-f3-poll-recovery/`。
