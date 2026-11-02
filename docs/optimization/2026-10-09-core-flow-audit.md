# 2026-10-09 核心流程审计与修复

> 2026-10-16 状态复核：相关 PR #1/#14/#17 已于 2026-10-09 合并（GitHub API 已核实）；下文未合并/待验收措辞保留为历史过程。当前工作树验证见 `2026-10-16-closeout-and-gene-cds-verification.md`，历史 CI 不替代本轮门禁。

- 日期：2026-10-09
- 状态：**修复已提交至独立分支，待 CI / 真实引擎回归验收；未发布**
- 基线提交：`4d18630826d5bbb459fb9fd1399e879276e2caeb`（main）
- 审计范围：设计请求 → 候选预筛 → 全基因组特异性任务 → 证据裁决；本地数据发现
- 审计方法：GitHub 连接器读取当前源码、已有测试、项目约束、最近提交与 Actions 状态。**不是**完整代码路径的动态执行证明。

## 已确认并修复

| 优先级 | 证据（基线源码） | 风险 | 修复 |
|---|---|---|---|
| P1 | `primer3/web/services/design_specificity_workflow.py:queue_automatic_blast` 只保留 pair_id / left_sequence / right_sequence，`_normalise_combined_pairs` 已能构造 `expected_target` | 默认 BLAST-only 设计流程丢失预期扩增子 1-based 染色体位置；BLAST 不能辨别预期目标和其他产物，可能导致结果分类失真 | BLAST-only 共用候选归一化；保持 `expected_target`、`pair_id`、坐标与产物长度 |
| P1 | `design_specificity_workflow.py:queue_automatic_specificity` 把 Bowtie-only 情况下的 `specificity_authoritative_engine` 改成 Bowtie | NCBI BLAST+ 不可用时，API 对权威来源的声明错误，与项目「BLAST 唯一负责判定」约定不符 | 固定权威引擎为 NCBI BLAST+；对仅有 Bowtie / 仅有 BLAST 的排队消息明确降级，不伪造已完成的最终判定 |
| P2 | `primer3/web/services/local_data_service.py:catalog_local_data` 使用 `sorted(root.rglob("*"))` 后再截取 5000，且用 `len(entries) >= MAX` 表示截断 | 大型共享数据树会先枚举排序所有路径，内存规模不受文件返回上限约束；恰好 5000 文件也误报截断 | 逐目录 `os.walk`、排序单个目录、忽略 symlink、遇到第 5001 个有效文件才报告 `truncated` |

## 回归覆盖（新增用例，待执行）

- `tests/test_design_specificity_workflow.py`：BLAST-only 显式 / 推导目标坐标、未知坐标不臆造；BLAST 不可用时不会把 Bowtie 升为权威；仅 BLAST 可用时提示真实状态（新增 4 例）。
- `tests/test_local_data_service.py`：恰好达到上限不截断，超过上限才截断；嵌套文件类别/确定性顺序；禁止跟随文件与目录符号链接（新增 3 例）。
- 科学阈值、Tm/ΔG 模型、3′ 延伸判据、BLAST 打分公式及前端 bundle **均未修改**。
- 本次未具备私有仓库的本地可执行检出；`pytest` / `ruff` / 真 BLAST、浏览器、内存压测 **未执行，不能声称通过**。历史 Actions 最近运行失败，原因需以具体运行日志为准，不能把历史通过数字当本分支验证结果。

## 待处理：独立验证后再修改

1. **P1：`PRIMER_FIRST_BASE_INDEX` 坐标契约。** `primer3_args.validate_raw_primer3_args` 允许原生参数传入，`design_service._attach_reference_interval` 当前按 0-based 的 `left_start`、`right_start` 换算。高级参数允许更改 Primer3 的输出起点；当设为非零时可能导致基因组坐标和预期产物错位。应加入 0/1 两种配置的运行回归，明确是否统一内部 0-based 再转换，而非直接禁用受支持参数。
2. **P2：`screen_specificity` 单设计标志未进入 API 分支。** `PrimerDesignRequest` 定义此字段，但 `api/v1/design.py` 在有引物/基因组时自动排队；文档约定默认自动 BLAST。需决定删除误导性标志还是定义用户可见的 opt-out 行为；改变默认行为需要独立产品决策。
3. **P2：真实引擎端到端测试。** 构造具有已知 on-target 与一条 off-target 的小型 FASTA，比较 BLAST-only / combined 两条路径的目标分类、裁决和前端排名，并覆盖 BLAST 不可用/失败/截断。若没有完整证据，必须继续标识 `not_screened`。
4. **P2：大型目录性能。** 在受控的 10 万+ 文件树测量峰值 RSS / P50 / P95；当前改动仅有复杂度层面的静态依据，没有性能测量。
5. **既有开放项目：** BED 边界语义回归、湿实验验证（不在仓库内）、外部 IMA 连接器；是否实现 k-mer 预筛应依赖真实数据和基准，不能直接改评分规则。

## 建议验收顺序

```bash
python -m pytest tests/test_design_specificity_workflow.py tests/test_local_data_service.py -q
python -m pytest tests/ -q
python -m ruff check primer3 tests
# 在具备 BLAST+ 和已索引参考基因组的环境复核两种自动路径
```

CI 结果、实际执行命令、退出码和数据集指纹应在合并前补充到本文件。回滚单元：本 PR 的两个服务文件、两份测试和审计文档；不得把尚未完成的验证标成已通过。


## 2026-10-09 扩展审计：官方 API / 依赖版本 / CI/CD

### 官方文档核对（明确作用域）

- Primer3 2.6.1 手册：<https://primer3.org/manual.html> 的 `PRIMER_FIRST_BASE_INDEX` 明确控制 **输入和输出**坐标起始基准。默认 0，支持设为 1。因此 `design_service._attach_reference_interval` 假设输出一直 0-based 并不对所有 `global_args` 成立（**已确认坐标契约风险；尚未直接修改**）。`SEQUENCE_INCLUDED_REGION` / `SEQUENCE_TARGET` / `SEQUENCE_EXCLUDED_REGION` 与该参数的交互需要真实 Primer3 运行回归。
- FastAPI 官方发布记录：<https://fastapi.tiangolo.com/release-notes/>；2026-10-08 最新记录是 0.143.0，启用了 OpenTelemetry exporter 自动配置的 opt-in。项目 Python requirements 锁定 0.141.1，升级前核实中间件/请求 ID/SSE 配置。
- Pydantic v2 验证器 API：<https://docs.pydantic.dev/latest/concepts/validators/>；`model_validator(mode="after")` 与 `Field` 类型校验是设计请求的边界，避免移除这些约束。PyPI <https://pypi.org/project/pydantic/> 2026-10-08 发布 2.14.0，项目 requirements 锁定 2.13.4。
- Vite 8 官方发布说明 <https://vite.dev/blog/announcing-vite8.html>：迁移到 Rolldown，Node >=20.19 / >=22.12；<https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react/CHANGELOG.md>：`@vitejs/plugin-react` v6 不再支持 Vite 7 或更老版本。项目 `vite ^5.4.21` + `@vitejs/plugin-react ^4.7.0` + `vitest ^2.1.9` 是关联升级，应独立 PR 执行而不是仅升级单个依赖。
- React 官方版本 <https://react.dev/versions>：React 19.3；项目 React 18 仍可运行，但 React 18 → 19 需单独测试表单与组件行为。
- PyInstaller 官方变更日志 <https://pyinstaller.org/en/latest/CHANGES.html>：6.15 起支持 Python 3.14；项目固定 6.22.1，应由目标 OS 上的实际产物 smoke 验证更新版本。
- GitHub 官方发布/安全文档：<https://docs.github.com/en/actions/reference/security/secure-use> 建议将第三方 Actions 固定完整 commit SHA；<https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/secure-your-dependencies/configure-version-updates> 允许 npm/pip/Docker/github-actions 的 Dependabot 周期更新；<https://github.com/softprops/action-gh-release> 声明上传 Release 需要 `contents: write`。当前第三方 action 仍多处使用移动 tag：**待逐项核实 SHA 后加固，不能编造 SHA**。

> 检查范围是与本仓库实际使用的 API / 版本行为有关的官方文档和发行说明，不是声称逐字读完各依赖的全部文档；代码未引用的 API 不作假设。

### 发布流水线缺口与补救

1. **P1 — tag 身份校验**：原 `.github/workflows/build-desktop.yml` 仅用 `v*` 匹配并运行测试，允许任意标签文字和未合并分支的版本标签触发 draft Release。新增 `scripts/verify-release-ref.py`：要求 `vX.Y.Z` == `pyproject.toml` version、**annotated tag**、workflow 触发 SHA 与 tag commit 相同，且 tag commit 是远端 `origin/main` 的祖先；verify job 在 write-capable release job 之前执行。通过 `fetch-depth: 0` 读取远端历史。
2. **P1 — release gate drift**：原便携包 release verify 没有执行独立质量工作流的 Ruff、版本同步、明确强制的真实 Bowtie B1 基准、bundle budget 与静态资源一致性测试。现加入对应步骤，与 PR 质量门禁对齐。
3. **P2 — 依赖更新治理**：新增 `.github/dependabot.yml`，分别对 npm/pip/github-actions/Docker 每周提出 PR；minor/patch 分组，major 单独处理；严禁未经测试自动合并。
4. **仍开放**：Python `requirements.txt` 是精确版本而 `pyproject.toml` 仅有最低版本，editable CI 与 Docker 会解析不同依赖集合；应引入经过多平台验证的锁定/constraints 基线。第三方 Actions 的完整 SHA 与 Dependabot 更新需由实际上游 release/tag 校验后推进；Docker 发布/OCI 签名、macOS notarization 没有实现，不得写为已完成。
5. **不改科学依赖**：vendored Primer3 2.6.1 / primer3-py 2.3.0 包含本仓库补丁，升级必须先做上游 diff + 科学基准与跨平台原生 ABI 验证。

### CI 证据

- 原 PR 提交 `82a25960b43c82d2441b4aa8c31670b06f2b9d3d` 的 GitHub Actions `37894311099`：后端全量 `654 passed, 2 skipped, 1 warning`；B1 真实引擎门禁 `4 passed`；前端/构建 jobs 通过。该结果 **不能**当作新增 release 脚本与 Dependabot 文件的验证。
- 后续提交必须重新运行 `Quality baseline` 后才能宣布 CI 通过。跨平台 `Portable packages` 的真实 tag 工作流仍需有效签名 tag 或隔离测试仓库执行；**未验证/未发布**。


## 第二轮源码深入复核与已实施修复

### 科学正确性和坐标契约

- **P1：BLAST 不完整 `expected_target` 被误判为 on-target。** 原 `blast_service.py:_amplicon_evidence` 对 `seqid`、`left_start`、`right_end` 使用 `None` 即跳过匹配的规则，传入仅 `{"seqid":"chr1"}` 可将该染色体所有扩增子标成 `on_target`。已让不完整目标在分类层变为 `unclassified`，显式 BLAST 请求和工作线程均对三者执行严格校验，目标坐标正整数且左端不大于右端；未知染色体的自动候选不构造 `expected_target`。测试文件：`tests/test_specificity_schemas.py`、`tests/test_analysis_revision.py`、`tests/test_design_specificity_workflow.py`。
- **P1：Primer3 `PRIMER_FIRST_BASE_INDEX` 的输入/输出模式错位。** 官方 2.6.1 文档说明参数设置为 1 时输入和输出索引均 1-based，结构化设计却始终将结果按 0-based 转成染色体 1-based。为避免改动科学计算算法，高层 `PrimerDesignRequest` 和 `DesignService`（覆盖预设绕过）现明确拒绝非 0 取值，返回输入校验错误；低层原生 Primer3 API 不受此约束。测试：`tests/test_first_base_index_contract.py`。这属于 fail-fast/坐标语义硬化，并非新增科学优化算法。
- **仍需真实实验与参考基因组验证**：BLAST `blastn-short` 在重复区域的 `max_target_seqs`/site-limit 截断边界、on/off-target 回归和 Bowtie 与 BLAST 裁决差异，不得将任何未筛查引物称为实验验证通过。

### CI/CD、发布可重现性及上游维护状态

- **Node 20 已结束维护**（<https://nodejs.org/en/about/previous-releases>，2026-04-30 EOL）；迁移到 Node 22 LTS（到 2027-04-30），统一 GitHub Actions `node-version`、Docker 前端阶段、测试与面向开发者的环境文档；没有升级 Vite5/React18 的大版本。
- **第三方 GitHub Actions 固定完整 SHA**，提交 SHA 通过上游 `git/ref/tags/vN` API 查询取得；`softprops/action-gh-release` 升级为 v3.0.2，对应 commit `3d0d9888cb7fd7b750713d6e236d1fcb99157228`。相关固定引用由 `tests/test_packaging.py` 守护。Node20 时代运行时 deprecation 警告不再是保留旧运行时的理由；新版实际 CI 需要实测。
- **生产 Python requirements 强制基线**：GitHub PR 后端、Release verify 和跨平台打包及 CNB 先安装 `requirements.txt`，再安装 `.[dev]` 并 `pip check`；这使三处使用已锁定的直接运行时版本而非被 `>=` 默默提升到不同 API 版本。未来若升级 pandas 3、FastAPI、Pydantic，请单独提交兼容性 PR，更新 requirements/pyproject 的一致性及产物烟测；传递依赖仍未完全锁定。
- **Docker 真机门禁**：`scripts/ci-docker-smoke.sh` 构建 Dockerfile、`docker compose config --quiet`，以 loopback 和只读根文件系统运行容器，探测 `/api/v1/health`、`/api/v1/ready`、`/api/v1/engine` 和 `POST /api/v1/design`。PR `docker` job 被纳入 `PR quality gate`，tag `verify` 也须通过镜像构建与冒烟，才允许 draft Release。
- **依赖版本列表（本次审计基线）**：前端 React 18.3.1、Vite 5.4.21、Vitest 2.1.9、Tailwind 4.3.2，后端 Python 3.14、FastAPI 0.141.1、Pydantic 2.13.4、pandas 2.3.3、vendored Primer3 2.6.1 / primer3-py 2.3.0；`pyproject.toml` 仍为最低版本声明（包装版元数据的最低兼容范围，非全平台锁文件）。
- **CI 失败和修正必须保留**：先前工作流 `37895966493` 失败于本 PR 测试文件错误使用 Python `||`，已在 `5240cbd` 改为合法 Python 断言；`37896412142` 的 1 failed / 674 passed 是新增测试将模块级 `_amplicon_evidence` 错误调用为 `BlastService` 方法，已在 `73e14ba` 修正。上述失败来自测试新增错误，不是可以忽略的 CI 信号，合并前仍须对最新提交完成整套门禁。
- **未完成**：真实 Windows/macOS/Linus 便携包跨平台 release tag 演练、签名/公证、实际 Docker 性能指标、运行时最大并发/长驻压力、CNB 额度及平台端发布验证。GitHub main branch protection API 因连接器权限不足返回 403，不能证明所需 PR/Ruleset 已启用；必须由维护者在仓库设置执行。无新正式版本标签被创建，`main` 未合并。

### 本轮验收命令

```bash
python -m pytest tests/ -q
python -m ruff check primer3 tests
python scripts/check-version-sync.py
(cd frontend && npm ci && npm run lint && npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true && npm run build)
bash scripts/ci-docker-smoke.sh
```

证据要求：附 GitHub Actions 最新 SHA、job 结论与 Pytest 数字；Docker 演练若失败以日志为准，不推断通过。


## 第三轮接口安全审计：本地特异性请求

- **P1 输入上限不一致，已修复：** `POST /api/v1/specificity/local` 的 pair 模式原本仅对最多 200 条 pair 的每个字符串执行 `enforce_text_length(1,000,000)`，没有整体 pair 负载约束；基因组 BLAST/Bowtie schema 已使用 `_validate_specificity_pairs` 总 1,000,000 字符与单引物 1000 碱基上限。现在本地 pair 的 Pydantic `LocalPairSpecificityRequest` 复用同一校验器，防止多个较大 nested pairs 绕过资源预算，保留模板长度单独上限；`tests/test_specificity_schemas.py` 增加总量及单引物边界 2 个 API 回归。
- 原 `LocalSpecificityRequest` 单引物模板模式保持原有语义；只收紧 pair 模式，不修改 mismatch/Tm/3′ 扩增判据。
- 下一步仍需对巨大请求、实际并发与多用户资源预算测量，不能以单元测试代替 DoS 压测。
