# Primer3 Workbench 审计与优化计划

> 状态：**执行中**（Batch -1 → 3 已实施，记录见 [docs/optimization/2026-09-15-audit-execution.md](docs/optimization/2026-09-15-audit-execution.md)；Batch 4 与浏览器验收待决策/环境）
> 审计日期：2026-09-15
> 审计基线：`main` @ `43d4958`，工作树干净
> 本文只定义问题、目标和施工批次，不代表任何功能或性能已经通过验收。

## 0. 执行摘要

当前没有证据表明存在 P0 级科学结果错误、数据损坏或默认网络暴露。最值得先处理的是：

1. **P1 配置契约**：`PRIMER_WEB_PORT`、`PRIMER_OPEN_BROWSER`、`PRIMER3_CORE_PATH` 和热力学缓存变量名存在读取方与文档不一致。
2. **P1 开发入口**：开发文档使用的 `python -m primer3.web` 缺少 `__main__.py`。
3. **P1 文档/Agent 入口漂移**：优化文档状态与当前代码不一致，并引用不存在的项目 Skill。
4. **P2 质量门禁**：Ruff 已配置但没有进入 CI；前端 Bundle 预算仍是人工检查。
5. **证据债务**：B2 公开数据集只部分覆盖，3 个 indel case 仍为 `not_screened`，hg38 全基因组内存门禁尚未完成。

推荐顺序：

```text
Batch -1 建立可复现基线
    ↓
Batch 0 配置与开发入口止血
    ↓
Batch 1 文档/Agent 状态治理 + 质量门禁
    ↓
Batch 2 UI/a11y/i18n 与首次使用体验
    ↓
Batch 3 Bundle/浏览器性能测量
    ↓
Batch 4 科学证据闭环
    ↓
Batch 5 增量重构
```

---

## 1. 审计范围、方法与证据口径

### 1.1 审计范围

- Python/FastAPI 后端、Primer3/Cython 绑定、FASTA/GFF/BED/特异性服务、任务执行器。
- React/Vite 前端、候选结果与基因组预览、i18n、响应式和无障碍入口。
- CLI、Docker Compose、PyInstaller 入口、CI/CD、依赖和配置文档。
- `docs/optimization/` 中既有方案与验证记录的状态一致性。

### 1.2 证据等级

- **源码确认**：通过源码、配置或文件树可以确定；附路径和行号。
- **静态实测**：本次实际执行扫描命令得到；不等同于运行时验收。
- **运行时待验证**：需要依赖安装、原生扩展、真实外部工具、浏览器或大数据集。
- **历史记录**：来自仓库既有验证文档，只能作为历史证据，不能替代当前基线复测。

### 1.3 当前环境限制

本次环境事实：

- Python 3.14.6；从仓库根目录导入的是当前源码中的 `primer3`，不是外部安装包。
- 当前 Python 有 `pydantic`，但缺少 `pydantic-settings`、FastAPI 和 pytest；`import primer3.p3helpers` 因原生扩展未编译而失败。
- Node v26.8.1、npm 11.19.0；`frontend/node_modules` 不存在。
- gcc、make 可用；未运行浏览器和 Chrome DevTools MCP。
- `uvx ruff` 可运行，本次扫描版本为 0.16.7；该版本来自临时工具环境，不代表项目已锁定该版本。

因此本次没有宣称后端测试、前端测试、浏览器交互、真实 Bowtie/BLAST 或性能目标通过。

---

## 2. 技能选择

| 技能 | 使用方式 | 边界 |
|---|---|---|
| `systematic-debugging` | 先定位根因，再列修复；每项问题附证据、影响和验证方式 | 不把静态扫描结果写成运行时故障 |
| `brainstorming` | 把本文件作为实施前设计；先批准批次和决策，再改代码 | 本轮不执行实现 |
| `ui-ux-pro-max` | 检查键盘、焦点、触摸目标、响应式、主题和信息层级 | 真实视觉/a11y 结果留到浏览器批次 |
| `web-perf` | 使用“先建基线、再量化优化”的性能方法 | 当前没有 DevTools MCP，未测 LCP/INP/长任务 |
| `receiving-code-review` | 对上一轮审计建议逐条核对，修正不准确或过度推断的结论 | 不盲目接受“专业化”重构建议 |
| `self-improving` | 将启动命令、坐标契约、科学红线和文档状态沉淀到仓库 Agent 入口 | 不自动写入用户主目录记忆 |
| `browser-auto` / `opencli-browser` | 后续真实浏览器交互验证的备选工具 | 当前未启用 |
| `academic-researcher` | 仅在 indel/gapped 判据需要文献评审时启用 | 不用于普通代码审计 |

不采用与项目无关的 Cloudflare、Lark、Office 文档、PPT、Excel 等技能。

---

## 3. 项目快照

| 项目 | 当前事实 |
|---|---|
| 版本 | 应用目标版本 3.7.2；应用代码、容器、文档中存在多处重复版本串 |
| 后端 | Python ≥3.14，FastAPI + Pydantic；`primer3/web` 71 个 Python 文件，整个 `primer3/` 76 个 Python 文件 |
| 前端 | React 18 + Vite 5 + TanStack Query + Tailwind 4；`frontend/src` 约 1.75 万行 |
| 测试文件 | `tests/` 共 57 个 Python 文件，其中 48 个文件名匹配 `test_*.py`；前端 23 个测试文件，历史记录约 154 个用例 |
| CI | GitHub Actions 质量门禁 + CNB 构建/预览/发布流水线 |
| 运行形态 | `primer`/`primer-web` CLI、Docker Compose、PyInstaller 便携包；默认本地单用户、回环监听 |
| 已有能力 | Primer3 设计、热力学、批处理、基因组/注释、Bowtie/BLAST 特异性、历史任务、导出、基因组上下文预览 |

---

## 4. 问题清单

### 4.1 P1：发布前或开发入口必须修复

#### P1-CFG：配置读取方、变量名和部署语义不统一

**根因**：CLI、Docker、`Settings`、便携入口和文档分别定义了配置，没有统一的变量契约测试。

| 子项 | 证据 | 影响 |
|---|---|---|
| `PRIMER_WEB_PORT` 未被普通 CLI 作为默认端口读取 | `primer3/web/__init__.py:25-29` 中 `--host` 读取 env，但 `--port` 固定 `default=8000`；`settings.py:26-27` 的 `web_port` 没有读取方 | 用户设置端口后仍监听 8000 |
| Docker 内部端口是固定语义，但文档容易使人误以为 env 可直接改变端口 | `Dockerfile:161` 固定 `--port 8000`，Compose 映射也是 `8000:8000` | 只改 `PRIMER_WEB_PORT` 不会改变 Docker 监听端口；宿主端口与容器端口概念混淆 |
| `PRIMER_OPEN_BROWSER` 未接入普通 CLI | `settings.py:114` 有字段，但 `primer3/web/__init__.py` 只实现 `--no-browser`；该字段全仓库无 CLI 读取方 | 用户设置 `PRIMER_OPEN_BROWSER=false` 仍可能打开浏览器 |
| `PRIMER3_CORE_PATH` 文档名没有读取方 | `README.md:213`、`.env.example:30` 使用该名称；`primer3/core.py:23-26` 使用固定路径；Web 适配器读取 `settings.primer3_core_path`，按字段推导的名称是 `PRIMER_PRIMER3_CORE_PATH` | 用户按文档指定 core 路径不生效 |
| 热力学缓存文档名错误 | `README.md:224` 使用 `PRIMER_THERMO_CACHE`；settings 字段为 `thermo_cache_size`，标准推导名为 `PRIMER_THERMO_CACHE_SIZE`；`.env.example` 中没有该变量 | 缓存大小配置被静默忽略 |

**处理决策**：

- CLI：`显式 CLI 参数 > 环境变量 > Settings 默认值`；新增对 `PRIMER_WEB_PORT` 和 `PRIMER_OPEN_BROWSER` 的测试。
- Docker：保留容器内部固定 8000，把宿主端口配置放在 Compose 的端口映射中；文档不要把 `PRIMER_WEB_PORT` 描述为 Docker 宿主端口控制项。
- core 路径：规范使用 `PRIMER3_CORE_PATH`，兼容 `PRIMER_PRIMER3_CORE_PATH`；或反过来，但必须只保留一个文档规范名并测试别名优先级。
- 缓存：规范使用 `PRIMER_THERMO_CACHE_SIZE`，可兼容旧的错误配置名但不得让两者优先级不明确。

#### P1-DX：开发文档的启动命令不可执行

- `docs/operations/development.md:16,42` 使用 `python -m primer3.web --reload --no-browser`。
- 仓库没有 `primer3/web/__main__.py`。
- `pyproject.toml` 的实际脚本入口是 `primer` 和 `primer-web`。

建议新增 `primer3/web/__main__.py` 委托 `main()`，保留文档命令；同时在 README 和开发文档中统一推荐命令。

#### P1-DOC：优化文档和 Agent 入口漂移

- `docs/optimization/phase-3-closeout-plan.md:3` 仍写“尚未实施”，但 `phase-3-verification.md` 已记录 C01–C08 的实施结果，代码也存在对应实现。
- `remaining-gaps.md:88` 写 B2 不存在，但 `tests/test_public_dataset_accuracy.py` 已提供 Primer3 自带输入的一部分覆盖；这不等于 B2 公开特异性数据集已经完成，应改为“部分覆盖”。
- `pi-agent-optimization-contract.md:150` 引用 `.agents/skills/primer3-frontend-workflow/SKILL.md`，仓库中不存在该路径。
- `docs/` 没有总索引，多个优化文档缺少统一的状态、基线提交和最后核对时间。

影响：后续 Agent 可能重复施工、误把历史计划当作当前缺陷，或进入不存在的 Skill。

---

### 4.2 P2：质量、可维护性和发布风险

#### P2-RUFF：Ruff 已配置但没有质量门禁

**静态实测（Ruff 0.16.7）**：

- `primer3/web`：27 项，其中 24 项可自动修复。
- `tests/`：176 项，其中 118 项可自动修复。
- vendored 顶层 `primer3/{analysis,bindings,argdefaults,core}.py` 与 `primer3/__init__.py`：315 项，其中 294 项可自动修复，主要是上游类型注解风格。

证据：`pyproject.toml` 已配置 `[tool.ruff]`，但 `.github/workflows/*`、`.cnb.yml` 和 `scripts/release-gate.sh` 没有 Ruff 步骤。

建议：

1. 先只处理项目自有的 `primer3/web`，修完后纳入 GitHub/CNB 门禁。
2. 再单独处理 `tests/`，不要在同一个 PR 中强行清理全部 vendored 代码。
3. 明确 vendored 文件的 Ruff 豁免规则，并记录上游来源。
4. CI 使用安装环境中的 `python -m ruff`，固定版本或提交锁文件；不把无锁定的 `uvx ruff` 作为正式门禁。

#### P2-BUNDLE：前端 Bundle 预算没有自动门禁，历史口径不一致

`docs/optimization/phase-3-verification.md` 的最新历史记录为：

- v3.6.0：223,009 B gzip 总量
- v3.7.2：238,056 B gzip 总量
- 相对 v3.6.0：增加 15,047 B / 14.69 KiB，低于 15 KiB 上限 313 B
- 相对 v3.4.9：累计增加 26,211 B / 25.60 KiB，超过 15 KiB

`w8-verification.md` 中的 129 B 是更早工作树的历史数据，不能作为当前基线。

建议同时记录两种指标：

- **施工包增量门禁**：以施工前基线为比较点，沿用 15 KiB 的单施工包上限。
- **累计总量**：只做发布报告，除非产品方另行批准绝对上限。

脚本需要记录基线提交、构建工具版本、参与统计的文件集合和 gzip 参数，避免再次发生基线漂移。

#### P2-I18N：i18n 双轨制和无障碍自动化不足

- 15 个非测试前端文件内联使用 `language === "zh" ? ... : ...`，其中 `UsagePage.jsx` 维护整页 COPY。
- `frontend/eslint.config.js` 没有 `eslint-plugin-jsx-a11y`。
- 前端测试中没有 axe 类无障碍冒烟检查。

这不是“当前英文一定不可用”的证据，因为多数内联分支包含中英文；问题在于文案容易漂移，新增语言成本高，a11y 回归没有自动拦截。

#### P2-CONFIG-DOC：配置文档覆盖不完整

由 settings 字段推导的变量中，以下变量未完整出现在示例或 README：

- `.env.example` 缺少：`PRIMER_CHUNK_SIZE`、`PRIMER_LOCAL_DATA_ROOT`、任务历史保留相关变量、`PRIMER_USE_BINDINGS`、规范化的 core/cache 变量等。
- README 配置表缺少：`PRIMER_CHUNK_SIZE`、`PRIMER_LOCAL_DATA_ROOT`、`PRIMER_UPLOAD_TTL_HOURS`、`PRIMER_USE_BINDINGS` 等。
- `PRIMER_CORS_ORIGINS` 在 `app.py:154-164` 直接读取，`.env.example` 有说明，但 README 配置表没有说明。
- 便携入口使用 `PRIMER_HOST`/`PRIMER_PORT`，主 CLI 使用 `PRIMER_WEB_HOST`/`PRIMER_WEB_PORT`，需要明确入口差异或提供别名。

#### P2-VERSION：运行时版本重复硬编码

应用版本出现在 `primer3/web/app.py`、`primer3/web/__init__.py`、`primer3/web/api/v1/engine.py`、`frontend/src/app/App.jsx`、Docker/Compose 和文档中。

建议：

- API、CLI、状态栏等运行时展示统一读取一个版本源。
- `primer3_params.json` 的 `registry_version` 单独判断，不自动等同于应用版本。
- Docker tag 和历史发布文档允许保留历史版本，但当前配置文件由 CI 检查一致性。

#### P2-DEPENDENCY：依赖声明有两个来源但没有同步策略

- `pyproject.toml` 使用范围版本。
- `requirements.txt` 使用精确版本。
- 当前两者包集合基本一致，但仓库没有 `uv.lock`/pip-tools 锁文件，也没有同步检查。

先明确三类依赖的职责：运行时、开发测试、发布工具。然后选择一种策略：

- 提交并维护 `uv.lock`；或
- 保留 `requirements.txt` 作为容器锁定输入，并在 CI 中固定开发工具版本。

不要在同一批次同时迁移所有依赖管理工具。

#### P2-MAINT：模块和组件过大

当前较大的文件包括：

- `primer3/web/services/design_service.py`：1915 行
- `primer3/web/services/genome_service.py`：1452 行
- `primer3/web/workers/executor.py`：1445 行
- `frontend/src/features/primer-design/PrimerDesignPage.jsx`：1710 行
- `frontend/src/features/primer-design/GenomeContextPanel.jsx`：1626 行
- `frontend/src/shared/lib/i18n.jsx`：1006 行

这是维护风险而非立即缺陷。只能在功能触达时按 hook、纯函数、子组件逐步提取，禁止为了降低行数进行大范围重写。

---

### 4.3 P3：体验改进候选

1. `frontend/src/primer3-api-params.js` 全仓库无引用，约 6.5 KB；确认无动态加载后删除。
2. 设计页没有直接的“载入示例序列”入口；演示参考资源能力存在于模板/基因组工作区，首跑路径仍不够短。
3. CLI 没有 `--version`、`--data-dir` 和 `doctor`；数据目录默认是相对当前工作目录的 `./primer-data`（`settings.py:32`）。
4. CI 没有覆盖率报告或棘轮阈值；前端 lint 脚本没有显式 `--max-warnings=0`。

这些项目不应阻塞当前补丁发布，应在 P1/P2 稳定后再做。

---

## 5. 科学证据债务（独立于工程优先级）

这些事项不能通过 UI 重构或一般单元测试“顺带解决”，也不能把 `not_screened` 转成 `pass`：

| 事项 | 当前状态 | 下一步 |
|---|---|---|
| indel/gapped | B1 中 3 个 case 明确为 `not_screened`；Bowtie 1 本身不覆盖 gap | 用 BLAST 或经过评审的 gapped criterion 补覆盖；否则在产品文案中显式声明能力边界 |
| B2 公开数据集 | `tests/test_public_dataset_accuracy.py` 只覆盖 Primer3 自带输入与 wrapper 一致性，不是完整公开特异性数据集 | 建立 RTPrimerDB、论文案例、重复序列等可追溯数据集，记录许可、版本和 ground truth |
| B3 湿实验反馈 | 当前没有湿实验回流数据集 | 作为长期产品/科研项目单独立项，不纳入普通工程门禁 |
| hg38 全基因组内存 | 仓库记录明确表示尚未完成 | 固定硬件、数据版本、磁盘和工具版本后测 RSS/耗时；无法测时明确发布限制 |
| k-mer 预筛 | 当前有 Python 预筛，暂无实测 hit 量证明必须新增 | 先测量，再决定；不把它作为默认施工项 |

任何评分常数、Tm 默认值、3′ 判据或“成功率”解释的改变，都必须单独建立科学验证方案。

---

## 6. 优化目标与设计原则

### 6.1 配置和运行一致性

- 一个规范变量名，一个明确优先级，一个契约测试。
- 区分 CLI 参数、容器内部端口和宿主机端口。
- 错误环境变量尽量显式告警，而不是被 `extra="ignore"` 静默吞掉。

### 6.2 文档和 Agent 可用性

- `docs/README.md` 作为文档入口，维护每篇文档的 `状态 / 基线提交 / 最后核对日期`。
- 创建项目级 `AGENTS.md`，记录启动、测试、坐标系统、科学红线和不应覆盖用户改动的规则。
- 创建 `.agents/skills/primer3-workbench/SKILL.md`，并把旧合同中的失效引用统一改为该路径。
- 已完成方案写回状态；被替代方案标记 `superseded`，不直接删除历史证据。

### 6.3 质量门禁

- 先建立当前基线，再逐目录引入 Ruff。
- Vendored 代码与项目自有代码分开处理。
- Bundle、测试、静态检查都必须记录版本和基线，不以一次最快结果代替统计。

### 6.4 UI/UX

主流程保持：

```text
选择目标 → 设置必要条件 → 设计 → 查看当前候选 → 检查证据 → 导出
```

折叠只能减少认知负担，不能隐藏当前候选、产物长度、验证状态、阻断错误或证据缺失。新文案优先使用 `t()`，错误状态不能只靠颜色表达。

---

## 7. 执行批次

### Batch -1：建立当前基线

**目的**：把“当前失败”与“改后回归”分开。

任务：

1. 在隔离环境安装 `pip install -e ".[dev]"`。
2. 编译 `primer3/src/libprimer3` 和 Cython 原生扩展。
3. 运行后端全量测试、前端 `npm ci`/lint/test/build。
4. 如果外部工具可用，单独记录 Bowtie/BLAST 版本和 B1 结果。
5. 记录 OS、CPU、内存、Python/Node/Vite/Vitest/Ruff 版本、HEAD、数据 SHA-256 和耗时。

交付：`docs/optimization/current-baseline-YYYY-MM-DD.md`，只记录事实，不写优化结论。

### Batch 0：配置与开发入口止血

改动：

- 修正 CLI 的端口、浏览器开关和 core/cache 环境变量契约。
- 确定 Docker 固定内部端口与 Compose 宿主端口的文档语义。
- 新增 `primer3/web/__main__.py`。
- 更新 README、`.env.example`、`docs/operations/development.md`。
- 新增配置契约测试，覆盖规范名、别名、优先级和默认值。

验收：

- mock `uvicorn.run` 或测试纯参数解析函数，断言 `CLI > env > default`。
- 覆盖 `PRIMER_WEB_PORT=9123`、`PRIMER_OPEN_BROWSER=false`、core/cache 变量名。
- `python -m primer3.web --help` 可执行。
- Docker smoke 明确验证容器内 8000 与宿主端口映射，而不是只修改环境变量。
- `python -m pytest tests/test_settings.py tests/test_config_contract.py -q` 通过。

### Batch 1：文档/Agent 状态治理与质量门禁

改动：

- 修正 `phase-3-closeout-plan.md`、`remaining-gaps.md` 的状态和 B2 描述。
- 增加 `docs/README.md`。
- 增加 `AGENTS.md` 与 `.agents/skills/primer3-workbench/SKILL.md`，同步修正旧引用。
- 固定 Ruff 运行版本或提交锁文件。
- 先清零 `primer3/web` 的 27 项，再接入 GitHub/CNB；tests 的 176 项另做 1B。
- 删除无引用的 `frontend/src/primer3-api-params.js`。

验收：

- `python -m ruff check primer3/web` exit 0，并在两条 CI 中执行。
- vendored 文件的豁免有路径和理由，不能靠全局关闭规则。
- 文档索引中的状态与代码/验证记录一致。
- 删除死文件后前端 import、测试和构建不回归。

### Batch 2：UI/a11y/i18n 与首次使用体验

改动：

- 接入 `eslint-plugin-jsx-a11y`，修复 error 级问题。
- 对设计页、结果页、模板库增加 axe 冒烟检查和键盘路径测试。
- 新代码统一使用 `t()`；按触达范围迁移内联中英文三元。
- 设计页增加示例序列入口，明确演示资源不是完整生物基因组。
- 增加当前候选、证据缺失、失败/取消/未检测状态的可见性回归。

验收：

- 设计、结果、模板库三条主路径键盘可达，焦点可恢复，状态不只依赖颜色。
- 390×844、1366×768、200% 缩放、中英文、浅色/深色主题完成截图和操作记录。
- 视觉改动与功能改动分开提交，避免与后端性能重构混合。

### Batch 3：Bundle 与浏览器性能

改动：

- 新增 `scripts/check-frontend-budget.mjs`，记录 gzip 文件集合、基线 commit、构建工具版本。
- 施工包采用相对基线的 15 KiB 增量门禁；累计总量作为报告指标，除非另行批准绝对上限。
- 使用 `web-perf` 方法记录首屏 LCP/INP/FCP、长任务、网络请求和候选切换 P95。
- 继续验证大注释窗口的 query key、AbortSignal、DOM 数量和按需加载。

验收：

- 人为增大 vendor chunk 时 CI 能失败。
- 性能报告包含样本数、P50/P95、机器/浏览器/数据指纹；不能用单次最快值。
- 所有未测项明确写为 `未验证`，不写成通过。

### Batch 4：科学证据闭环

改动：

- 决定 indel/gapped 走“补 BLAST/判据”还是“显式不支持”。
- 构建有许可和版本记录的 B2 数据集，单独测试 `tests/benchmark/test_b2_public.py`。
- 在固定资源条件下执行 hg38 或等价规模内存门禁。
- 更新 `remaining-gaps.md` 和发布说明，保留 `not_screened` 语义。

验收：

- 每个样例都有独立 ground truth，不能由被测函数生成 expected。
- 工具不可用、证据截断、未检测和失败分别记录。
- 不修改设计评分常数来迎合基准结果。

### Batch 5：长期增量重构

- 按功能触达拆分 `design_service`、`genome_service`、`executor` 和大型 React 页面。
- 引入覆盖率报告和棘轮阈值。
- 评估平台数据目录、`primer --version`、`--data-dir`、`doctor`。
- 依赖管理在明确锁定策略后再统一迁移。

---

## 8. 验收命令

### 后端

```bash
python -m pytest tests/ -q
python -m ruff check primer3/web        # Batch 1A 起
python -m ruff check tests              # Batch 1B 起
```

涉及原生扩展或真实工具时，先执行：

```bash
make -C primer3/src/libprimer3 clean all
python setup.py build_ext --inplace
python -c 'import primer3.p3helpers, primer3.thermoanalysis'
```

### 前端

```bash
cd frontend
npm ci
npm run lint
npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true
npm run build
cd ..
node scripts/sync-web-assets.mjs
git diff --exit-code -- primer3/web_assets
```

### 发布

```bash
bash scripts/release-gate.sh
```

正式 CI 不使用未锁版本的临时 `uvx ruff` 作为唯一质量依据；本地可用它做探索性扫描。

---

## 9. 未验证事项与风险

| 项 | 当前原因 | 处理 |
|---|---|---|
| 后端全量测试 | 当前环境缺 FastAPI、pydantic-settings、pytest，原生扩展未编译 | Batch -1 建立隔离环境后运行 |
| 前端测试/构建 | `node_modules` 未安装 | `npm ci` 后运行 |
| 浏览器/a11y/响应式 | 当前无浏览器和 DevTools MCP | Batch 2/3 记录截图和 trace |
| Bowtie/BLAST | 当前未安装或未配置 | 使用 CI 固定版本；不可用时显式记录 skip/unavailable |
| Bundle 当前大小 | 本次未重新构建；引用的是历史验证记录 | Batch 3 以当前 HEAD 重新测量 |
| hg38 内存 | 资源、硬件和数据条件未固定 | Batch 4 测量或发布限制 |

安全边界保持不变：应用是本地优先、单用户、默认回环监听；不在本计划中增加未认证的公网部署支持，也不把浏览器取消等同于服务端任务取消。

---

## 10. 实施前只需确认的决策

1. Docker 是否维持“容器内固定 8000、宿主端口由 Compose 映射”的策略。
2. core/cache 环境变量采用哪个规范名，以及是否兼容历史错误名。
3. Bundle 预算采用“施工包增量门禁 + 累计总量报告”是否可接受。
4. indel/gapped 是补充能力，还是正式声明不支持。

除以上四项外，Batch -1 和 Batch 0 的实施路径已经足够明确，不再增加开放式设计问题。
