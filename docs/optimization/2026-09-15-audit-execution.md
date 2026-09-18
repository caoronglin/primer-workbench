# 2026-09-15 审计执行记录（Batch -1 → Batch 3）

> 状态：**已实施，部分验收项待浏览器/硬件环境**。
> 依据：[plan.md](../../plan.md) 与 [current-baseline-2026-09-15.md](current-baseline-2026-09-15.md)。
> 基线提交：`main` @ `43d4958`（工作树在本次施工中包含未提交改动）。

## 1. 环境

- Python 3.14.6（`.venv`，`uv pip install -e ".[dev]"`）
- `primer3_core` 2.6.1（源码构建）、Cython 扩展已编译
- Node v26.8.1 / npm 11.19.0 / Vite 5.4.21 / Vitest 2.1.9
- Ruff 0.16.7（`.venv` 固定版本，正式 CI 不再使用无锁定的 `uvx`）
- 未安装 Bowtie/BLAST/samtools；未运行浏览器与 DevTools MCP

## 2. Batch -1：基线

记录于 [current-baseline-2026-09-15.md](current-baseline-2026-09-15.md)。要点：

- 后端 `pytest tests/ -q`：486 passed, 3 skipped
- 前端：lint 通过；23 文件 / 151 用例；构建成功
- Bundle gzip 总量 **238,056 B**（与历史 v3.7.2 记录一致）
- 依赖漂移实测：`pip install -e ".[dev]"` 解析出 pandas 3.0.5 / pydantic 2.13.5 / uvicorn 0.53.0，与 `requirements.txt` 的 pin 不同

## 3. Batch 0：配置契约与开发入口

### 改动

| 位置 | 内容 |
|---|---|
| `primer3/web/settings.py` | `primer3_core_path` 接受 `PRIMER3_CORE_PATH`（规范）与 `PRIMER_PRIMER3_CORE_PATH`（兼容）；`thermo_cache_size` 接受 `PRIMER_THERMO_CACHE_SIZE`（规范）与 `PRIMER_THERMO_CACHE`（兼容），规范名优先 |
| `primer3/web/__init__.py` | `build_arg_parser` / `parse_cli_args` / `should_open_browser`：CLI 默认值来自 `Settings`，优先级为 `显式参数 > 环境变量/.env > 默认值`；`PRIMER_OPEN_BROWSER` 接入 CLI |
| `primer3/web/__main__.py` | 新增，支持 `python -m primer3.web` |
| `tests/test_config_contract.py` | 新增 17 项测试：环境名/别名/优先级、CLI 端口与浏览器开关、文档覆盖契约、`python -m primer3.web --help` |
| `README.md` / `.env.example` / `docs/operations/development.md` | 补齐 `PRIMER_LOCAL_DATA_ROOT`、`PRIMER_CHUNK_SIZE`、`PRIMER_UPLOAD_TTL_HOURS`、`PRIMER_USE_BINDINGS`、`PRIMER_THERMO_CACHE_SIZE` 等；修正 `PRIMER3_CORE_PATH` 与缓存变量名 |
| `docker-compose.yml` / `Dockerfile` | 明确容器内固定 `:8000`，宿主端口由 Compose 映射控制；移除误导性的 `PRIMER_WEB_PORT` 环境项 |

### 验证

```text
.venv/bin/python -m pytest tests/test_config_contract.py tests/test_settings.py -q   -> 21 passed
端到端 mock uvicorn：PRIMER_WEB_PORT=9123 -> 监听 9123；--port 9999 -> 9999；
PRIMER_OPEN_BROWSER=false -> 不打开浏览器；默认 -> 打开
python -m primer3.web --help -> exit 0
```

Docker 未实测（本机无 Docker）：`Dockerfile`/compose 只做注释与语义修正，未改 CMD。

## 4. Batch 1：文档治理与质量门禁

### 改动

- `primer3/web` 的 27 项 Ruff 全部修复（`--fix` 24 项，人工 3 项：PEP 695 泛型、未用变量）。
- `tests/` 的 176 项修复：自动修复 136 项；人工处理 `_simulatedbindings.py` 类型别名、`checkdatasets.py` 百分号格式化、`full_e2e_http.py` 单行多语句、N802 命名。
- `pyproject.toml` 增加 `per-file-ignores`：vendored primer3-py 保留上游风格；`test_s2_annotation_perf.py`、`save_thermo_values.py` 的 E402；`wrappers.py` 的 N816，均注明理由。
- CI 接入 `python -m ruff check primer3 tests`：GitHub Actions、CNB、`scripts/release-gate.sh`。
- 删除死文件 `frontend/src/primer3-api-params.js`（全仓库无引用）。
- 文档状态修正：phase-2/phase-3、gene-preview、pi-agent contract、implementation-plan、full-stack-accuracy；`remaining-gaps.md` 的 B2 改为“部分覆盖”并更新历史 129 B 口径。
- 新增 `docs/README.md` 文档索引、`AGENTS.md`、`.agents/skills/primer3-workbench/SKILL.md`；修正 contract 中失效的 skill 引用。

### 验证

```text
.venv/bin/python -m ruff check primer3 tests -> All checks passed
.venv/bin/python -m pytest tests/ -q         -> 503 passed, 3 skipped
.venv/bin/python -m pytest tests/test_packaging.py -q -> 19 passed（.cnb.yml 解析仍通过）
```

## 5. Batch 2：a11y 与首次使用（自动化部分）

### 改动

- 接入 `eslint-plugin-jsx-a11y`（flat config，全量规则含测试文件），修复 9 个 error：
  - `card.jsx` 标题显式子节点；`label.jsx` 标注消费者必须传 `htmlFor`
  - `BatchPage` 开关 label 关联 id；`GenomeWorkspace` 重命名输入框保留 autoFocus 并注明理由
  - `PresetsPage` 预设卡改为原生选择按钮 + 独立删除按钮
  - `GenomeContextPanel` 图例 `role=list/listitem` 改为 `role=group`
  - `ResultsPanel` 候选卡改为原生选择按钮，导出菜单打开时聚焦首个菜单项
- 新增 `frontend/src/test-utils/a11y.js` + axe 冒烟：`ResultsPanel`、`GenomeContextPanel`、`GenomeWorkspace` 概览、`PresetsPage`（新增测试文件）。
- 设计页新增“载入示例序列”按钮（`EXAMPLE_SEQUENCE`，GAPDH 片段），并添加常量单元测试。
- `PresetsPage` 内联中英文三元迁移到 `t()`（badge/状态文案 6 处）；i18n 注册表新增 6 个键。

### 验证

```text
cd frontend && npm run lint -> exit 0
npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true -> 25 files / 158 passed
npm run build -> success
```

### 未验证

- 键盘路径（候选切换、详情 Esc、轨道开关）与 390×844 / 200% 缩放 / 双主题截图需要真实浏览器，未执行。
- `UsagePage`、`SpecificityPage`、`SequencePrepPage` 等仍有内联三元，按“新代码用 `t()`、触达时迁移”的策略保留。
- 36 处 `<Label>` 未显式关联控件（共享组件无法推断 id）：已在第二轮补全，见 §10.1。

## 6. Batch 3：Bundle 预算门禁（自动化部分）

### 改动

- 新增 `scripts/check-frontend-budget.mjs`：统计 `frontend/dist` 中 JS/CSS/index.html 的 gzip(-9) 总量，与 `frontend/bundle-baseline.json` 比较。
  - 施工包增量上限 15 KiB；支持可选绝对上限；`--update` 才允许重定基线；`--report` 只报告。
- `frontend/bundle-baseline.json`：基线 **242,672 B**（29 文件），记录 commit、工具版本、逐文件大小。
- CI 接入：GitHub `frontend` job、CNB 前端门禁、`release-gate.sh`。
- 负向验证：把基线人为调低 20,000 B 时门禁 exit 1，恢复后通过。

### 验证

```text
node scripts/check-frontend-budget.mjs -> Bundle budget OK（+0 B）
node scripts/check-frontend-budget.mjs（基线 -20000）-> exit 1
node scripts/sync-web-assets.mjs 两次 -> web_assets 哈希一致（构建/同步确定性）
```

### 未验证

- LCP/INP/长任务等浏览器性能基线需要 chrome-devtools MCP，未执行。
- 相对历史 v3.6.0 的累计增量未重算；当前只维护“施工包增量 + 绝对总量”。

## 7. Batch 4：科学证据闭环（未执行，需决策）

| 项 | 状态 | 需要的输入 |
|---|---|---|
| indel/gapped 判据 | 未决策，仍为 `not_screened` | 选择“补 BLAST/判据”还是“显式声明不支持” |
| B2 公开数据集 | 未建设 | 数据集来源、许可、版本与 ground truth |
| hg38 内存门禁 | 未执行 | 固定硬件、数据版本与磁盘条件 |
| 依赖锁定策略 | 未决策 | 是否提交 `uv.lock` 或统一开发/容器版本 |

## 8. 回退单位

- Batch 0：`primer3/web/settings.py`、`__init__.py`、`__main__.py`、`tests/test_config_contract.py` 与对应文档，可逐文件 revert。
- Batch 1：Ruff 修复与 CI 步骤按文件 revert；删除的死文件可用 `git checkout -- frontend/src/primer3-api-params.js` 恢复。
- Batch 2：前端组件与测试、`eslint.config.js`、i18n 键、示例序列按钮按文件 revert；`bundle-baseline.json` 与 `web_assets` 需一起 revert（否则预算门禁会失败）。
- Batch 3：`scripts/check-frontend-budget.mjs`、`bundle-baseline.json` 与三处 CI 步骤。

## 9. 遗留事项入口

- 未验证的浏览器/a11y/性能项与 Batch 4 决策继续登记在 [plan.md](../../plan.md)。
- 新一轮施工前先跑 Batch -1 的基线命令，确认没有回归。

## 10. 第二轮推进（2026-09-15 同日）

第一轮记录后继续完成 plan 中不依赖浏览器/外部数据的剩余项。

### 10.1 a11y 标签关联补全

- `NumberRangeInput`：每个数字输入获得 `aria-label`（Min/Opt/Max），新增 `labelId` 以 `role="group" + aria-labelledby` 暴露字段名。
- `FormField`：新增 `labelId` 支持（与 `htmlFor` 二选一）。
- 控件关联：
  - `BatchPage`：4 个 Select、7 个 Input、4 组范围输入；隐藏文件输入补 `aria-label`。
  - `QualityReviewPage`：21 个字段（Textarea/Input/Select）全部 `htmlFor` + `id`。
  - `MethylationDesignPage`：22 个字段与 2 个 Switch 关联。
  - `PrimerDesignPage`：序列、numReturn、任务/类型、4 组范围、终端 GC、自动优化、边界保护、区间输入、结果解释、特异性开关与 4 个筛选阈值、坐标上游/下游；坐标模式 Switch 与顶部隐藏文件输入补 `aria-label`。
- 新增 axe 冒烟：`BatchPage`、`MethylationDesignPage`、`PrimerDesignPage`（新建 `PrimerDesignPage.a11y.test.jsx`，mock 查询 hooks + QueryClientProvider）。

### 10.2 依赖双源校验

新增 `tests/test_dependency_contract.py`（4 项）：

- `pyproject.toml` 的运行时依赖必须在 `requirements.txt` 中有 `==` pin；
- 每个 pin 必须满足声明范围；
- `requirements.txt` 不得包含未声明包（允许 dev 依赖如 pyyaml）；
- 声明中出现环境 marker 时显式失败，提示扩展测试而不是静默跳过。

### 10.3 版本单一来源

- 新增 `primer3/web/_version.py`：优先 `importlib.metadata.version("primer-web")`，冻结/源码场景回退到 `FALLBACK_VERSION`。
- 后端 `app.py`（FastAPI version、启动日志、SPA 回退响应）、`engine.py`、CLI 启动打印不再硬编码版本。
- 前端由 Vite `define` 注入 `__APP_VERSION__`（来自 `frontend/package.json`），`App.jsx`、`Sidebar.jsx`、`Header.jsx` 的运行时版本串改用该常量。
- 新增 `scripts/check-version-sync.py`：校验 pyproject / package.json / `_version.py` / Dockerfile LABEL / compose image 一致，并要求 README 与 SECURITY 的 `vX.Y.Z` 为当前版本。
- CI 接入：GitHub backend job、CNB 后端门禁、`release-gate.sh`；新增 `tests/test_version_sync.py`。

### 10.4 验证结果（第二轮）

```text
.venv/bin/python -m pytest tests/ -q            -> 509 passed, 3 skipped
.venv/bin/python -m ruff check primer3 tests    -> All checks passed
python scripts/check-version-sync.py            -> Version sources are in sync
cd frontend && npm run lint                     -> exit 0
npm run test:run                                -> 26 files / 161 tests passed
npm run build + budget                          -> 243,630 B, +0 B vs baseline
sync-web-assets 两次                             -> 哈希一致
```

### 10.5 仍未完成

- 浏览器键盘/缩放/主题验收、`web-perf` 指标、hg38 内存测量（无环境）。
- `UsagePage`、`SpecificityPage`、`SequencePrepPage`、`ThermoPage` 等内联文案尚未全量迁移到 `t()`；策略为“新代码用 `t()`、触达时迁移”。
- `primer3/web/data/primer3_params.json` 的 `registry_version` 仍独立，未纳入版本校验（按计划视为参数注册表版本）。
- Batch 4 四项决策待项目所有者确认。
