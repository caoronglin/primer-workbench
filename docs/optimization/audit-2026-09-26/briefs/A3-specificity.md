# Brief A3 — Specificity feature gap analysis (pasted template + save as template)

## Context
Repo: `/mnt/data02/T25ronglin/code/primer`. Local-first primer workbench.
Read `AGENTS.md` first (coordinate systems, do-not-break scientific criteria).

## Requirement (from owner, Chinese)
"加入特异性检测，粘贴的『模板序列』也可以进行特异性检测，也可以保存称为模板，他可能就是一个质粒。"
Interpretation: when the user pastes a **template sequence** (possibly a plasmid, no genome needed), they must be able to (a) run **specificity detection against that pasted template**, and (b) **save the pasted sequence as a reusable template** (into the template library / presets).

## Current state (already confirmed — verify and extend)
- Backend has `POST /api/v1/specificity/local` → `SpecificityService.check_local_single / local_check` (`primer3/web/services/specificity_service.py`, `primer3/web/api/v1/specificity.py`).
- Frontend has `useLocalSpecificity`, `useLocalPairSpecificity` (`frontend/src/shared/api/hooks.js:469+`) used by `frontend/src/features/specificity/SpecificityPage.jsx`.
- `PrimerDesignPage.jsx` pastes/cleans a template and can run local pair specificity while designing.

## Goal (READ-ONLY analysis — do not implement yet)
Produce the precise **gap** between current state and the requirement, plus a minimal implementation plan.

Answer explicitly:
1. Where does a user currently paste a template sequence? (`PrimerDesignPage`, `SequencePrepPage`, `SpecificityPage`, genome/local-data import?) Give `path:line`.
2. Is "specificity against the pasted template" reachable from the design page? If yes, how; if no, what's missing (endpoint exists but UI unwired? state not passed?).
3. Is "save pasted sequence as a template" implemented anywhere? Where would it belong (upload repository vs presets vs local-data)? What does `primer3/web/repositories/upload_repository.py` and `local_data_service.py` support? Give `path:line`.
4. Identify the **smallest** change set to satisfy the requirement end-to-end (backend endpoint/schema if any + frontend wiring + tests), with exact files.
5. Risks: coordinate systems, size limits, dedupe, persistence format, plasmid vs genome semantics.

## Deliverable
Write `docs/optimization/audit-2026-09-26/reports/A3-specificity.md` (Chinese): 现状 / 需求映射矩阵(需求→当前支持→缺口) / 最小实现方案(文件级) / 验收口径 / 风险 / 待确认.

## Constraints
- Read-only. Every claim needs `path:line`.
- No code edits.

## Output to stdout (≤10 lines)
Gap summary + the minimal file-level plan + confidence.
