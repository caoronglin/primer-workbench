# Brief A4 — Ablation / baseline evidence run

## Context
Repo: `/mnt/data02/T25ronglin/code/primer`. Read `AGENTS.md`.
Goal: establish the **current green/red baseline** and surface what is untested or silently skipped. This is the evidence base for the audit ("跑消融实验").

## Method (run, capture exact evidence)
Isolate data dir: `export PRIMER_DATA_DIR=$(mktemp -d)` before backend tests.

1. Backend: `.venv/bin/python -m pytest tests/ -q` → capture last 15 lines + exit code.
2. Backend lint: `.venv/bin/python -m ruff check primer3 tests` → exit code.
3. Frontend lint: `cd frontend && npm run lint` → exit code.
4. Frontend tests: `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` → capture passed/failed/skipped counts + exit code.
5. Frontend build: `npm run build` → exit code (do NOT run `scripts/sync-web-assets.mjs`).
6. Ablation scan (static, cheap):
   - Count `skip`/`xfail`/`pytest.mark.skip` in `tests/` and which areas they hide.
   - List features with **no test file** (map `primer3/web/services/*` and `frontend/src/features/*` to tests).
   - Note any test that is disabled/commented.
7. Record tool versions: `.venv/bin/python --version`, `node --version`, `npm --version`.

## Deliverable
Write `docs/optimization/audit-2026-09-26/reports/A4-baseline.md` (Chinese):
- 环境(versions)
- 各门禁 命令/退出码/结果摘要（pass/fail/skip 数）
- 失败清单（若有，附原文）
- 跳过/禁用测试清单与它们掩盖的风险
- 无测试覆盖的模块清单
- 结论：哪些是"未完成/未验证"

Also save raw terse logs to `docs/optimization/audit-2026-09-26/logs/` (e.g. `pytest.txt`, `frontend-test.txt`).
If a command fails to run for environment reasons, record that as `未验证` — do not fake a pass.

## Constraints
- Read-only except report + logs.
- Do not `npm ci` unless node_modules missing.
- Do not modify source. Time box heavy commands reasonably.

## Output to stdout (≤12 lines)
Per-gate exit codes + pass/fail/skip totals + which gates are 未验证.
