# Brief A1 — Backend correctness / unfinished-feature audit

## Context
Repo: `/mnt/data02/T25ronglin/code/primer` (Primer3 Workbench, local-first FastAPI backend + React frontend).
Read `AGENTS.md` first. Do NOT change scientific criteria (Tm models, 3′ rules, scoring constants, defaults).

## Scope (backend only)
- `primer3/web/services/*.py`
- `primer3/web/api/v1/*.py`
- `primer3/web/schemas/*.py`
- `primer3/web/repositories/*`, `storage/*`, `workers/*` (only if a concrete issue is found)
Read `plan.md` §7 (open items) and `CHANGELOG.md` to avoid re-reporting known/deferred items.

## Goal
Find concrete **bugs**, **unfinished/partial features**, and **optimization opportunities** in backend code.
Prefer issues that are verifiable from code or a targeted test, not speculation.

## Method
1. Static review for: error handling gaps, wrong coordinate conversions, TODO/FIXME/pass placeholders, dead/incomplete branches, unbounded inputs, missing validation, resource leaks, thread-safety, cache invalidation.
2. Run targeted evidence where cheap: `.venv/bin/python -m pytest tests/ -q -k <area>` and `.venv/bin/python -m ruff check primer3 tests`.
3. For each finding give a **repro or evidence command** (command + exit code + observed output) when feasible; otherwise mark `待验证`.

## Deliverable
Write `docs/optimization/audit-2026-09-26/reports/A1-backend.md` in Chinese, format:

```
# A1 后端审计
## 方法与环境
## 发现清单
### [P0|P1|P2|P3] <标题>
- 位置: `path:line`
- 现象/证据: ...
- 影响: ...
- 建议修复: ...
- 证据命令与结果: `...` → exit N / 输出摘要
## 未完成/半成品功能
## 优化机会
## 待确认
```

Grading: P0 blocker/correctness/data-loss; P1 serious; P2 moderate; P3 nice-to-have.
Every finding MUST have `path:line`. Separate "confirmed" from "待验证".

## Constraints
- Read-only except your report file.
- If you run tests, set a unique data dir: `export PRIMER_DATA_DIR=$(mktemp -d)`.
- Do not edit `primer3/` code.
- Cap: 12 highest-value findings (do not pad).

## Output to stdout (≤10 lines)
Report path, counts per severity, and the 3 most important findings.
