# A1 后端审计

> 日期：2026-09-26
> 状态：已完成（只读审计，未改任何 `primer3/` 源码）
> 基线提交：`main` @ `e203250`

## 方法与环境

- 范围：`primer3/web/services/*`、`primer3/web/api/v1/*`、`primer3/web/schemas/*`；仅在发现具体问题时下探 `repositories/`、`storage/`、`workers/`。
- 已读 `AGENTS.md`、`plan.md` §7（未验证事项）、`CHANGELOG.md`，规避已上报/已修复项（plan.md §3 的 P1/P2/P3 均已实施并写回状态，不再重复）。
- 静态审查：错误处理缺口、坐标换算、TODO/FIXME/pass 占位、死分支、无界输入、校验缺失、资源泄漏、线程安全、缓存失效。
- 定向证据（带唯一数据目录，规避污染生产数据）：
  - `export PRIMER_DATA_DIR=$(mktemp -d) OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1`
  - `.venv/bin/python -m ruff check primer3 tests` → exit 0（All checks passed）。
  - `.venv/bin/python -m pytest tests/test_design_thermo.py tests/test_design_region_serialization.py -q` → exit 0（15 passed）。
- 工具/环境：Python 3.14.6、pytest、ruff（版本见锁文件）；`OPENBLAS_NUM_THREADS=1` 仅为本机线程上限规避，不影响结论。
- 未改动任何源码；证据命令与退出码见各发现条目。

## 发现清单

### [P2] 单引物设计模式仅对最后一个候选计算错配/质量分数

- 位置: `primer3/web/services/design_service.py:1264`
- 现象/证据: `_primer_results_to_pairs` 的 `pair_count == 0` 分支（`primer_type=left|right|probe` 或单引物 task 触发）在 `for idx in range(single_count)` 循环**外**只执行了一次 `pairs[-1] = _apply_pair_score(pairs[-1], template_sequence)`。`_apply_pair_score` 是唯一写入 `mismatch_count/mismatch_rate/quality_score/left_mismatch_*` 等字段的地方，因此循环内 `_attach_reference_interval` 只作用于坐标，而错配与质量分数只落在最后一个候选上；其余候选经 `_rank_pairs` → `_multi_factor_validation` 时不会补齐这些字段。
- 影响: 单引物模式下 N 个候选中有 N-1 个候选缺少 `mismatch_rate/quality_score/mismatch_count` 等字段，序列化经 `PrimerPair` schema 时静默回落为 0。既让结果展示错误（错配率恒为 0、质量分恒为 0），又污染 `_rank_pairs` 排序——`quality_score` 是排序键之一，缺失者按 0 参与排序。对 `primer_type="pair"` 的正常分支（:1330 在循环内逐对调用）无此问题。
- 建议修复: 把 `pairs[-1] = _apply_pair_score(...)` 移入循环体内（与 `_attach_reference_interval` 并列），或直接在循环内逐对调用 `_apply_pair_score(pairs[-1], template_sequence)`；回归测试覆盖 `primer_type in {"left","right","probe"}` 下每个候选都携带 `quality_score`。
- 证据命令与结果:
  - `.venv/bin/python - <<'EOF' ...`（构造 500 bp 随机模板，`PRIMER_TASK=pick_left_only`，`PRIMER_LEFT_NUM_RETURNED=10`）→ exit 0
  - 输出摘要: `total=10 candidates_missing_quality_score=9 indices=[0, 1, 3, 4, 5, 6, 7, 8, 9]`
  - 已确认（confirmed）。

### [P2] 批量设计缺少单序列长度上限，绕过单设计 1M 上限

- 位置: `primer3/web/services/batch_service.py:144-146`（`raw_seq = str(row[sequence_column])` → `clean_sequence_strict(raw_seq)`），入口 `primer3/web/api/v1/batch.py:91-99 / 116-125`。
- 现象/证据: 单设计端点经 `PrimerDesignRequest.sequence` 的 `max_length=MAX_DESIGN_SEQUENCE_LENGTH`（1,000,000）限长，但批量路径（CSV/TSV/XLSX 文件上传与 JSON `designs`/`text` 粘贴）不经过该 schema，`process_batch` 也不调用 `input_limits.enforce_text_length`。文件分片受 `PRIMER_MAX_PARSE_SIZE`（默认 64 MiB）约束、请求体受 `RequestBodyLimitMiddleware`（`max_upload_size`，默认 4 GiB）约束，但**单条序列**本身无上限，可携带数千万碱基进入 `clean_sequence_strict` + `runner.design_primers`。
- 影响: 与单设计端点不一致的无界输入面；一条超大序列即可使 CPU 密集的 Primer3 设计与热力学计算长时间占满 worker，构成可预期的资源耗尽/慢请求路径（本地单用户场景下为自伤，共享部署下为 DoS 面）。
- 建议修复: 在 `process_batch` 读取 `raw_seq` 后立即 `enforce_text_length(raw_seq, "sequence")`（或对 `designs` 列表逐项限长），与单设计端点对齐 1,000,000 上限；同时可对批内行数加显式上限。
- 证据命令与结果:
  - `grep -n "enforce_text_length\|MAX_DESIGN_SEQUENCE_LENGTH\|MAX_REQUEST_SEQUENCE_LENGTH" primer3/web/api/v1/batch.py primer3/web/services/batch_service.py` → 仅命中 `/quality/analyze` 的 `left_sequence/right_sequence`，批量设计路径无命中；`grep` exit 0。
  - 已确认（confirmed，代码路径）；超大输入的实际内存/耗时未压测 → 待验证。

### [P3] `_rank_pairs` 排序键把 `pair_penalty=0`（最优）当作 `inf`（最差）

- 位置: `primer3/web/services/design_service.py:786`
- 现象/证据: 排序键 `float(pair.get("pair_penalty", float("inf")) or float("inf"))`。当 `pair_penalty` 为 `0.0`（合法且是最优罚分）时，`0.0 or inf` 求值为 `inf`；而 `None` 与缺失同样得 `inf`。于是罚分 0 的候选在同等 tier/分数下被排到罚分 0.05 之后，与"罚分越小越靠前"的意图相反。
- 影响: 仅作为最后一级排序键（前面还有 tier、recommendation/validation/quality 分数），只在前面键完全打平时生效；但语义反转，且与 `_apply_pair_score` 中 `100 - float(pair_penalty or 0)` 的正确处理不一致。属于低概率但确定性的排序错误。
- 建议修复: 改为显式判空，如 `float(pair.get("pair_penalty")) if pair.get("pair_penalty") is not None else float("inf")`，或用 `_as_float(pair.get("pair_penalty"), float("inf"))`。
- 证据命令与结果:
  - `.venv/bin/python -c '...'`（`0.0 -> inf`, `0.05 -> 0.05`, `None -> inf`）→ exit 0
  - 已确认（confirmed）。

### [P3] 全基因组扫描把左右引物截断标志共用成一个 `site_scan_may_be_truncated`

- 位置: `primer3/web/services/specificity_service.py:543-544`（写入 :444/:454/:465 均为 `state["site_scan_may_be_truncated"]`）
- 现象/证据: `genome_check` 中左、右引物扫描分别经 `scan_sites` 独立截断，但只用单个 `state["site_scan_may_be_truncated"]` 记录；报告时 `left_sites_may_be_truncated` 与 `right_sites_may_be_truncated` 都读同一个布尔值（:543-544）。左引物命中超限也会把右引物标成"可能截断"，反之亦然。
- 影响: 截断是 `not_screened`/证据完整性契约的一部分（AGENTS.md：截断证据不得当作通过）。标志被交叉污染会使某侧未被截断的引物被误标为可能截断，轻微放大"未筛查"判定，但不会把截断证据误报为通过——方向偏保守，严重度有限。
- 建议修复: 拆分为 `left_scan_may_be_truncated` / `right_scan_may_be_truncated`，分别由 `scan_sites(left, ...)` 与 `scan_sites(right, ...)` 写入，报告时对应读取。
- 证据命令与结果: 源码审读（`grep -n "site_scan_may_be_truncated\|left_sites_may_be_truncated\|right_sites_may_be_truncated" primer3/web/services/specificity_service.py`，见 :444/:454/:465/:543/:544）；已确认（confirmed，静态）。

### [P3] 本地数据目录枚举先全量 `rglob` 再截断，`MAX_CATALOG_FILES` 未约束内存

- 位置: `primer3/web/services/local_data_service.py:51`
- 现象/证据: `for path in sorted(root.rglob("*"), key=...)` 在应用 `MAX_CATALOG_FILES = 5000` 截断（:52）之前，先把整棵目录树物化为 list 并排序。目录含海量文件时（如挂载盘、大参考数据目录），5000 条上限并不能限制遍历与内存峰值。
- 影响: `POST /api/v1/local-data/catalog` 在超大目录下会产生无界内存峰值与长延迟（本地单用户场景自伤；共享部署下是轻量资源放大面）。plan.md §3 P1-3 已修复的是"空根目录解析为 CWD"与路径越界，未覆盖此处的全量物化。
- 建议修复: 用 `os.scandir` 自底向上惰性遍历 + 边遍历边计数，达到 `MAX_CATALOG_FILES` 即停止；或先分页返回再排序（当前排序依赖全量集合，需权衡）。
- 证据命令与结果: 源码审读（`grep -n "rglob\|sorted\|MAX_CATALOG_FILES" primer3/web/services/local_data_service.py`，见 :11/:51-52）；已确认（confirmed，静态）；真实大目录内存行为 → 待验证。

### [P3] `JobService.event_stream` 为死代码且使用已弃用的 `asyncio.get_event_loop()`

- 位置: `primer3/web/services/job_service.py:57-147`（`get_event_loop` 在 :104/:109）
- 现象/证据: `event_stream` 是 SSE 的第二套实现，但全仓（`primer3/` 与 `tests/`）无任何调用点——`GET /jobs/{id}/events` 实际走 `primer3/web/api/v1/jobs.py` 内联的 `event_generator`。该死方法内部使用 `asyncio.get_event_loop()`（Python 3.12+ 弃用，3.14 中带弃用告警），且与 API 版实现行为不一致（轮询式 vs 队列式）。
- 影响: 无运行时影响（未接线），但作为维护负担会误导后续开发者使用弃用 API；若未来被误接线，在无运行事件循环的上下文会抛 `RuntimeError`。
- 建议修复: 删除 `event_stream` 与仅被其使用的 `_sse_event`（若确认无调用方），或改为复用 API 版生成器；至少用 `asyncio.get_running_loop()` 替换 `get_event_loop()`。
- 证据命令与结果:
  - `grep -rn "event_stream\|get_job_service()" primer3/web tests --include="*.py"` → 仅 `job_service.py` 自身定义，无调用点；exit 0。
  - 已确认（confirmed，静态，死代码）。

### [P1] 自定义 preset 与批量 `global_args` 绕过 Primer3 危险参数黑名单

- 位置: `primer3/web/repositories/preset_repository.py:337`（`create_preset` 原样存 `global_args`）、`:354`（`update_preset`）；合并点 `primer3/web/services/design_service.py:1598`、`primer3/web/services/batch_service.py:88,112,177`；对照黑名单 `primer3/web/schemas/design.py:154-160`。
- 现象/证据: 单设计请求的 `PrimerDesignRequest.validate_constraints` 明确拒绝 `PRIMER_THERMODYNAMIC_PARAMETERS_PATH`、`PRIMER_MISPRIMING_LIBRARY`、`PRIMER_MISHYB_LIBRARY` 及所有 `*_PATH/*_FILE/*_LIBRARY` 键（`design.py:158` 注释写明“会令 Primer3 打开客户端控制的路径”）。但自定义 preset 的 `global_args` 与批量 `params_json.global_args` 不经过该 schema：`create_preset`/`update_preset` 原样持久化，`design()` 与 `process_batch()` 直接 `update()` 进最终 `global_args` 后交给 `BindingsRunner.design_primers`（`primer3/web/primer3_adapter/__init__.py:85` → `_bindings.design_primers`）。同一批危险键经 preset/批量路径可直达 libprimer3，而经请求 schema 路径被 422 拒绝。
- 影响: 校验一致性缺口，绕过为防“Primer3 打开客户端控制路径”而设的黑名单。本地单用户模型下影响有限（用户本可读本机文件），但非回环部署或反向代理暴露时，可通过 `POST /presets` + `/design`（或直接 `/batch/design` 的 `params_json`）让 Primer3 读取任意文件路径作为误配库/热力学参数文件。方向与 plan.md Batch A 的路径注入修复一致，属该修复的遗漏面。
- 建议修复: 把 `denied_raw_args` 校验提取为共享函数，在 `PresetRepository.create_preset/update_preset/import_presets` 与 `BatchService.process_batch`（读 `params["global_args"]` 后）复用；或在 `design()`/`process_batch()` 合并 preset 与 `global_args_in` 后、调用 `runner.design_primers` 前统一复检一次。
- 证据命令与结果:
  - `POST /api/v1/presets {"name":"evil","global_args":{"PRIMER_THERMODYNAMIC_PARAMETERS_PATH":"/tmp/evil-params","PRIMER_MISPRIMING_LIBRARY":"/tmp/evil-lib"}}` → exit 0，HTTP 200（原样接受并存盘）
  - `POST /api/v1/design {"sequence":"ACGT"*20,"global_args":{"PRIMER_MISPRIMING_LIBRARY":"/tmp/x"}}` → exit 0，HTTP 422（同一键被 schema 拒绝，证明不一致）
  - 已确认（confirmed，静态 + TestClient 复现）。

### [P2] `/specificity/local` 本地扫描端点无序列/载荷长度上限

- 位置: `primer3/web/api/v1/specificity.py:47-57`（`LocalSpecificityRequest`/`LocalPairSpecificityRequest`）、路由 `:74-85`；服务 `primer3/web/services/specificity_service.py:141`（`check_local_single`）、`:214`（`local_check`）、`:62`（`_find_binding_sites` 无 limit）。
- 现象/证据: 有界载荷校验 `_validate_specificity_pairs` 只挂在 `BlastSpecificityRequest`/`BowtieSpecificityRequest`/`LegacyGenomeSpecificityRequest` 上（`primer3/web/schemas/specificity.py`），而 `/specificity/local` 用的两个请求模型定义在 `api/v1/specificity.py`：`sequence: str = Field(..., min_length=1)`、`primer_seq`/`template_seq` 无 `max_length`，且路由与 `check_local_single`/`local_check` 均未调用 `enforce_text_length`。plan.md 2026-09-16 P2-3 修复覆盖了 `sequence/*`、`/primer3/run`、`/quality/analyze`、`/api/thermo` 与 legacy 路由，但漏掉了 `/specificity/local`。`_find_binding_sites` 以 `limit=None` 全量遍历 `template × primer`，单引物模式下命中位点无上限累积。
- 影响: 无界输入面 + O(template × pairs × primer) 扫描；`template_seq`/`sequence` 为 4 GiB 上限内的任意长度、`pairs` 内 `left_seq/right_seq` 同样无上限。本地单用户为自伤，共享部署下是可预期的内存/CPU 耗尽路径，与其余 dict 端点已修复的无界输入同源。
- 建议修复: 给两个本地请求模型补 `max_length=MAX_REQUEST_SEQUENCE_LENGTH`（或对 `pairs` 复用 `_BoundedSpecificityPairsModel`），并在 `check_local_single`/`local_check` 入口调用 `enforce_text_length`；对 `_find_binding_sites` 在单引物模式补 `limit` 上限。
- 证据命令与结果:
  - `.venv/bin/python` 直接实例化：`LocalSpecificityRequest(primer_seq="ACGT"*10, template_seq="A"*1_000_001)` 与 `LocalPairSpecificityRequest(sequence="A"*1_000_001, pairs=[{"left_seq":"A"*1_000_001,"right_seq":"ACGT"}])` → exit 0，均通过（超出 `MAX_REQUEST_SEQUENCE_LENGTH=1_000_000`）
  - 已确认（confirmed，schema 级）；真实超大输入的内存/耗时 → 待验证。

### [P3] `/sequence/analyze` 的 `window_size` 与 `/sequence/extract` 的 `start/end` 类型未校验，触发 500

- 位置: `primer3/web/api/v1/sequence.py:23-27`（analyze）、`:43-46`（extract）；`primer3/web/services/sequence_service.py:71`（`if window_size < 1`）、`:76`（`range(0, length, window_size)`）、`:50`（`if start < 0 ...`）。
- 现象/证据: 这些 dict-body 端点只对 `sequence` 做了 `enforce_text_length`，`window_size`/`start`/`end` 直接透传给服务。`window_size` 为字符串时 `window_size < 1` 抛 `TypeError: '<' not supported between 'str' and 'int'`；为浮点时 `range(..., 60.5)` 抛 `TypeError: 'float' object cannot be interpreted as an integer`；`start/end` 为字符串时 `start < 0` 抛 `TypeError`。三者均被错误处理器归一为 500 `internal_error`，而非 422。
- 影响: 输入健壮性缺口——合法客户端传入非数值即得 500；`window_size=1` 时对 1M 碱基序列生成 ~1M 个窗口 dict（`analyze_sequence` 无窗口数上限），存在二次内存放大（序列本身已被 1M 上限约束）。
- 建议修复: 在端点把 `window_size` 归一为 `int`（非法/<=0 回退默认 60 或 422），`start/end` 用 `int(...)` 或 schema 校验；服务层 `analyze_sequence` 对 `window_size` 加 `isinstance(int)` 与下界保护，并对窗口总数设上限。
- 证据命令与结果:
  - `POST /api/v1/sequence/analyze {"sequence":"ACGT"*10,"window_size":"abc"}` → HTTP 500 `internal_error`（TypeError）
  - `POST /api/v1/sequence/analyze {"sequence":"ACGT"*10,"window_size":60.5}` → HTTP 500
  - `POST /api/v1/sequence/extract {"sequence":"ACGTACGTACGT","start":"0","end":"4"}` → HTTP 500
  - 已确认（confirmed，TestClient 复现）。

## 未完成/半成品功能

- `JobService.event_stream`：未接线的第二套 SSE 实现（见上 P3），建议删除或统一到 `api/v1/jobs.py`。
- `queue_automatic_bowtie`（`primer3/web/services/design_specificity_workflow.py:119`）及其 `_run_bowtie_specificity` 为死代码：仅 `tests/test_design_specificity_workflow.py` 引用，生产路径（`api/v1/design.py`）只用 `queue_automatic_blast` 与 `queue_automatic_specificity`。
- `JobType` 枚举值 `GENOME_SCAN_CDS`/`EXPORT`/`ANNOTATION_UPLOAD`（`primer3/web/schemas/jobs.py:24,26,30`）无任何 `submit` 调用点（注释上传已改为同步 `_store_annotation_upload`），为遗留声明。
- `PrimerDesignRequest.screen_specificity`（`primer3/web/schemas/design.py:72`）单设计路径未读取：仅批量 `process_batch` 经 `params` 使用，单设计端点无条件走 BLAST/Bowtie 自动验证，该字段形同虚设。
- 未发现其它 TODO/FIXME/pass 占位导致的半成品路径；`primer3/web/specificity/__init__.py` 的 "placeholder package" 注释为历史占位（`specificity_service.py` 已承载实际逻辑），非功能性缺口。

## 优化机会

- `UploadRepository.resolve_genome_id`（`repositories/upload_repository.py`）对每个非哈希 `genome_id` 全量遍历 `*/*/genome_meta.json` 逐个读 JSON；本地多基因组时可缓存"显示名→content id"映射（含失效版本号），避免每次解析都扫盘。
- `ThermoService` 的 `_cache_hits/_cache_misses` 是实例级计数器，而 `_single_cache/_pair_cache` 是类级共享字典；统计口径跨实例失真（当前为单例影响小，但语义不一致）。
- `batch_service._parse_region` 对 `"start-end"` 与 `"start,end"` 两种写法语义不一致（前者第二项按"终点"算长度，后者按"长度"），建议统一或加显式文档。
- `schemas/genome.py:115` 的 `LocalSpecificityRequest` 与 `api/v1/specificity.py:47` 重复定义，且 schema 版无调用方，建议删除其一（仅 API 版参与路由解析）。
- `Settings.thermo_cache_size`（`primer3/web/settings.py:201`）无下界校验：设为 0/负数时 `_put_cached` 的 `while len(self._single_cache) > self._cache_size`（`thermo_service.py:528,542`）退化为空缓存甚至 `StopIteration`，建议加 `Field(ge=...)` 校验。

## 待确认

- 批量超大序列的实际内存/耗时放大（建议以 10M / 50M 碱基 CSV 做一次受控压测记录 P50/P95）。
- `/specificity/local` 超大 `template_seq`/`sequence`/`pairs` 输入的真实内存与耗时（受控压测；schema 级无上限已确认，实际 OOM/耗时未测）。
- preset/批量 `global_args` 路径注入在真实 libprimer3 下的实际文件读取行为（TestClient 仅证明危险键被接受并透传，未执行真实设计）。
- `local_data_service` 大目录（>10 万文件）下的遍历内存峰值（建议 `psutil` 记录 RSS）。
- 单引物模式缺失 `quality_score` 对 `pairs[:num_return]` 最终选择的实际影响（已确认字段缺失，排序影响为推理，需端到端验证某场景下排名确实改变）。
- 范围外观察（`genome/`，本 brief 不要求修复）：`fasta_stream._read_sequence_wrapped` 假设"行内字节偏移 == 碱基位置"，对序列行内含空格的块式 FASTA 会错读；如后续审计覆盖 `genome/`，建议单独验证。
