# 2026-10-18 XLSX 导出性能优化（1000 对引物）

> 基线：`main` @ `0d7c117` + 既有未提交工作树。导出的列、值、转义语义与文件格式不变；不改科学判据。

## 问题（本会话性能画像实测）

1,000 对引物导出：CSV 49 ms、TSV 49 ms，而 **XLSX P50 2,664 ms / P95 2,724 ms**（`t7_export.json`）。
成本集中在 openpyxl 写出/样式路径：原实现为每个序列单元格新建 `Alignment`、为每条偶数行每个单元格新建
`PatternFill`（1,001 行 × 60 列 ≈ 6 万次样式对象构造），并用 `sheet[row_index]` 二次取行。

## 修复（`export_service.to_xlsx`）

- 表头样式、序列列对齐、隔行底色样式对象**各只创建一次并复用**。
- 一次 `sheet.iter_rows(min_row=2)` 遍历同时处理隔行底色与序列列对齐，避免 `iter_cols` + 按行二次索引。
- 列宽计算改用 `df.head(100)` 一次取样，取值语义与原实现一致。
- 保持：工作表名 `Primers`、表头文本/样式、冻结 `A2`、自动筛选范围、表头行高 30、列宽规则
  （序列列 34，其余 12–52）、隔行底色 `F0FDFA`、单字符 `+`/`-`/`@` 不转义、公式样式文本 `'` 前缀。

## 结果

`.tool-tmp/xlsx-perf/`（脚本与 before/after 原始结果已附本目录）：1,000 对合成数据（20 个公式样式名称），
n=9，warm page cache。

| 版本 | P50 | P95 | 文件字节 | 单元格逐值一致 |
|---|---:|---:|---:|---|
| 优化前 | 2,549.9 ms | 2,581.5 ms | 380,503 B | —（基准） |
| 优化后 | **978.3 ms** | **1,040.1 ms** | 380,500 B | **是**（1,001×60 全部一致） |

约 **2.6×**。文件字节仅差 3 B（样式 XML 共享后的自然差异），用 openpyxl 读回逐单元格比较 1001×60 值完全一致。

## 回归

- 原有 CSV/TSV/XLSX 转义与内容测试保持通过。
- 新增 `test_xlsx_structure_and_row_styling_survive_bulk_rows`：200 行数据下断言工作表名/冻结窗格/自动筛选/
  表头行高与填充色/隔行底色（偶行有、奇行无）/序列列 34 宽与自动换行/公式样式名称仍带 `'`/链列仍为原始 `+`。
- 定向批次 **223 passed**（导出 + 上传 + FASTA 区域/索引）；`ruff check primer3 tests` All checks passed。

## 复现

```bash
# 基准（脚本把 before.xlsx/结果写在自己的 .tool-tmp/xlsx-perf 目录；本次结果已随目录提供）
.venv/bin/python docs/optimization/evidence/2026-10-18-xlsx-export-perf/bench.py --mode before --trials 9
.venv/bin/python docs/optimization/evidence/2026-10-18-xlsx-export-perf/bench.py --mode after  --trials 9
.venv/bin/python -m pytest tests/test_export_formula_escaping.py tests/test_services.py -q -o addopts=''
```

## 未验证 / 边界

- 本机 warm page cache、CPU 绑定导出；未在 Excel/LibreOffice 中人工打开验证外观（openpyxl 读回覆盖结构与样式属性）。
- 剩余 ~1 s 主要是 openpyxl 写单元格与样式赋值本身；若要进一步提速需换引擎（如 xlsxwriter）或改用 Excel 表格条纹样式，
  会改变依赖/工作簿结构，本任务未做。
- 未测 >10,000 行导出（仅 200/1,000 行）。
