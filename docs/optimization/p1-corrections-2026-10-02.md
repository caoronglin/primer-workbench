# P1 缺陷修复与配置契约收口（2026-10-02）

- **日期**：2026-10-02
- **状态**：已实施并有验证记录；§4 列出的待办项未实施
- **基线提交**：`4d18630`（`main`；工作树在本轮之前已有 186 个修改/未跟踪文件，本轮改动叠加其上，未回退任何既有改动）
- **性质**：正确性与部署可用性修复。**未改动任何科学判据**——Tm 模型、3′ 规则、评分常数、默认参数与坐标换算函数均未触碰。

---

## 1. 本轮修复

### P1-1 本地特异性筛查的 `sequence` 别名绕过长度上限

- **文件/符号**：`primer3/web/api/v1/specificity.py`，单引物分支的模板读取
- **问题**：`check_local_single` 直接从请求体读 `sequence` 别名，绕过 `template_seq` 上的 `max_length` 校验。实测同一端点：`template_seq` 传 10 MB → 422（0.1 s），改用 `sequence` 传 10 MB → 200（103.8 s）。
- **修复**：两个入口统一走 `enforce_text_length`。
- **测试**：`tests/test_request_bounds.py::TestLocalSpecificityTemplateAliasIsBounded`（6 条，新增）
- **回滚单元**：单文件 + 单测试文件

### P1-2 批量设计的元素值类型未校验导致整批作业崩溃

- **文件/符号**：`primer3/web/api/v1/batch.py`（`_member_type_error` / `_batch_text_member` / `_batch_product_bound`）、`primer3/web/services/batch_service.py`（新增模块级 `_cell_is_present`）
- **问题一**：`designs[i]` 的 `name` / `preset_id` / `product_min` / `product_max` 未做值类型校验，`"x"`、`[]`、对象等直接穿过 schema。
- **问题二**：`batch_service` 用 `pd.notna(cell)` 判定单元格是否存在；当单元格是 list/dict/ndarray 时抛 `ValueError: The truth value of an array with more than one element is ambiguous`（实测于 `batch_service.py:151`），整批作业失败而非单行失败。
- **修复**：值类型在入口处按 422 拒绝（`details.field` 精确到 `designs[i].<field>`）；容器型单元格在 service 层按"存在但无标量值"处理。
- **测试**：`tests/test_p1_batch_validation.py`（新增，50 条）
- **回滚单元**：两个源文件 + 一个测试文件

### P1-3 本地模板筛查的命中数恒显示为 0

- **文件/符号**：`frontend/src/features/primer-design/specificityRanking.js`（新增导出 `INCOMPLETE_BLAST_STATUSES`、`hasBlastCounts`、`specificityHitCounts`）、`frontend/src/features/results/ResultsPanel.jsx`
- **问题**：三重。
  1. 组件读 `left_hit_count` / `left_hits`，而本地筛查返回的是 `left_match_count` / `left_sites`，计数永远取不到 → 恒显示 0；
  2. `not_screened` 经 `?? 0` 落成 0，与 AGENTS.md"未筛查证据不得显示为通过"直接冲突；
  3. 上述两个字段名被硬编码在组件里。
- **修复**：计数解析下沉到 `specificityRanking` 的单一函数，同时接受两套字段名；状态不完整、`missing`、`not_screened` 或无计数时返回 `null`（"未筛查"），组件据此显示未筛查而非 0。
- **测试**：`frontend/src/features/results/ResultsPanel.hitCount.review.test.jsx`（新增，5 条）
- **回滚单元**：两个前端源文件 + 一个测试文件

### P1-4 `.env` 中的 `PRIMER_DATA_DIR` 被静默覆盖

- **文件/符号**：`primer3/web/__init__.py`（新增 `_dotenv_data_dir()`，`_resolve_data_dir()` 增加提前返回）
- **问题**：`_resolve_data_dir()` 无条件用推导路径覆盖配置值，`.env` 里显式写的 `PRIMER_DATA_DIR` 不生效且无任何日志。
- **测试**：`tests/test_settings.py::TestDataDirPrecedence`（新增，4 条）
- **回滚单元**：单文件 + 测试文件内一个类

### P1-5 `.env.example` 的空值遮蔽 legacy alias（`PRIMER_BLASTN_BIN=` 压过 `PRIMER_BLAST_BIN`）

- **文件/符号**：`primer3/web/settings.py`（新增 `_AliasAwareSource` 与 `settings_customise_sources`）
- **问题**：pydantic-settings 解析 `AliasChoices` 的规则是"第一个**存在**的名字胜出"，并在进入校验前就丢弃落选名。`.env.example` 把每个可选覆盖项都写成空行（`PRIMER_BLASTN_BIN=`），运维复制该文件后，空的规范名永久压过同文件下一行文档的 legacy 别名，**已配置的二进制路径被丢弃，无报错、无日志**。原有测试之所以通过，是因为它 `monkeypatch.delenv` 掉了规范名，没有复现真实部署形态。
- **修复路径（关键）**：先用 `env_ignore_empty=True` 实现，**全量回归立刻暴露它破坏了 Batch A 的安全契约**——`PRIMER_CORS_ORIGINS=`（关闭跨域）与 `PRIMER_LOCAL_DATA_ROOT=`（未设置）用空值表达真实语义，全局开关会把这道安全门一起拆掉。已回退该方案。改用 `settings_customise_sources` 逐字段处理：包装 env / dotenv 两个 source，当胜出的名字为空白时，让下一个带真实值的名字接替；若所有名字都为空，则删除该键、回落到 `Settings` 默认值。
  - 仅对**声明了 `AliasChoices` 的字段**生效（本轮为 `primer3_core_path`、`blastn_bin`、`thermo_cache_size`），无别名字段行为不变。
  - `init_settings`（显式构造参数）不参与包装，保持"显式调用优先"。
- **测试**：`tests/test_config_contract_empty.py`（新增，10 条，含一条直接读取真实 `.env.example` 的回归守卫）
- **回滚单元**：单文件 + 单测试文件

### P2-1 `serve.sh` 与 systemd unit 硬编码 `--host`，压过 `PRIMER_WEB_HOST`

- **文件/符号**：`scripts/serve.sh`（`HOST` / `PORT` 解析、`cmd_start` 的参数数组）、`scripts/primer-web.service`
- **问题**：AGENTS.md 的优先级契约是"显式 CLI flag > 环境变量 / .env > 默认值"。两个启动入口都无条件传 `--host 0.0.0.0`，而 CLI flag 优先级最高，于是 `.env` 里的 `PRIMER_WEB_HOST` 永远不生效——正好顶掉 `settings.py` 里"无内建认证，故默认 loopback"的安全默认值。
- **修复**：两处都不再无条件传 `--host` / `--port`；只有显式设置过才传，让 `Settings` 的默认值与 `.env` 恢复作用。`serve.sh` 默认值改为与 `Settings` 一致（loopback），并保留 `PRIMER_SERVE_HOST` / `PRIMER_SERVE_PORT` 旧名作为低优先级兼容。
- **行为变更（需知悉）**：`serve.sh` 不再默认监听 `0.0.0.0`。需要局域网/容器访问请显式设 `PRIMER_WEB_HOST=0.0.0.0`。
- **验证**：`bash -n` 通过；参数向量构造在 6 种 host/port 组合下逐一实测（空值 → 只传 `--no-browser`，`0.0.0.0` → 传 `--host 0.0.0.0`）。`systemd-analyze verify` exit 0。
- **未验证**：真实进程启动路径（未在本会话起服务）。
- **回滚单元**：两个脚本文件

### P2-2 systemd unit 在干净克隆上无法启动

- **文件/符号**：`scripts/primer-web.service`
- **问题**：`StandardOutput=append:` 不会创建目录，而 `logs/` 被 `.gitignore` 忽略且未被跟踪，干净克隆下 unit 直接启动失败。
- **修复**：新增 `ExecStartPre=/bin/sh -c 'mkdir -p "%h/code/primer/logs"'`。用 `/bin/sh` 而非 `/bin/mkdir`：本机 `/bin/mkdir` 是指向 coreutils 的符号链接链，在 systemd 的干净 PATH 下不保证可解析。
- **未验证**：干净克隆下的真实 `systemctl --user start`。
- **回滚单元**：单文件

### P2-3 `NumberRangeInput` 输入负数导致槽位整体错位

- **文件/符号**：`frontend/src/shared/components/forms/NumberRangeInput.jsx`（新增模块级 `normaliseSlot`，`emit` 改用它）
- **问题**：值是按位置分槽的 dash 串（`18-20-27`）。`split("-")` 无法区分负号与分隔符：用户在 min 框输入 `-5`，值变为 `-5-20-27`，再次解析得到 `["", "5", "20", "27"]`——min 变空、opt 变 5、max 变 20。**屏幕上看到的参数与提交给 Primer3 的参数不一致**，而这些是 primer size / Tm / GC 界值。
- **关键约束**：该格式**无法**无歧义表达负数——`-20-27` 既可能是"min 为空"（清空 min 框正是这样发出的），也可能是"负 20、27"。
- **修复**：确立"非负"契约（所有消费方本就给 input 设了 `min`，且 Primer3 的 size/Tm/GC 界值不可能为负）：写入时丢弃前导符号，使每个框保持自己的值，任何槽位都不会移动。
- **测试**：`frontend/src/shared/components/forms/NumberRangeInput.negative.review.test.jsx`（新增，8 条；其中 4 条在修复前红、4 条锁定既有契约）
- **回滚单元**：单文件 + 单测试文件

### P2-4 分片上传失败文案承诺了做不到的"重试无需重传"

- **文件/符号**：`frontend/src/shared/lib/i18n.jsx`（`upload.chunkFailed` 英文）、`frontend/src/shared/api/hooks.js`（`defaultChunkFailureMessage`）
- **问题**：英文文案称 "the upload can be retried without transferring them again"。同一次上传**内部**的 bounded retry 确实复用同一 `upload_id` 与 byte range，但 `uploadGenomeInChunks` 每次调用都经 `POST /api/v1/uploads` 申请**新的** `upload_id`，不会续传任何已上传分片。中文文案（"可重新开始上传继续重试"）准确，英文与之矛盾。
- **修复**：两处英文改为如实描述（已上传分片不丢失，但重新开始会从头上传整个文件）。
- **测试**：`frontend/src/shared/api/uploadRetry.review.test.jsx`（断言从"逐字匹配旧文案"改为锁定事实，新增 2 条防回归断言）
- **回滚单元**：两个源文件 + 一个测试文件

---

## 2. 门禁实测

| 门禁 | 命令 | 结果 |
|---|---|---|
| 后端测试 | `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q` | **1269 passed, 1 skipped, 34 deselected**，exit 0（基线 1225 passed，本轮新增 44 条） |
| 后端 lint | `.venv/bin/python -m ruff check primer3 tests` | `All checks passed!`，exit 0 |
| 前端 lint | `npm run lint` | exit 0 |
| 前端测试 | `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **49 files / 360 tests passed**，exit 0（基线 47 files / 347 tests） |
| 前端构建 | `ulimit -u 65535; GOMAXPROCS=4 npm run build` | `✓ built in 2.75s`，exit 0 |
| 资产同步 | `node scripts/sync-web-assets.mjs` | `Synced frontend/dist -> primer3/web_assets (32 assets)`，exit 0；`diff -rq frontend/dist primer3/web_assets` 无输出 |

红→绿证据：每个 P1 修复均先有失败测试。其中 `_cell_is_present` 与 P1-5 的 source 包装各做过一次"临时回退实现"以确认测试确实能捕捉缺陷（P1-5：7 failed / 3 passed → 恢复后 10 passed）。

### 2.1 环境限制（非代码缺陷）

- `tests/test_bowtie_service.py::test_bowtie_build_serializes_concurrent_processes` 在未限制线程时失败：`OpenBLAS blas_thread_init: pthread_create failed for thread 60 of 64`。加 `OPENBLAS_NUM_THREADS=1` 后通过。`tests/conftest.py` 未固定线程环境，**建议**在 conftest 中 pin。
- `npm run build` 在未限制时 esbuild 崩溃：`runtime: failed to create new OS thread (have 60 already; errno=11)`。加 `ulimit -u 65535` + `GOMAXPROCS=4` 后通过。
- `git diff --exit-code -- primer3/web_assets`（AGENTS.md 门禁的最后一条）在工作树本来就脏时无意义——它比对的是 HEAD 而非 `dist`。本轮以 `diff -rq frontend/dist primer3/web_assets` 判定同步一致（34/34 → 现 32/32，均无差异）。
- 已删除残留的 `smoke_uid.tmp`（无 `.gitignore` 规则匹配，属于运行残留）。

---

## 3. 已撤回的判断（复核后不成立，未改动）

- **`SpecificityNote` 的 `data-specificity-note="clear"`**：复核 `ResultsPanel.jsx:377` 后确认该属性表达"无破坏性结论"，非可见文案，也不表示"通过"，未触碰 AGENTS.md 关于未筛查证据的规则。撤回。
- **`PromoterDesignResult` 坐标字段全为 `str | None`**：复核 `schemas/genome.py` 后确认坐标数值字段是 `int`（`PromoterRegionResult`）或 `int | None`（`PromoterCdsResult`），均为正确类型；仅 `coordinate_system` 标量为 `str | None`，而服务端实际取值只有 `"chromosome"` / `"template"`。给它加 `Literal` 的收益低于其在未来新增坐标系时导致 500 的风险。撤回，列为待办。
- **`plan.md` 数字过期**：复核后确认该文件已自带免责说明"§2 的数字只代表 2026-09-16 基线，不代表当前门禁结果"，陈述诚实。撤回。

---

## 4. 待办（未实施）

| 项 | 位置 | 未实施原因 |
|---|---|---|
| `_published_upload` 全库 `meta.json` 扫描 | `primer3/web/api/v1/genome.py:196` | 每次 `complete` 请求遍历全部已发布 genome 并逐个 `json.load`，确为 O(N)。本轮**没有**基线测量，按 AGENTS.md 不以单次运行冒充性能结论；修复需改 storage 层数据结构（加 upload_id 索引），风险与范围超出本轮 |
| `PRIMER_WEB_HOST` 相关的 README / `.env.example` 同步 | 文档 | 本轮未改动默认值文案之外的部署文档 |
| `tests/conftest.py` 固定 BLAS 线程数 | 测试基础设施 | 属测试环境改动，需单独确认是否影响其它用例的并发断言 |
| `coordinate_system` 收紧为 `Literal` | `primer3/web/schemas/genome.py` | 见 §3 的风险说明 |
| P1-5 中 `_raw_values()` 依赖 pydantic-settings 的 dotenv 读取语义 | `primer3/web/settings.py` | 当前实现自行按层读取 dotenv + `os.environ`，不依赖内部属性；已加 `try/except` 兜底。升级 pydantic-settings 时需复核 |

---

## 5. 建议的提交切分

每个 P1 / P2 独立为一个提交，各自可独立回滚：

1. P1-1 `specificity.py` + `test_request_bounds.py`
2. P1-2 `batch.py` + `batch_service.py` + `test_p1_batch_validation.py`
3. P1-3 `specificityRanking.js` + `ResultsPanel.jsx` + `ResultsPanel.hitCount.review.test.jsx`
4. P1-4 `primer3/web/__init__.py` + `test_settings.py`
5. P1-5 `settings.py` + `test_config_contract_empty.py`
6. P2-1 + P2-2 `scripts/serve.sh` + `scripts/primer-web.service`（同一处 CLI 优先级问题，合并）
7. P2-3 `NumberRangeInput.jsx` + 其测试
8. P2-4 `i18n.jsx` + `hooks.js` + `uploadRetry.review.test.jsx`
9. 文档：本文件 + `docs/README.md` 注册
