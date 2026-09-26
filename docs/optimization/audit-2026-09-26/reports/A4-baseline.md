# A4 — 消融 / 基线证据报告

日期：2026-09-26
状态：完成（本轮基线实测）
基线提交：`e2032503173b0fd280735589cc1dd508c9f8b402`（main）
机器：Linux HPC20D509 7.0.0-34-generic x86_64（共享/容器化环境，线程与进程数受 cgroup 限制）

## 1. 环境

| 工具 | 版本 |
|------|------|
| Python | 3.14.6（`.venv/bin/python`） |
| pytest | 9.1.1 |
| ruff | 0.16.9 |
| node | v24.19.0 |
| npm | 12.0.2（`npm -v` 会打印一条 `config prefix cannot be changed from project config` 告警，源于仓库根 `.npmrc` 的 `prefix=…` 项，不影响 npm 正常工作） |

数据目录隔离：后端测试前执行 `export PRIMER_DATA_DIR=$(mktemp -d)`，本轮实际使用 `/tmp/tmp.qNgzukxUUl`。

cgroup 限制（环境根因，见 §3）：`/sys/fs/cgroup/user.slice/user-1001.slice/pids.max = 1024`，运行期间 `pids.current` 在 866–872 波动，接近上限。

## 2. 各门禁 命令 / 退出码 / 结果摘要

| 门禁 | 命令 | 退出码 | 结果 |
|------|------|--------|------|
| 后端测试 | `PRIMER_DATA_DIR=$(mktemp -d) .venv/bin/python -m pytest tests/ -q` | **1** | `3 failed, 625 passed, 34 deselected, 1 warning`（99.06s，3 例均为环境线程创建失败，见 §3.1） |
| 后端 lint | `.venv/bin/python -m ruff check primer3 tests` | **0** | `All checks passed!` |
| 前端 lint | `cd frontend && npm run lint` | **0** | eslint 无告警输出 |
| 前端测试 | `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **0** | `Test Files 28 passed (28)`、`Tests 201 passed (201)`（6.23s，0 skipped） |
| 前端构建 | `npm run build` | **1** | esbuild Go 运行时崩溃（环境线程数耗尽，见 §3.2）→ 默认环境**未验证**；设 `GOMAXPROCS=4` 后退出码 **0** |

## 3. 失败清单

### 3.1 后端 pytest（3 failed，全部为环境原因）

三个用例均因子进程/独立进程内 `import numpy`（经 `pandas` 传递性导入）时 OpenBLAS 尝试创建 64 个线程，撞上 cgroup `pids.max=1024` 上限而 `pthread_create … Resource temporarily unavailable`，随后 `KeyboardInterrupt`/返回码 -2。均**非代码断言失败**：

1. `tests/test_bowtie_service.py::test_bowtie_index_directory_lock_serializes_separate_processes`
2. `tests/test_bowtie_service.py::test_bowtie_build_serializes_concurrent_processes`
3. `tests/test_config_contract.py::TestModuleEntryPoint::test_python_m_primer3_web_help`

原文（节选，三个用例同型）：

```
E           OpenBLAS blas_thread_init: pthread_create failed for thread 61 of 64: Resource temporarily unavailable
E           OpenBLAS blas_thread_init: ensure that your address space and process count limits are big enough (ulimit -a)
E           OpenBLAS blas_thread_init: RLIMIT_NPROC 3807322 current, 3807322 max
E             File ".../numpy/_core/multiarray.py", line 11, in <module>
E             KeyboardInterrupt
E           assert -2 == 0
```

（注：`ulimit -u` 显示 3807322，但 OpenBLAS/esbuild 仍在 31~64 线程处 `Resource temporarily unavailable`，表明实际受 cgroup pids 上限（1024）约束，而非 `ulimit` 显示值。）

**环境归因验证**：将同一 3 个用例以 `OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2` 重跑，结果 `3 passed in 3.12s`（退出码 0）。证明失败源自环境线程上限，非代码回归。

### 3.2 前端构建（默认环境 2 次失败 → 未验证；降并发后通过）

`npm run build` → vite/esbuild 的 Go 运行时崩溃：

```
runtime: failed to create new OS thread (have 41 already; errno=11)
runtime: may need to increase max user processes (ulimit -u)
fatal error: newosproc
...
[vite:define] The service was stopped
```

复跑一次同样失败。根因同为环境线程创建失败（errno=11 / EAGAIN，撞 cgroup pids 上限），非源码问题。

**环境归因验证**：设 `GOMAXPROCS=4 npm run build` 后退出码 **0**，`✓ built in 3.33s`。证明构建逻辑正常，仅默认并发线程数超出环境上限。**该门禁在默认环境判为未验证，不冒充通过。**

## 4. 跳过 / 禁用测试清单及掩盖风险

### 4.1 被 deselect 的 34 个 legacy 测试

- 位置：`tests/test_web.py` 全文件（模块级 `pytestmark = pytest.mark.legacy`，共 34 个 `def test_`）。
- 机制：`pyproject.toml` 中 `addopts = "-m 'not legacy'"`。
- 内容：旧 v1 HTTP 兼容契约（根页面/静态资源/presets、engine、operations、design、analyze、thermo、specificity、sequence、batch/export 等端点）。
- 风险：这批「归档的 v1 表面」默认不再被 CI 执行；若仍有旧路由被引用或回归，不会被默认门禁捕获。若需校验，按文件头注释用 `pytest -m legacy -o addopts='' tests/test_web.py` 单独跑。

### 4.2 条件跳过（skipif，本轮均未触发 → 0 skipped）

| 位置 | 条件 | 本轮状态 | 掩盖风险 |
|------|------|----------|----------|
| `test_gapped_evidence.py:88,125` | `PRIMER_DG_CRITERION=0` 时跳过 | 未触发（默认 `"1"`） | 若部署设 `PRIMER_DG_CRITERION=0`，3′ 延伸（extension）证据断言被静默跳过 |
| `benchmark/test_b1_gapped_blast.py:62` | 同上 | 未触发 | 同上（gapped BLAST 延伸证据） |
| `test_maintenance.py:100,115` | `os.name == "nt"` | 未触发（Linux） | 仅 Windows 生效；POSIX 权限位测试在 Linux 正常运行 |
| `test_bowtie_service.py:374` | `os.name == "nt"` | 未触发 | 仅 Windows 生效 |
| `test_fasta_indexer.py:82` | `shutil.which("samtools") is None` | 未触发（samtools 存在） | 若环境无 samtools，FASTA 索引相关断言被跳过 |

另：`tests/benchmark/`（15 个用例，标记 `benchmark`，未被 deselect）本轮全部在默认 run 中执行并通过；其中 `blast_engine`/`benchmark_engine` fixture 在引擎不可用时会 `pytest.skip("engine=unavailable")`，本轮 BLAST+/bowtie 可用，未触发跳过。

### 4.3 其他

- 未发现 `@pytest.mark.xfail`、注释掉的 `def test_`、`disabled` 标记。
- 无 `@pytest.mark.skip`（无条件跳过）实例。
- 前端无 `.skip`/`.todo`/`.only` 实例。

## 5. 无测试覆盖的模块清单

### 5.1 后端 `primer3/web/services/*`（15 个服务 + 1 工作流）

| 模块 | 是否有测试文件引用 | 说明 |
|------|--------------------|------|
| `job_service.py` | **否（0）** | `JobService` 被 `services/__init__.py` 导出，但 API 层直接使用 `JobRepository`（`api/v1/jobs.py`、`api/v1/batch.py`），`JobService` 实际未被接线 → 无直接测试且近似死代码 |
| `local_data_service.py` | **否（0）** | `catalog_local_data()` 被 `api/v1/local_data.py` 路由使用，但无任何测试文件覆盖其发现/归类逻辑（仅 settings 的 `local_data_dir` 配置有测试） |
| `batch_service.py` | 是（1） | |
| `blast_service.py` | 是（7） | |
| `bowtie_service.py` | 是（5） | |
| `design_service.py` | 是（8） | |
| `design_specificity_workflow.py` | 是（1） | |
| `export_service.py` | 是（5） | |
| `genome_service.py` | 是（6） | |
| `methylation_service.py` | 是（1） | |
| `preset_service.py` | 是（1） | |
| `quality_service.py` | 是（2） | |
| `sequence_service.py` | 是（1） | |
| `specificity_service.py` | 是（3） | |
| `thermo_service.py` | 是（2） | |

### 5.2 前端 `frontend/src/features/*`（9 个 feature，逐文件核对）

| 文件 | 状态 |
|------|------|
| `batch/BatchPage.jsx` | 有测试（2） |
| `genome/GenomeWorkspace.jsx` | 有测试（6） |
| `jobs/JobHistoryPage.jsx` | 有测试（5） |
| `jobs/useJobHistory.js` | **无直接测试**（仅页面间接覆盖） |
| `methylation/MethylationDesignPage.jsx` | 有测试（3） |
| `presets/PresetsPage.jsx` | 有测试（1） |
| `primer-design/PrimerDesignPage.jsx` | 有测试（`PrimerDesignPage.test.jsx` + `PrimerDesignPage.a11y.test.jsx`） |
| `primer-design/GenomeContextPanel.jsx` | 有测试（24） |
| `primer-design/geneStructure.js` | 有测试（5） |
| `primer-design/primerViewModel.js` | 有测试 |
| `primer-design/screeningSummary.js` | 有测试 |
| `primer-design/specificityRanking.js` | 有测试 |
| `primer-design/SequencePrepPage.jsx` | **无测试** |
| `results/ResultsPanel.jsx` | 有测试（19） |
| `results/QualityReviewPage.jsx` | **无测试** |
| `results/PrimerPositionMap.jsx` | **无测试** |
| `results/UsagePage.jsx` | **无测试** |
| `specificity/SpecificityPage.jsx` | **无测试**（764 行，仅有 `primer-design/specificityRanking.js` 的工具测试与 App 侧栏路由渲染，非本页直接测试） |
| `thermo/ThermoPage.jsx` | 有测试（1） |

## 6. 结论（哪些是"未完成 / 未验证"）

- **未验证（环境原因，不冒充通过）**：
  1. 后端 3 例失败（`test_bowtie_service.py` 2 例 + `test_config_contract.py::test_python_m_primer3_web_help`）——子进程内 OpenBLAS 创建线程撞 cgroup pids 上限（1024），`OPENBLAS_NUM_THREADS=2` 重跑全部通过；
  2. 前端构建 `npm run build` —— esbuild Go 运行时 `fatal error: newosproc`（errno=11），默认环境两次失败，`GOMAXPROCS=4` 后通过。
  二者根因均为共享/容器化环境的线程/进程数上限。建议在资源受限环境统一加 `OPENBLAS_NUM_THREADS=1`、`GOMAXPROCS` 上限，或提高 cgroup `pids.max` 后重跑。
- **当前基线（可验证部分）**：后端 625 passed / 3 env-failed / 34 deselected；后端 lint 通过；前端 lint 通过；前端测试 201 passed（28 文件全过，0 skipped）。
- **已知缺口（非本轮回归，属覆盖盲区）**：
  - 34 个 legacy 测试（`test_web.py`）默认被 deselect，旧 v1 表面不受 CI 保护；
  - 后端 `job_service.py`（导出但未接线的近似死代码）与 `local_data_service.py`（发现/归类逻辑）无测试；
  - 前端 `specificity/SpecificityPage.jsx`、`results/QualityReviewPage.jsx`、`results/PrimerPositionMap.jsx`、`results/UsagePage.jsx`、`primer-design/SequencePrepPage.jsx`、`jobs/useJobHistory.js` 无直接测试。
- **未完成**：以上覆盖盲区需在后续审计中决定是否补测或标记为有意不测。

原始日志：`logs/pytest.txt`、`logs/ruff.txt`、`logs/frontend-lint.txt`、`logs/frontend-test.txt`、`logs/frontend-build.txt`（默认失败）、`logs/frontend-build-gomaxprocs4.txt`（降并发通过）。
