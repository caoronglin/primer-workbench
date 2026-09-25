# 2026-09-25 工作区复核与补验证记录（第二轮 §10）

> 日期：2026-09-25
> 状态：**已执行**。输入固定、环境恢复、门禁、真实引擎基准、浏览器验收、进程内边界检查均已完成；
> 修复 1 项产品缺陷（设计区域序列化）。Docker 容器、真实浏览器跨源、429 实压、长驻进程清理仍未验证。
> 基线提交：`main` @ `c48cca0`（复核开始时 HEAD）。本节不改写 §11（上传/索引/可读性）的既有结论。
> 相关：[plan.md §10](../../plan.md)、[2026-09-24 BLAST-only 计分](2026-09-24-blast-only-specificity-scoring.md)

## 1. 输入固定（§10.2 步骤 1）

- `git rev-parse HEAD` = `c48cca0b7ba4fcfb08c0255629692af15b970cb4`（分支 `main`）。
- 复核开始时 `git status --porcelain`：` M docs/README.md`、` M plan.md`、
  ` M tests/test_design_api_specificity.py`、` M tests/test_design_p0_validation.py`、`?? crates/`。
- 上述 4 个文件的工作区补丁与未跟踪 `crates/` 内容已快照保存（`/tmp/primer-verify-input/`：
  `workspace.patch`、`git-status.txt`、`head.txt`、`crates-snapshot/`）。
- 隔离检出：`git clone` HEAD 至 `/tmp/primer-verify`（tmpfs），应用补丁并复制 `crates/`；
  `diff -r` 确认 4 个目标文件与 `crates/` 内容与工作区一致（输出 `CONTENT-IDENTICAL`）。
- §10.1 所述「12 个脚本 `100755 → 100644`」在当前 ext4 挂载上**未复现**：`core.fileMode=true`，
  脚本模式与索引一致（`git status` 无模式差异），未做任何改动。

## 2. 环境恢复与工具版本（§10.2 步骤 2）

隔离检出内执行（命令与退出码）：

| 步骤 | 命令 | 结果 |
|---|---|---|
| venv | `uv venv .venv --python 3.14`（uv 0.11.33） | exit 0，CPython 3.14.6 |
| 依赖 | `uv pip install -e ".[dev]" --python .venv/bin/python` | exit 0 |
| 原生库 | `make -C primer3/src/libprimer3 clean all` | exit 0 |
| 扩展 | `.venv/bin/python setup.py build_ext --inplace` | exit 0 |
| 导入 | `import primer3.p3helpers, primer3.thermoanalysis` | OK，primer3-py 2.3.0 |

- 引擎：Bowtie 1.3.1（`bin/bowtie` 暂存 payload，`PRIMER_BOWTIE_BIN/PRIMER_BOWTIE_BUILD` 显式指定，
  source=`configured`，与 CI  provisioning 一致）；BLAST+ 2.17.0+（自
  `bin/blast/ncbi-blast-2.17.0+-x64-linux.tar (1).gz` 解出，`PRIMER_BLAST_BIN` 指定）；
  samtools 1.24（PATH）。
- Node v24.19.0 / npm 11；Playwright + Chromium（headless）用于浏览器验收。
- 工作区 `.venv`（会话开始时为指向不存在路径的悬空符号链接）已按 AGENTS.md 重建：
  `.venv/bin/python -c "import primer3.p3helpers, primer3.thermoanalysis, fastapi"` → OK。
  扩展沿用工作区已编译的 `*.so`（Python 源改动不触发重编）。

## 3. 门禁结果

### 3.1 隔离检出（= 复核开始时的源码/测试状态 + 本记录 §4 修复）

| 门禁 | 命令 | 结果 |
|---|---|---|
| 定向测试 | `pytest tests/test_design_api_specificity.py tests/test_design_p0_validation.py -q` | 14 passed |
| 全量后端 | `PRIMER_REQUIRE_B1_ENGINE=1 PRIMER_REQUIRE_BLAST_ENGINE=1 pytest tests/ -q` | **600 passed, 0 skipped**（原先 3 个 engine-unavailable skip 全部真实运行） |
| B1 基准 | `pytest tests/benchmark/ -q` | 15 passed（真实 Bowtie 1.3.1 + BLAST+ 2.17.0+） |
| Ruff | `ruff check primer3 tests` | All checks passed |
| 版本一致 | `scripts/check-version-sync.py` | in sync（3.7.2） |
| 前端 lint | `npm run lint` | exit 0 |
| 前端测试 | `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | 28 files / 186 tests passed |
| 前端构建 | `npm run build` | exit 0（2.52s） |
| 预算 | `node scripts/check-frontend-budget.mjs --report` | 245297 B gzip，+454 B（上限 15360 B） |
| 资源同步 | `node scripts/sync-web-assets.mjs` + 逐文件 SHA-256 | 32/32 一致，`git diff --exit-code` 无差异 |

### 3.2 工作区合并状态（含并行会话改动 + 本记录修复）

复核期间（约 14:01 起）另一会话在工作区并行实施了上传/索引/可读性优化（plan.md §11）。
其未提交改动被完整保留；在其之上端口本记录 §4 的修复后：

| 门禁 | 结果 |
|---|---|
| `pytest tests/ -q`（工作区，`.venv` 重建后） | **606 passed, 34 deselected**（`legacy` 标记由 `pyproject.toml` addopts 排除） |
| `pytest tests/benchmark/ -q` | 15 passed（bundled Bowtie 1.3.1） |
| `ruff check primer3 tests` | All checks passed |
| 前端 lint / 187 tests / build / budget / sync | 全部通过；`frontend/dist` 与 `primer3/web_assets` 32/32 SHA-256 一致 |

`2026-09-24-blast-only-specificity-scoring.md` 中「静态检查完成；测试未执行」的两份测试
（`test_design_api_specificity.py`、`test_design_p0_validation.py`）本轮已在隔离检出与工作区
实际运行通过（14 + 8 passed）。

## 4. 发现并修复的产品缺陷：设计区域序列化（§10.3 流程）

**现象**：设计页填写「排除区域」后提交，返回 `No primers found`，原始错误被掩埋
（`raw.error = "Illegal SEQUENCE_EXCLUDED_REGION value: 250; ..."`）。

**最小复现**（primer3-py 2.3.0 绑定层）：

```python
primer3.bindings.design_primers(
    {"SEQUENCE_ID": "x", "SEQUENCE_TEMPLATE": seq, "SEQUENCE_EXCLUDED_REGION": [250, 200]}, global_args
)  # -> Illegal SEQUENCE_EXCLUDED_REGION value: 250; Illegal ... 200
```

**根因**（`primer3/argdefaults.py` 的 `TAGS_APPEND = {'SEQUENCE_EXCLUDED_REGION'}`）：
`format_boulder_io` 对 append 标签按外层列表逐项发射 `SEQUENCE_EXCLUDED_REGION=<subvalue>`；
扁平 `[start, length]` 被拆成两个单值标签，libprimer3 拒绝。嵌套 `[[start, length], ...]` 才被接受
（实测：excluded 单/多、target 单/多 嵌套均通过；`SEQUENCE_INCLUDED_REGION` 每条记录仅接受一个区间，
多区间在绑定层无法表达）。

**修复**（服务层，未触及任何科学判据/Tm/3′/评分常数）：

- `primer3/web/services/design_service.py`：新增 `_region_pairs()` 归一化；
  excluded/target 以嵌套区间对下发；多个 `included_regions` 快速失败（`ValidationError`），
  不再让引擎错误伪装成「未找到引物」。
- `tests/test_design_region_serialization.py`（新增 7 项）：修复前 5 failed / 2 passed，修复后 7 passed。

**回滚单元**：上述两个文件；`git checkout -- primer3/web/services/design_service.py`  +
删除测试文件即恢复修复前行为（浏览器「排除区域」流程随之回到缺陷状态）。

## 5. 浏览器验收（真实 Chromium + uvicorn + 真实引擎）

脚本：上传/索引 → 带排除区域的设计 → Bowtie/BLAST 特异性 → 失败任务 → 刷新持久化。
记录：`/tmp/primer-verify-input/browser-acceptance-record.json`，截图 `shot-01..08/09*.png`。

| 状态 | 证据 |
|---|---|
| 无基因组 | 特异性页基因组下拉仅占位符；`/api/v1/genomes` 返回 0 条 |
| 上传+索引 | UI 上传 `synthetic_10kb.fa` → 索引完成（24 序列 / 15,420 bp / samtools fai） |
| 排除区域端到端 | 请求体携带 `excluded_regions=[{start:250,length:200}]`；3 对引物无一落入 [250,450)；`validation_statuses=["not_screened"]`（随机模板无基因组证据，未谎报通过） |
| 设计后静默筛查 | `specificity_check` 后台任务 completed |
| 特异性（Bowtie+BLAST） | 双下拉均绑定基因组；「Bowtie 评分结果」「NCBI BLAST+ 结果」卡片渲染；BLAST 报告含 `gapped/gap_openings/binding_basis` 证据字段；无有效扩增子时标记「潜在非特异」而非通过 |
| 局部检查 | 重复结合位点模板 → 多站点告警（非 pass） |
| 失败 | poly-N 基因组使 `bowtie-build` 中止 → 任务 `failed`，错误信息可见 |
| 排队 | 并发提交 6 个特异性任务时 `/api/v1/jobs/queue` 观测到 `queued=1, running=1`（瞬时，与作业耗时相关） |
| 刷新持久化 | reload + 任务历史页：全部任务（含 failed）按 owner 留存 |
| 工具不可用 | 无引擎实例：页面显示 Bowtie/BLAST「不可用」，状态 API `available=false`；带基因组的设计 `blast_status=unavailable` 且全部引物 `not_screened` |

## 6. 进程内边界检查（TestClient，当前代码）

记录：`/tmp/primer-verify-input/inprocess-checks-record.json`。

| 项 | 结果 |
|---|---|
| CORS 默认名单 | `["http://localhost:5173", "http://127.0.0.1:5173"]`（3080 已不在默认名单） |
| 任意 Origin 反射 | `Origin: https://evil.example` → 无 `access-control-allow-origin` |
| 允许 Origin | `http://localhost:5173` 正常回写 + `allow-credentials: true` |
| 413 + CORS | 4 KiB 超限请求（上限 1 KiB）→ `413`，携带 ACAO、credentials、`x-request-id` |
| SSE | 真实索引任务的 `/jobs/{id}/events`：`200 text/event-stream`，23 个事件，收到 `event: completed` |
| 保留策略 | 超 TTL 的 `tmp/` 残留目录被清除，新目录保留 |
| 窗口缓存上限 | `PRIMER_BOWTIE_WINDOW_CACHE_LIMIT=2` 时保留最新 2 项、淘汰旧项 |

## 7. 环境性抖动（非产品问题，如实记录）

- `tests/test_bowtie_service.py::test_bowtie_build_serializes_concurrent_processes` 在一次全量运行中
  failed：子进程内 `OpenBLAS blas_thread_init: pthread_create failed`（user.slice `pids.max=1024`
  接近打满）。卸载后单独/模块内复跑均通过，无代码改动。
- 同一 pid 上限曾导致 Chromium 启动失败（`pthread_create: 资源暂时不可用`）；以
  `--single-process --no-zygote` 降低进程 footprint 并在余量恢复后完成全部浏览器验收。

## 8. 仍未验证项（不得当作发布通过）

| 项 | 原因 |
|---|---|
| Docker Compose smoke（`docker compose config`、read_only+tmpfs、`--limit-concurrency`） | 本机无 `docker` 命令；文件级契约由 `tests/test_deployment_hardening.py` 覆盖（本轮通过） |
| 真实浏览器跨源 CORS/SSE | 仅 TestClient + 同源浏览器验证 |
| 429 实压 | 仅单测与队列指标；未做饱和压测 |
| 长驻进程周期清理 | 单次清扫已验证；未观察数小时级 lifespan 循环 |
| hg38 内存门禁 / B2 公开数据集 / 湿实验真值 | 所有者决策不做/不可用（沿用 §7） |

## 9. `crates/primer-tauri` 处置（§10.2 步骤 6）

未跟踪的 `crates/primer-tauri/` 只有弃用占位 crate（`Cargo.toml` 自述 "Deprecated placeholder;
desktop computation uses loopback HTTP only"，`lib.rs` 仅文档注释，无科学计算调用者）。
按 plan 判定为**临时文件，不纳入版本控制与发布输入**：已整体移至隔离区
（`/tmp/primer-verify-input/crates-snapshot/`，内容与快照一致），仓库内不再保留；
`docs/project-architecture.md`「Rust 代码无残留」保持成立，无需修改。空的 `src-tauri/` 目录
（git 不跟踪空目录）一并移出。`CHANGELOG.md` 的历史删除记录保留不动。

## 10. 回滚单元汇总

| 单元 | 内容 |
|---|---|
| 修复1 | `primer3/web/services/design_service.py` + `tests/test_design_region_serialization.py` |
| 环境 | 工作区 `.venv` 重建（gitignored，不影响版本控制内容） |
| 清理 | 见提交说明中的隔离/删除清单（全部为 gitignore 或未跟踪文件） |
