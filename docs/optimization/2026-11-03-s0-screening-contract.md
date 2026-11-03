# S0 契约止血：全基因组特异性筛查改为显式 opt-in

- 日期：2026-11-03
- 状态：已实施；后端定向回归通过，完整门禁以本次 HEAD 的 GitHub Actions 为准
- 基线提交：`main@df4a9ae4dc301e5e7113f275924f387e19b3c504`
- 对应计划：[D509 小步增量路线图 §S0](../roadmap/2026-10-09-PLAN.md) 与 [审计 P0-契约](../optimization/2026-10-09-code-audit-ci-gates.md)

## 范围

`POST /api/v1/design` 的全基因组筛查此前不看 `screen_specificity`：只要选了已索引参考并产生配对候选，后端就排队 BLAST，`bowtie_enabled=true` 还会让 Bowtie+BLAST 一起跑。字段默认值是 `false`，但默认关闭并不是运行保证。同一轮复核还发现前端开关在选中已索引参考时被强制点亮且不可点击，而请求仍发送表单值 `false`——界面显示“开”、请求发“关”。

本轮只做 S0 契约止血，不改科学算法、不改 Primer3/Tm/3′ 规则、不改坐标语义。

## 变更

| 文件 | 改动 |
|---|---|
| `primer3/web/api/v1/design.py` | 新增 `not request.screen_specificity` 分支：不排队任何全基因组任务，响应为 `specificity_status="not_requested"`、`blast_status="not_requested"`、`bowtie_status="not_requested"`；`bowtie_enabled` 只在筛查已被请求时补充 Bowtie 证据 |
| `primer3/web/schemas/design.py` | `screen_specificity` 改为带说明的 `Field(default=False)`，写明它是全基因组验证的唯一开关 |
| `frontend/src/features/primer-design/PrimerDesignPage.jsx` | 开关不再因已索引参考被强制点亮/禁用，请求值与界面一致；错配预算输入仅在开启时显示；`specificity_max_mismatches` 初值 `0 → 2` |
| `frontend/src/shared/lib/i18n.jsx` | 提示文案改为与新契约一致（开启才运行；关闭时结果标记为未筛查） |
| `tests/test_design_api_specificity.py` | 用显式 opt-in/opt-out 表格替换“默认就排队”的旧断言；组合筛查用例改为显式 opt-in |
| `frontend/src/features/primer-design/screeningOptIn.review.test.jsx` | 新增界面契约回归：开关状态、可编辑性、请求中的 `screen_specificity` 与错配预算 |
| `tests/test_api_contract_docs.py` | “已知缺口仍未修复”断言改为“缺口已关闭”断言 |
| `docs/api/runtime-contract.md` 等 | 同步运行时契约、README、架构与用户文档；`docs/api/backend-reference.md` 由 `scripts/docgen_backend_reference.py` 重新生成 |

## 默认错配预算的取舍（显式披露）

API schema 的 `specificity_max_mismatches` 早已是 `2`，单设计前端却固定发 `0`。仓库自己的[精度计划](full-stack-accuracy-plan.md)记录：`0` 会把 BLAST 退化为精确 k-mer 搜索，1–2 错配的真实脱靶**零召回**；历史实施计划也把 `0 → 2` 记为既定修正（H1.1）。因此前端对齐到 API 的 `2`，而不是把 API 改严。

- 影响：允许更多错配 → 报告更多潜在脱靶，召回更高、误判“唯一”更少；同时 BLAST 命中与计算量上升。
- 不涉及：Primer3 打分、Tm/GC 阈值、3′ 种子规则、坐标与筛查判据。
- 批量页仍沿用其自身 `0` 默认（`batch_service.py` 独立参数契约），本轮不动，列为待决项。

## 验证

- 后端定向：`pytest tests/test_design_api_specificity.py tests/test_api_contract_docs.py tests/test_ci_gates.py -q` → 24 passed（exit 0）。改前新表格用例先失败（exit 1），改后通过。
- `ruff check primer3 tests` 与 `git diff --check`：exit 0。
- 本地后端全量：`pytest tests/ -q` → **1976 passed / 1 skipped / 1 failed（22m55s）**。失败项 `tests/test_genome_index_cache.py::test_newly_indexed_genome_skips_the_first_read_rehash`（断言“本进程刚建的索引不应重新哈希”，实际重哈希 1 次）。**该失败与本轮改动无关**：把本轮两个 Python 改动 stash 后在同环境复跑仍以同样断言失败（36.71 s），而在同一提交的干净 worktree 中通过——即它依赖本机检出的既有构建/工具状态。远端 runner 每次提交都跑该用例且在 HEAD 上为绿（quality run 41419794638：1953 passed），故以远端结论为准；本轮不放宽该断言、不改动相关产品代码。
- 前端：本地依赖不完整（缺 `jsdom`/`@eslint/js`），lint/Vitest/build 由远端 runner 执行；本地只做 Babel 语法解析（新增与改动的 JS/JSX 全部通过）。
- 远端前端：Node 26.13.0 runner 上 **89 test files 全通过**（含新增 `screeningOptIn.review.test.jsx` 3 项）、lint、build、bundle budget 通过（gzip 增量 +2932 B，限额 15360 B）；首轮因新增用例误用未注册的 `toBeDisabled` 匹配器失败（1 项），改为原生 `disabled` 属性断言后转绿。CI 编译产物已下载并逐文件比对同步进 `primer3/web_assets`。
- 远端全量（HEAD `2d1f162`，quality run 41601159925）：后端 **1970 passed / 10 skipped**（含 B1 真实引擎 4 passed、CI 消融门禁 5 passed）、前端 89 files 通过、wheel、docker、PR quality gate 全部 success；Python 3.15 兼容任务（run 41601160099）success。
- S0 正负用例覆盖：`tests/test_design_api_specificity.py` 现有 18 项，含开（opt-in 排队 BLAST / BLAST+Bowtie）、关（默认与显式关闭均不排队；`bowtie_enabled` 单独不触发）、无参考（不排队、`not_requested`）、不可用（`unavailable`，绝不升格为通过）四类；定向 18 passed（exit 0）。
- 未验证：真实浏览器交互、真实 BLAST/Bowtie 全链路（S1 范围）、批量页默认、其它任务入口、重复提交（任务去重沿用既有 `dedupe_key` 行为，本轮未新增用例）。

## 回滚单元

- 单元 A：后端排队分支 + schema 描述 + `tests/test_design_api_specificity.py` + `tests/test_api_contract_docs.py` + 运行时契约文档。
- 单元 B：前端开关/默认值/文案 + `screeningOptIn.review.test.jsx`。
- 单元 C：`docs/api/backend-reference.md` 的生成物刷新。

## 交付产物（HEAD `2d1f162`，portable run 41601176125）

| 平台 | 大小 | SHA-256 | 冻结冒烟 |
|---|---|---|---|
| Linux x86_64 | 381,758,403 B | `b3b70a3280c61dea0b9a0caff54ed86098f0e1ae1ad44dfa9eb1a05716ddb7e9` | 10/10 passed |
| macOS x86_64 | 270,420,765 B | `1e4932492bf7895a723c1e070fa962047a605e42464e05d4cb0f175f8d227c9e` | 10/10 passed |
| Windows x86_64 | 199,784,842 B | `4affe630f3e7d5e1a8320fa93e51a3e4ee6f81a9f118b849c2f8a90001fb9e32` | 10/10 passed |

三个归档的侧车 SHA-256 均 `sha256sum -c` 通过；冒烟覆盖 frozen help、ready/health 原生绑定、内嵌前端资源、设计与热力学、克隆、合成与密码子表、XLSX 导出、分片上传与区域序列、6 个原生 companion、BLAST+ 离线索引与检索。本地产物位于 `dist/remote/2d1f162/`（仓库忽略目录）。未创建 tag、未发布 GitHub Release。
