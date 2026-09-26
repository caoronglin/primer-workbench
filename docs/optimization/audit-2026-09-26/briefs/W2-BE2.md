# Brief W2-BE2 — 后端 P2/P3 缺陷修复

## Context
Repo `/mnt/data02/T25ronglin/code/primer`. Read `AGENTS.md`。不得改科学判据（Tm/3′/打分常量/默认值）。
依据：`docs/optimization/audit-2026-09-26/reports/A1-backend.md`（每条含位置/证据/建议）。

## 目标（逐条修复 + 回归测试）
修复以下 A1 发现，**只修根因**，每项加回归测试：

1. [P2] 单引物模式仅最后一个候选算分 — `primer3/web/services/design_service.py:1264`
   （`_primer_results_to_pairs` 的 `pair_count==0` 分支，`_apply_pair_score` 在 `for` 循环外 → 其余候选缺 `mismatch_*`/`quality_score`。移入循环体。）
   回归：构造单引物任务（left/right/probe），断言每个候选都带 `quality_score`（不得回落 0）。
2. [P3] `_rank_pairs` 把 `pair_penalty=0` 当 `inf` — `design_service.py:786`
   （`pair.get("pair_penalty", inf) or inf` → 显式判 None。`0.0` 必须保留。）
   回归：`0.0` 排在其后于 `0.05`。
3. [P3] 全基因组左右引物截断标志共用一个布尔 — `primer3/web/services/specificity_service.py:444/454/465/543-544`
   （拆成 `left_scan_may_be_truncated`/`right_scan_may_be_truncated`，分别写入/读取。不得改变「截断≠通过」契约。）
   回归：一侧截断不污染另一侧标志。
4. [P2] 批量设计无单序列长度上限 — `primer3/web/services/batch_service.py:144` + 入口 `api/v1/batch.py`
   （在读取 raw_seq 后加 `enforce_text_length(raw_seq, "sequence")`，对齐单设计 1M 上限；参考现有 `/quality/analyze` 用法。）
   回归：超长序列被拒并返回 ValidationError。
5. [P3] `JobService.event_stream` 死代码 + `asyncio.get_event_loop()` 已弃用 — `primer3/web/services/job_service.py:57-147`
   （确认无调用方后删除 `event_stream` 及仅其使用的私有 helper；若保守则改为 `get_running_loop`。先 `grep` 复核。）
   回归：至少保证 `job_service` 导入与现有 jobs 测试通过。

## 允许修改的文件
- `primer3/web/services/design_service.py`
- `primer3/web/services/specificity_service.py`
- `primer3/web/services/batch_service.py`
- `primer3/web/services/job_service.py`
- `primer3/web/api/v1/batch.py`（仅 #4 需要的 import/调用）
- 新增/扩展测试文件（放 `tests/`，命名 `test_w2_*.py` 以避免与他人冲突）

> 注意：`design_service.py` 只归你改。若测试需要，新建 `tests/test_w2_backend_fixes.py`（避免改他人测试文件）。

## 验证
- 定向：`PRIMER_DATA_DIR=$(mktemp -d) OPENBLAS_NUM_THREADS=1 .venv/bin/python -m pytest tests/test_w2_backend_fixes.py -q`
- 回归：`... -m pytest tests/test_design_thermo.py tests/test_specificity_biology.py tests/test_batch_service.py -q`（文件按 ls tests 实际选择）
- lint：`.venv/bin/python -m ruff check primer3 tests` → 必须 exit 0。

## 交付物
- 代码 + 测试；报告 `docs/optimization/audit-2026-09-26/reports/W2-BE2.md`（中文）：每条 修复前失败证据 / 修复 / 修复后通过 / 测试路径。
- 未修的项必须写「已知限制/未验证」。

## stdout（≤10 行）
各项修复状态 + 测试/ruff 结果 + 未完成项。
