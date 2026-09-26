# Brief A5 — UI/UX review of key flows ("界面优化没有完成")

## Context
Repo: `/mnt/data02/T25ronglin/code/primer`. React frontend. Read `AGENTS.md`.
Owner flagged that **UI polish is incomplete** and wants an audit of the UI, especially around template paste + specificity.

## Scope
Key pages/components (read the code; if a browser is available optionally note it, but static review is the baseline):
- `frontend/src/features/primer-design/PrimerDesignPage.jsx`, `SequencePrepPage.jsx`, `GenomeContextPanel.jsx`
- `frontend/src/features/specificity/SpecificityPage.jsx`
- `frontend/src/features/genome/GenomeWorkspace.jsx`
- `frontend/src/app/App.jsx`, shell/nav, `frontend/src/components/ui/*`

## Goal
A graded (P0–P3) UX/UI problem list with concrete `path:line` and actionable fixes. Focus on:
1. Inconsistent spacing/typography/color usage; ad-hoc styles vs design tokens (`shared/styles/theme.css`).
2. Interaction friction: too many steps, unclear affordances, missing loading/empty/error states.
3. Custom controls (listbox/select, dropdowns, tabs) vs native — consistency, keyboard, focus.
4. Responsive/layout breakage risks (fixed widths, overflow, long sequence handling).
5. Copy clarity + i18n consistency; raw/missing keys.
6. Accessibility: labels, aria, focus trap, contrast.
7. Specifically: the pasted-template → specificity → save-as-template journey's UX.

## Deliverable
Write `docs/optimization/audit-2026-09-26/reports/A5-ui-review.md` (Chinese): 评审范围与方法 / 分级问题清单(P0-P3, each 位置/问题/影响/建议) / 一致性矩阵(控件/字号/间距) / 优先修复建议(≤5) / 待确认.

## Constraints
- Read-only except your report.
- Evidence = `path:line` + short excerpt; optional screenshots only if a browser is runnable.

## Output to stdout (≤10 lines)
Report path, counts per severity, top 3 UX issues.
