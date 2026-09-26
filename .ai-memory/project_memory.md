# 项目记忆 — Primer3 Workbench

> L3 项目级记忆（提交 Git）。规则、约束、决策、教训。用户级偏好另存 `{USER_PROFILE}/.ai-memory/user_profile.md`。

## Decision Record: 后端参考文档采用 AST 生成

**日期**: 2026-09-26
**问题**: 后端服务层（9k+ 行）与 v1 端点缺少函数级、可溯源的参考；手写易与实现漂移。

### 选项分析

| 选项 | 优势 | 劣势 | 复杂度 |
| --- | --- | --- | --- |
| 手写 Markdown | 叙述丰富、可加示例 | 易漂移、难全量、易漏 | 中 |
| AST 脚本生成 | 每条带 `file:line`、可一键刷新、覆盖全 | 叙述较薄 | 低 |
| 混合（AST 骨架 + 人工叙述） | 兼顾 | 当前未做 | 中 |

### 决策

**选择**: AST 脚本生成至 `docs/api/backend-reference.md`（生成器 `scripts/docgen_backend_reference.py`）。
**理由**: 可溯源是第一质量门槛；生成可重复，避免实现漂移。
**Trade-offs**: 叙述性弱，复杂语义仍需人读源码；生成时间戳非确定（正文确定）。

### 影响范围

- `docs/api/backend-reference.md`、`scripts/docgen_backend_reference.py`、`docs/README.md` 入口
- 修改 `primer3/web/{api/v1,services,schemas,settings.py}` 后应重跑生成器

### 撤销条件

若需人工丰富的使用示例/异常说明成为主诉求，改为「AST 骨架 + 人工增强」混合模式。

## Project Convention: 文档来源可溯源

**类型**: 文档规范
**适用范围**: `docs/` 下全部文档

### 规范内容

关键结论、接口字段、默认值、限制条件必须标 `来源：path:line`；无法验证标 `待确认`，不得虚构来源。

### 示例

**正确**: `| \`POST\` | \`/design\` | \`design_primers\` | ... | \`primer3/web/api/v1/design.py:15\` |`

**错误**: 写「默认 50 mM」却不给源码/Spec 位置。

### 发现来源

2026-09-26 后端参考文档任务；与 skill `doc-generation` 第五步一致。
