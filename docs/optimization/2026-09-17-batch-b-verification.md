# 第二轮 Batch B：输入与导出边界验证记录

> 日期：2026-09-17
> 状态：已实施；后端与前端自动化门禁通过，真实浏览器下载/打开未验证
> 基线提交：`e5e0123` + Batch A 未提交改动；本次修改尚未提交
> 对应问题：plan.md P2-1（413 的 CORS）、P2-2（导出公式注入）、P2-3（dict 体端点无上限）

## 1. 修改内容

| 文件 | 变更 |
|---|---|
| `primer3/web/app.py` | `register_middleware()` 先注册，CORS 后注册，使 CORS 成为最外层中间件；legacy `/api/analyze`、`/api/thermo`、`/api/sequence/{reverse-complement,extract,filter}` 增加长度校验 |
| `primer3/web/services/export_service.py` | 新增 `_escape_spreadsheet_formula` / `_escape_spreadsheet_frame`；`to_csv`、`to_tsv`、`to_xlsx` 对公式前缀文本加 `'`；Boulder-IO 与 JSON 不变 |
| `primer3/web/schemas/common.py` | 新增共享上限 `MAX_REQUEST_SEQUENCE_LENGTH = 1_000_000` |
| `primer3/web/schemas/design.py` | `MAX_DESIGN_SEQUENCE_LENGTH` 改为共享常量的别名（数值不变） |
| `primer3/web/schemas/thermo.py` | `ThermoRequest` / `PairThermoRequest` 序列字段新增 `max_length` |
| `primer3/web/input_limits.py`（新增） | `enforce_text_length()`：非字符串不改语义，超限抛 422 校验错误 |
| `primer3/web/api/v1/sequence.py` | 四个序列端点统一走 `_required_sequence()`，先限长再进服务层 |
| `primer3/web/api/v1/primer3.py` | `clean_arg_sequence` 增加长度校验 |
| `primer3/web/api/v1/batch.py` | `/quality/analyze` 两条引物序列限长 |
| `tests/test_request_bounds.py`（新增） | 27 项：413 的 CORS、CORS 不反射未授权 Origin、预检、公式转义（CSV/TSV/XLSX）、数值与非公式文本不变、空表仍可导出、Boulder 不转义、各端点超限拒绝/限内通过/非字符串兼容、thermo schema 上限 |

语义边界（刻意保留）：

- `/sequence/filter`、`/sequence/analyze` 继续接受非 DNA 字符：它们的用途就是预览会被剔除/上报的字符；本轮只限长度，不做碱基集硬校验。
- `/api/v1/design`、甲基化、特异性等已有 pydantic 上限的端点未改动。
- 上传路径仍由 `PRIMER_MAX_PARSE_SIZE` 约束，不使用本轮 JSON 文本上限。

## 2. 验证命令与退出码

工作目录为仓库根目录；Python 3.14.6 / Node v26.8.1，未升级依赖。

| 命令 | exit | 结果 |
|---|---:|---|
| `.venv/bin/python -m pytest tests/test_request_bounds.py -q` | 0 | 27 passed |
| `.venv/bin/python -m pytest tests/ -q` | 0 | 554 passed，3 skipped，1 warning，46.50s |
| `.venv/bin/python -m ruff check primer3 tests` | 0 | All checks passed |
| `.venv/bin/python scripts/check-version-sync.py` | 0 | 版本一致 |
| `git diff --check` | 0 | 无空白错误 |
| `cd frontend && npm run lint && npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true && npm run build` | 0 | 26 files / 161 tests passed；构建 1.56s |
| `node scripts/sync-web-assets.mjs && git diff --exit-code -- primer3/web_assets` | 0 | 同步后无差异（资源未变） |

3 个 skip 与 Batch A 相同：两项 B1 需要 Bowtie/bowtie-build，一项需要 samtools。它们不是通过。

## 3. 证据等级与限制

- **已复现**：413 响应现在带 `access-control-allow-origin` / `access-control-allow-credentials` / `x-request-id`；未授权 Origin 不会被回写；预检仍为 200。公式前缀在 CSV/TSV/XLSX 中被 `'` 前缀中和（XLSX 断言 `cell.data_type == "s"`）。
- **已复现**：长度上限按 monkeypatch 缩小到 32 后，11 条路径中的超限请求返回 422，限内请求返回 200。
- **未验证**：没有在真实 Excel/LibreOffice 中打开导出文件；没有做真实浏览器的下载与 413 交互；未测并发压力（429/413 与 SSE 慢消费者）。这些不能写成通过。
- **未测量**：本批没有性能基准；耗时仅为门禁执行记录。

## 4. 回滚与后续

回滚单位：`app.py` 中间件顺序与 legacy 限长、`export_service.py` 转义、`schemas/*` 与 `input_limits.py`、`api/v1/*` 限长、本测试文件与本文档。前端未改动，无需回滚前端资源。

未实施：Batch C（周期清理、目录权限、Compose/Docker、cookie Secure、日志级别）、Batch D（科学证据）。`PRIMER_MAX_WORKERS` 与同步端点并发预算（P3-3）仍未处理。
