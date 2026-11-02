# 最新稳定依赖与环境一致性迁移

> 日期：2026-10-20
> 状态：**已实施并通过升级后全量门禁**（前端 / 后端 / 资源对账 / 浏览器关键流程 / primer3-py 回归）
> 基线提交 / TaskStartSnapshot：`dfad650b7f84efa1f1f0871ee5b6d75f566c9f22`，开始时工作树干净
> 证据目录：[evidence/2026-10-20-latest-dependencies/](evidence/2026-10-20-latest-dependencies/)

## 目标与已确认边界

用户要求升级到实施时最新稳定兼容版并处理环境冲突。2026-10-20 按 npm/PyPI 官方元数据预检：React 19.3.1、Vite 8.3.4、Vitest 5.0.5、jsdom 30.1.3，以及 FastAPI 0.151.0、Pydantic 2.14.1 等为当时的稳定版。实施时保存精确快照，不使用 prerelease，也不把事后漂移的 latest 标签当作验证版本。

**用户明确批准的兼容例外**：ESLint 最新为 10.x，但 eslint-plugin-react 7.37.5 与 eslint-plugin-jsx-a11y 6.10.2 的 peer 上限仍是 9.x。按批准结论采用**最新兼容 ESLint 9.39.5**，保留现有 React/a11y 检查语义；不使用 force / legacy-peer-deps，也不声称所有包都处于无条件 latest。

范围是本仓库与项目虚拟环境：不升级宿主全局 Node/npm/Python，不改宿主全局缓存权限或 GUI 服务，不触碰其它项目。Python 保留现有 3.14 解释器（实测 3.14.8），不夹带 Python 3.15 迁移。缓存只使用工作区可写目录。科学判据（Tm 模型、评分常数、3′ 规则、坐标契约）零改动。

## 架构与来源

- 前端版本所有者：[package.json](../../frontend/package.json)；按用户 2026-10-20 后续要求，本仓库所有有效开发 / CI / Docker / 打包 / 当前文档入口统一 **pnpm**（现有 12.14.0，不全局重装），固定 `packageManager` 与唯一 pnpm 锁文件；npm 锁文件仅作迁移输入，迁移后删除。历史证据与旧报告不改写。
- Python 包元数据所有者：[pyproject.toml](../../pyproject.toml)；发布直接依赖精确版本在 [requirements.txt](../../requirements.txt)。二者与本机 `.venv` 同步，`pip check` 无破损。
- 工具配置：[Vite 配置](../../frontend/vite.config.js)、[ESLint 配置](../../frontend/eslint.config.js)、[CNB CI](../../.cnb.yml)、[GitHub workflows](../../.github/workflows) 与 [打包脚本](../../scripts)。Vitest 2 的 poolOptions CLI 在新版移除，所有有效门禁入口一起更新。
- 科学核心：内嵌 primer3-py 2.3.0（含本地补丁），上游最新 2.3.1；单独取上游差异、重放本地补丁、重编原生扩展并做科学对拍。底层 Primer3 引擎仍为 2.6.1，未变。
- 依据：[既有依赖审计](2026-10-09-core-flow-audit.md) 与 [准确性硬约束](pi-agent-optimization-contract.md) §3。

Change Necessity：锁文件与安装环境升级不可由文档替代；Vite/Vitest/React 等跨主版本要求最小配置和调用方迁移。仅改受影响的 owner，无关 UI 重构与新功能设计均未做。架构审查范围限于工具链/发布入口一致性与原生扩展，未新增业务 owner、API 或持久化格式。

TDD Route：off / skipped（用户未要求严格 TDD）。用已有回归与新增契约测试验证迁移；诊断失败必须找根因，不降低断言、不批量关规则。

## 1. 前端

### 1.1 声明与锁文件

| 包 | 声明（package.json） | 实装（node_modules） |
|---|---|---|
| react / react-dom | ^19.3.1 | 19.3.1 |
| vite | ^8.3.4 | 8.3.4 |
| vitest | ^5.0.5 | 5.0.5 |
| jsdom | ^30.1.3 | 30.1.3 |
| zod | ^4.6.7 | 4.6.7 |
| @tanstack/react-query | ^5.104.5 | 5.104.5 |
| @tanstack/react-virtual | ^3.14.21 | 3.14.21 |
| react-hook-form | ^7.90.0 | 7.90.0 |
| tailwindcss | ^4.3.3 | 4.3.3 |
| lucide-react | ^1.60.0 | 1.60.0 |
| eslint（**用户批准留在 9.x**） | ^9.39.5 | 9.39.5 |
| eslint-plugin-react / -jsx-a11y / -react-hooks | 7.37.5 / 6.10.2 / 7.1.1 | 同声明 |
| @testing-library/react | ^16.3.3 | 16.3.3 |
| @babel/parser | ^8.0.7 | 8.0.7 |

- 锁文件唯一化：`frontend/package-lock.json` **已删除**（`git status` 显示 `D`），新增 `frontend/pnpm-lock.yaml`；`frontend/pnpm-workspace.yaml` 固定 `storeDir: ../.pnpm-store` 与 `minimumReleaseAgeExclude`（@tanstack/query-core 5.104.5、@tanstack/react-query 5.104.5、lucide-react 1.60.0 三个刚发布的包）。
- `packageManager: pnpm@12.14.0`；`engines.node: ^22.22.2 || ^24.15.0 || >=26.0.0`、`engines.pnpm: ">=12.14.0 <13"`。
- `frontend/.nvmrc` 由 24.12.0 改为 **24.22.0**：原值不满足新 engines 的 `^24.15.0`，属声明/运行时冲突。

### 1.2 迁移到 Vite 8 / Rolldown、Vitest 5、React 19

- `frontend/vite.config.js`：`rollupOptions` → `rolldownOptions`；`manualChunks` → `output.codeSplitting.groups`，用 `vendorChunkName()` 保持旧 chunk 命名布局；`__dirname` → `import.meta.dirname`。
- `frontend/eslint.config.js`：`reactHooks.configs.recommended.rules` 已随插件 v7 移除，改为显式 `"react-hooks/rules-of-hooks": "error"`、`"react-hooks/exhaustive-deps": "warn"`；不自动开启未使用的 React Compiler 规则。
- 测试适配（2 个文件）：`GenomeLibraryPanel.test.jsx` 与 `useFlipList.test.jsx` 的正则收紧（`^Template 50\b` → `^Template 50(?![\d])`）；jsdom 30 下用 `vi.stubGlobal("matchMedia", …)` + `vi.unstubAllGlobals()` 取代直接赋值。
- Vitest 5 CLI：`--poolOptions.threads.singleThread` 被移除，统一改为 `--pool=threads --maxWorkers=1`。

### 1.2b 全量门禁暴露的两处用例脆弱点（已修，断言未削弱）

升级后全量（87 文件并行）复跑时出现两次**负载相关**失败，均已定位根因：

| 用例 | 现象 | 根因 | 处理 |
|---|---|---|---|
| `GenomeWorkspace.asyncComplete.review.test.jsx` | `Cannot read properties of null (reading 'jobId')` | 断言读取的是 **passive effect** 里写入的 `localStorage`；机器负载高时 effect 调度晚于可见状态渲染，断言抢先执行 | 断言包进 `waitFor`（等待“已持久化”这一事实，断言内容不变：存储的 jobId 必须等于本 job id；若应用不再持久化，仍会超时失败） |
| `GenomeLibraryScale.test.jsx`（10,000 行分页用例） | 全量并行时失败，单跑通过 | 该用例**本身耗时 3,915 ms**（逐页走完 200 页），已达 Vitest 默认 5 s 超时的 78%，并行负载下越线 | 为该用例声明 30 s 预算（`it.each(..., fn, 30_000)`），断言一字未改 |

两处都不是产品回归：单文件连跑 3 次全绿，全量复跑 2 次全绿（87 files / 637 tests）。

### 1.3 pnpm 统一（有效入口）

`AGENTS.md`、`README.md`、`docs/operations/development.md`、`docs/operations/packaging.md`、`docs/operations/release-readiness.md`、`plan.md` §6 验收命令、`Dockerfile`、`.cnb.yml`、`.github/workflows/quality-baseline.yml`、`.github/workflows/build-desktop.yml`、`scripts/build-portable.sh`、`scripts/build-portable-macos.sh`、`scripts/build-portable-win.bat`、`scripts/cloud-dev-setup.sh`、`scripts/release-gate.sh`、`scripts/check-frontend-budget.mjs`、`scripts/sync-web-assets.mjs` 全部改为 pnpm。npm 仅保留两类合法用途：安装 pnpm 自身（`npm install -g pnpm@12.14.0`）与宿主机上取得 Node/pnpm 的引导步骤。

`tests/test_w8_release_contract.py` 增加断言：Dockerfile 必须含 pnpm 行，且 **不得**出现 `"package-lock.json"` 或 `"npm ci"`。

历史文档（`docs/optimization/**` 旧记录、`docs/operations/code-review-report.md`、`plan.md` §1.3/§2 的历史基线）按用户要求保持原样，不改写历史。

## 2. Python

| 包 | 声明 | 实装（`.venv`） |
|---|---|---|
| fastapi | >=0.151.0 | 0.151.0 |
| uvicorn[standard] | >=0.54.0 | 0.54.0 |
| pydantic | >=2.14.1 | 2.14.1 |
| pydantic-settings | >=2.16.0 | 2.16.0（**2.16.1 未采用**，见下） |
| numpy | 2.5.4（requirements） | 2.5.4 |
| ruff | >=0.17.1 | 0.17.1 |
| build / setuptools / wheel | >=1.6.1 / >=84.2.0 / >=0.48.0 | 1.6.1 / 84.2.0 / 0.48.0 |
| pyinstaller | ==6.22.3 | 6.22.3 |
| pytest | 9.1.1 | 9.1.1 |
| openpyxl / biopython / dnachisel / pyyaml | 3.1.5 / 1.88 / 3.2.16 / 6.0.3 | 同声明 |

- **pydantic-settings 2.16.1 未采用**：上游 2.16.1 于 2026-10-20 11:37 发布，项目所用 CERNET 镜像（`https://mirrors.cernet.edu.cn/pypi/web/simple`）尚未同步，安装失败；因此按“稳定兼容版”固定在镜像可得的 2.16.0，并在 `requirements.txt` 精确钉住。这是镜像可用性限制，不是版本声明遗漏。
- 升级前项目环境落后于声明的三项（Pydantic 2.13.5 < 2.14.1、NumPy 2.5.3 < 2.5.4、PyInstaller 6.22.1 ≠ 6.22.3）已修正，`.venv/bin/python -m pip check` → `No broken requirements found.`（exit 0）。

## 3. 内嵌 primer3-py：2.3.0 → 2.3.1（独立差异与回归）

### 3.1 上游差异与本地补丁保留

上游 2.3.0→2.3.1 改动文件：`primer3/__init__.py`、`p3helpers.pyx/.pxd/.h`、`src/libprimer3/oligotm.c`、`src/libprimer3/read_boulder.c`、`thermoanalysis.pyx`。上游内容：docstring 修正、README 示例、misprime/mishyb 支持 bytes、`global_args` 不再就地修改、`seq_args` 为空时报 ValueError、许可证元数据、以及 oligotm/read_boulder/p3helpers 的内存安全修复。

本仓库的本地补丁全部保留（逐条复核）：

| 本地补丁 | 位置 | 状态 |
|---|---|---|
| `_THERMO_LOCK` 线程安全锁（8 处 + `import threading`） | `primer3/thermoanalysis.pyx` | 保留（与上游做三方合并，0 冲突） |
| `_thermo_locked` 包装 | `primer3/bindings.py` | 保留（上游未触碰） |
| `AMP_ALLOC_BOX_CAPACITY`（禁 VLA） | `primer3/src/libprimer3/amplicontm.c` | 保留（上游未触碰） |
| `_WIN32` mmap/getline 兼容垫片 | `primer3/src/libprimer3/masker.c` | 保留（上游未触碰） |

`p3helpers.c` 与 `thermoanalysis.c` 用 Cython 3.1.8 重新生成（与 Dockerfile 记录的流程一致）。

### 3.2 A/B 对拍（确定性探针）

探针：[primer3py_ab.py](evidence/2026-10-20-latest-dependencies/primer3py_ab.py)，覆盖 design pcr / generic / check / forced_pair、thermo、短寡核苷酸、非 ASCII、空 `seq_args`、线程安全。

- 升级前基线：[primer3py-before-2.3.0.json](evidence/2026-10-20-latest-dependencies/primer3py-before-2.3.0.json)
- 升级后结果：[primer3py-after-2.3.1.json](evidence/2026-10-20-latest-dependencies/primer3py-after-2.3.1.json)

逐键 diff **共 4 处差异**：

| 字段 | 2.3.0 | 2.3.1 | 判读 |
|---|---|---|---|
| `primer3_version` | 2.3.0 | 2.3.1 | 预期 |
| `empty_seq_args.raised` | `ValueError: Error setting Primer3 global args and sequence args…` | `ValueError: seq_args must be a non-empty dict…` | 同为 ValueError，仅文案更明确 |
| `non_ascii.tm` | `-999999.9999` | （字段移除） | **2.3.0 越界查表返回哨兵值** |
| `non_ascii.error` | （无） | `ValueError: Sequence contains non-ACGT base 'Ä' at position 8` | 上游内存安全修复生效：改为显式报错 |

**所有设计/热力学输出逐键完全相同**（diff 中无 design/thermo 差异），线程安全探针仍为 `thread_safety.matches_serial = true`（本地 `_THERMO_LOCK` 有效）。结论：科学判据未变，非 ASCII 序列从“静默返回哨兵值”变为“显式报错”，属上游修复的方向性改进，已如实记录。

### 3.3 上游 `global_args` 变更对本应用的影响（已核实）

上游改为“不就地修改 `global_args`”。本应用唯一受影响处是 `primer3/web/services/design_service.py` 中 `_diff_args(base_args, args)`（约 2083/2090/2098 行）：调用点 2068、`genome_service.py:2595`、`batch_service.py:295`（逐行重建 row_global_args）、`methylation_service.py:315`、`outward_design_service.py:279` 全部传入非空 `seq_args`。`_multi_factor_validation` 只读取 `PRIMER_*` 键（MIN_TM/OPT_TM/MAX_TM/MIN_GC/MAX_GC/OPT_GC_PERCENT/PRODUCT_SIZE_RANGE），不读 `SEQUENCE_*`，因此可见差异仅为自动优化报告中不再把 `SEQUENCE_*` 列为“变更项”。`misprime_lib` / `mishyb_lib` 本应用未使用。

## 4. 环境与声明/运行时/缓存冲突的处理

| 冲突 | 根因 | 处理 | 证据 |
|---|---|---|---|
| `ERR_PNPM_STORE_DIR_OPEN_OPERATION_LOCK` | pnpm 的 store 操作锁写在 `$XDG_RUNTIME_DIR`，宿主 `/run/user/1001` 是只读 tmpfs | 新增 `scripts/pnpm-env.sh`：**真实写探针**（`-w` 只看权限位，会误判可写）决定是否回落到 `$root/.tool-tmp/xdg-runtime` | `pnpm install --frozen-lockfile` exit 0（420 条，供应链策略通过） |
| `pnpm run test:run -- --pool=threads` 静默用默认 forks 池 | pnpm 12 会把字面 `--` 传给脚本，其后参数变成位置参数、被 vitest 忽略 | 全部入口删除 `--`，改写 `pnpm run test:run --pool=threads --maxWorkers=1` | 前端全量 87 files / 637 tests，exit 0 |
| Node 26 需 `NODE_OPTIONS=--no-experimental-webstorage` | Node 26 实验性全局 `localStorage` 遮蔽 jsdom 实现（Vitest 2/jsdom 25 时代） | 升级到 Vitest 5 / jsdom 30 后该差异消失，**不再需要该开关** | Node 26.10.0 上全量通过，未加该开关 |
| `tests/test_version_sync.py::test_no_stale_build_metadata_shadows_the_version` 失败 | 仓库根残留 `primer_web.egg-info`（早前可编辑安装产物）被 `importlib.metadata` 优先读到，遮蔽已安装元数据 | 删除该构建残留（`.gitignore` 已含 `*.egg-info/`），不删任何用户数据 | 该用例通过（3 passed） |
| `tests/test_synthesis_cancellation_http.py[tcp]` 报 `httpx.InvalidURL: Invalid port: ':1]'` | 宿主 `no_proxy` 含裸 IPv6 字面量 `[::1]`，httpx 把 bypass 项当 URL 解析 → authority `*[::1]` 被解析成端口 `:1]`，**任何同步 `httpx.Client` 都无法创建** | 测试侧修根因：回环客户端加 `trust_env=False`（回环测试本就不该走代理），不改宿主环境 | 该文件 2 passed（宿主 proxy 环境原样保留） |
| `.nvmrc` 24.12.0 不满足新 `engines` | 旧 `.nvmrc` 与新 jsdom 的 Node 下限冲突 | 改为 24.22.0（当前 24 LTS） | `engines` 与 `.nvmrc` 一致 |
| CI Node 版本浮动 | `node-version: 22` 随上游漂移 | 两个 workflow 钉到 `22.23.3`（与 `.cnb.yml` 的官方 tarball 同版本，满足 `^22.22.2`） | — |

## 5. 验证记录（升级后，全部实跑）

### 5.1 后端

```text
.venv/bin/python -m pytest tests/ -q
  → 1950 passed, 1 skipped, 34 deselected, 1 warning in 329.83s   (exit 0)
.venv/bin/python -m ruff check primer3 tests
  → All checks passed!                                              (exit 0)
.venv/bin/python -m pip check
  → No broken requirements found.                                   (exit 0)
```

原生扩展重编：`make -C primer3/src/libprimer3 clean all`（exit 0）+ `.venv/bin/python setup.py build_ext --inplace`（exit 0）→ `import primer3; primer3.__version__ == "2.3.1"`。

### 5.2 前端（Node 26.10.0 / pnpm 12.14.0）

```text
. . ./scripts/pnpm-env.sh && primer_pnpm_env "$PWD"
cd frontend && pnpm install --frozen-lockfile   → exit 0
pnpm run lint                                    → exit 0
pnpm run test:run --pool=threads --maxWorkers=1  → 87 files / 637 tests passed (102.05 s) exit 0
pnpm run build                                   → exit 0 (406 ms)
cd .. && node scripts/check-frontend-budget.mjs  → Bundle budget OK
node scripts/sync-web-assets.mjs                 → Synced frontend/dist -> primer3/web_assets (39 assets)
git diff --exit-code -- primer3/web_assets        → exit 0
```

预算：JS gzip 292,812 B、CSS 13,833 B、HTML 5,724 B，code gzip 合计 312,369 B。

**基线处理（如实记录）**：升级后相对仓库原有基线 `0d7c117`（282,023 B，旧工具链）**超出上限**（+30,346 B > 15,360 B）。已按仓库自带流程 `node scripts/check-frontend-budget.mjs --update` **有意更新基线**，并在基线 `note` 与 [归因记录](evidence/2026-10-20-latest-dependencies/bundle-budget-attribution.md) 中写明数字：同一份源码在旧工具链下是 292,122 B，即 **+10,099 B 属升级前既有产品漂移**（升级前已在限内），**本次升级净增 +20,247 B**，其中 `react-vendor` 一块 **+21,026 B**（用同一份上游文件测得：仅 `react-dom` 一项，React 19.3.1 比 18.3.1 大 **+21,338 B gzip**）。已排除：react-dom 重复打包、服务端代码混入、开发版 React、zod 拖累（`zod@4.6.7` 未被 `src/` 导入，完全被 tree-shake 掉）、压缩器差异（Oxc 比 esbuild 大约 3–4%，约 2.5 kB gzip，属次要项）。更新前的基线文件原样保存在证据目录，可重算该净增量。**更新后的基线相对当前构建为 +0 B**，这不是用重置基线掩盖超限：超限字节已逐条归因并写入基线 note 与归因文档。

资源同步：`node scripts/sync-web-assets.mjs` → 39 assets；`git diff --exit-code -- primer3/web_assets` → exit 0（重建产物逐字节一致，可复现）。

### 5.3 浏览器关键流程

脚本：[evidence/2026-10-20-latest-dependencies/browser/verify_flows.py](evidence/2026-10-20-latest-dependencies/browser/verify_flows.py)；结果：[result.json](evidence/2026-10-20-latest-dependencies/browser/result.json)；运行器：[run_browser.sh](evidence/2026-10-20-latest-dependencies/browser/run_browser.sh)。真实后端（`python -m primer3.web`，127.0.0.1:8836）+ 真实 Chromium（CDP），**6/6 通过**：

| 检查 | 结果 | 证据 |
|---|---|---|
| `bundle_identity` | pass | 服务端 `/` 的 SHA-256 = 仓库 `primer3/web_assets/index.html` 的 SHA-256（`10253dcc…b7458`），证明被验证的正是已提交产物 |
| `app_boot` | pass | `#design-sequence` 存在，15 个按钮，脚本正常加载 |
| `design_flow` | pass | 提交 600 bp 合成模板 → `POST /api/v1/design` 200、`pair_count = 100`，界面显示“找到 100 对引物” |
| `selection_flow` | pass | 参考模板 combobox 展开 3 个选项（`Gmax_880_v6.0.fa` 等）并成功选中，回读值变化 |
| `pagination_flow` | pass | 结果分页器 `‹ 1 / 10 ›` → 点击后 `‹ 2 / 10 ›` → 上一页回到 `‹ 1 / 10 ›` |
| `cloning_entry` | pass | `#/cloning` 渲染出克隆检查页（3 个卡片） |

### 5.4 依赖一致性

`pip check` 无破损；前端 `package.json` 声明与 `node_modules` 实装版本逐项一致（§1.1）；仓库内**只有** `frontend/pnpm-lock.yaml` 一个 JS 锁文件，`package-lock.json` 已删除；`git ls-files frontend/ | grep -E 'pnpm|package-lock'` 在提交后只剩 pnpm 锁文件。

## 6. 回滚单位

1. **Python 声明与环境**：`pyproject.toml` + `requirements.txt` + `.venv` 重建。
2. **前端清单/锁文件/配置/调用方**：`frontend/package.json`、`frontend/pnpm-lock.yaml`、`frontend/pnpm-workspace.yaml`、`vite.config.js`、`eslint.config.js`、两个测试文件，以及随之重建的 `primer3/web_assets/`。
3. **科学绑定**：`primer3/` 下的 2.3.1 源码 + 本地补丁 + 重编原生扩展（可整体回退到 2.3.0，不与前两项耦合）。

互不牵连：任一单位可单独回退，不需要 `--force`、不需要改宿主配置、不触碰用户数据目录。

## 7. 明确未验证 / 仍开放

- **跨平台原生 ABI**：本轮只在本机（Linux x86_64 / Python 3.14.8 / gcc）重编并验证扩展；macOS / Windows 的原生扩展未在本轮重编验证。
- **pydantic-settings 2.16.1**：受项目 pip 镜像限制未安装，声明停在 2.16.0；镜像同步后需再走一次升级验证。
- **ESLint 10**：按用户批准暂留 9.39.5，待 `eslint-plugin-react` / `eslint-plugin-jsx-a11y` 放开 peer 上限后再评估。
- **CI 与 .cnb 流水线**：本轮只改写配置，未在远端实际触发（无推送、无远端执行证据）。
- 浏览器验收覆盖关键流程（设计/选择/分页/克隆入口），**不覆盖**屏幕阅读器、真实移动设备与跨浏览器矩阵。
