# AGENTS.md — Primer3 Workbench

Local-first, single-user primer design workbench: Python/FastAPI backend, React/Vite
frontend, vendored Primer3 2.6.1 + primer3-py 2.3.0. This file applies to the whole
repository. Start with [plan.md](plan.md) for the current plan and
[docs/README.md](docs/README.md) for document status.

## Ground rules

- **Simplicity is a release criterion:** prefer reuse, small reversible PRs, and
  no extra framework/worker/database/page without measured necessity. Avoid
  speculative abstractions and unnecessary configuration.
- For feature work follow [lean PLAN](docs/roadmap/2026-10-09-PLAN.md) and
  [audited gaps](docs/optimization/2026-10-09-code-audit-ci-gates.md).
  For coding agents use the [short system prompt](docs/agents/primer-workbench-system-prompt.md).
- PRs must keep fast API smoke/scientific ablation and real Docker UI smoke
  passing; ablation mocks do **not** replace real BLAST/Bowtie scientific evidence.

- Never overwrite uncommitted user changes; check `git status` before editing.
- Do not change scientific criteria (Tm models, 3′ rules, scoring constants, defaults)
  as part of refactoring, UI, or performance work. That requires a separate design and
  validation; the hard constraints are in
  [docs/optimization/pi-agent-optimization-contract.md](docs/optimization/pi-agent-optimization-contract.md) §3.
- Coordinate systems: Primer3 regions are 0-based half-open; GFF/GTF are 1-based
  closed; BED is 0-based half-open. Convert only through named boundary functions and
  keep the coordinate system explicit on every payload.
- `not_screened`, `unavailable`, truncated and failed evidence must never be shown or
  logged as "pass".
- Keep document status truthful: completed work gets a verification record and a
  status update; never leave "未实施" on a plan that has been implemented.

## Environment setup

```bash
uv venv .venv --python 3.14
uv pip install -e ".[dev]" --python .venv/bin/python
make -C primer3/src/libprimer3 clean all
.venv/bin/python -c "import primer3.p3helpers, primer3.thermoanalysis"
```

`frontend/node_modules` is required for any frontend check (`pnpm install`).
pnpm is the only supported JavaScript package manager; the version is pinned by
`frontend/package.json` (`packageManager`) and the lock file is
`frontend/pnpm-lock.yaml`. There is no npm lock file in this repository.

## Gate commands (same as CI)

```bash
# Backend
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m ruff check primer3 tests

# Frontend
. . scripts/pnpm-env.sh && primer_pnpm_env "$PWD"
cd frontend
pnpm install --frozen-lockfile
pnpm run lint
pnpm run test:run --pool=threads --maxWorkers=1
pnpm run build
cd ..
node scripts/sync-web-assets.mjs
git diff --exit-code -- primer3/web_assets
```

`scripts/release-gate.sh` runs the full release path.

## Configuration contract

Precedence is `explicit CLI flag > environment / .env > Settings default`.
Environment names are derived from `Settings` fields in `primer3/web/settings.py`
(`PRIMER_` + upper-case field name) plus a few documented aliases.
`tests/test_config_contract.py` guards that documented variables map to real
settings and that every setting stays documented; update README / `.env.example`
together with the code.

The Docker image intentionally listens on a fixed internal `:8000`. Change the host
port through the Compose port mapping, not through `PRIMER_WEB_PORT`.

## Documentation

- Put optimization work under `docs/optimization/`, add a status header
  (`日期 / 状态 / 基线提交`), and register it in [docs/README.md](docs/README.md).
- Record measurements with machine, tool versions, dataset fingerprint, sample size
  and P50/P95. Do not report a single fastest run as a result.
- Keep `primer3/web_assets` in sync with `frontend/dist` via `scripts/sync-web-assets.mjs`.

## Verification evidence

For each change, report: files/symbols touched, exact commands with exit codes,
measured results (or `未验证`), and the rollback unit. Prefer failing tests before
fixes. Do not claim runtime behavior from static scans alone.
