# Brief A2 — Frontend correctness / unfinished-UI audit

## Context
Repo: `/mnt/data02/T25ronglin/code/primer`. React + Vite frontend in `frontend/`.
Read `AGENTS.md` first. Frontend gates: `npm run lint`, `npm run test:run`, `npm run build`.

## Scope (frontend only)
- `frontend/src/app/*` (routing, shell)
- `frontend/src/features/*` (all pages)
- `frontend/src/shared/*` (hooks, api, lib)
Look for **unfinished UI**, **broken/edge-case flows**, **dead code**, **stale wiring**, **a11y gaps**.

## Goal
Concrete, verifiable frontend defects and incomplete features. The owner specifically flagged "界面优化没有完成" (UI polish incomplete) and a pasted-template specificity/save flow.

Specific things to check:
1. Flows that are wired but not finished (buttons that do nothing, TODO, `App.jsx.old` leftovers, unused components/exports).
2. `features/primer-design/PrimerDesignPage.jsx`: paste/import a template sequence → does it support running specificity on the pasted sequence and saving it as a template? Trace the wiring.
3. `features/specificity/SpecificityPage.jsx`: local template check UX completeness.
4. i18n coverage: keys referenced vs defined in `shared/lib/i18n.jsx` (missing keys render raw).
5. a11y: missing labels/aria, keyboard nav on custom listbox/select.

## Method
- Static + `npm run lint` and targeted `npm run test:run -- <file>` for evidence.
- Every finding needs `path:line`. Mark confirmed vs `待验证`.

## Deliverable
Write `docs/optimization/audit-2026-09-26/reports/A2-frontend.md` (Chinese) with sections: 方法与环境 / 发现清单(P0-P3, each: 位置/现象/影响/建议/证据) / 未完成功能 / 死代码与陈旧文件 / a11y 与 i18n / 待确认.

## Constraints
- Read-only except your report.
- Do not run `npm ci` unless needed; node_modules exists.
- Cap 12 findings.

## Output to stdout (≤10 lines)
Report path, counts per severity, top 3 findings.
