# 证据驱动的小优化 — 设计方案（三项工作已实施 / 文档收口）

> **2026-10-16 当前状态**：A/B/C 保留并完成本地回归收尾；前端当前 80 files / 583 tests、lint/build exit 0，gzip fallback 夹具已修复。后端最终全量 1588 passed / 8 skipped / exit 0（含 GFF3 双 ID 回归），完整门禁见[本轮验证记录](2026-10-16-closeout-and-gene-cds-verification.md)。主工作树资源已按最终源码同步且逐文件一致。下列 10 月 10–11 日的失败数字、8 个修改文件、同步未执行及远端未发布等文字均是历史取证，不代表当前状态。独立质量审查仍未由另一审查者完成；P4 能力归因已在本轮纠正，生产入口尚未完成。

> 日期：2026-10-10（状态同步至 C 落地之后）
> 状态：**A、B、C 均已实施、待独立质量审查与全量验证；D 为纯文档收口，无代码改动。A/B/C 三项实施全部位于当前工作树，均未提交。**
> 基线提交：`main` @ `0d7c117fa9952b169eb7941de79fa89668fddc0e`（`fix(sidebar): the active row was only half-emphasised`）
> 工作树：**本文件写入前**为干净（`git status --porcelain` 空输出），领先 `cnb/main` 7 个提交（`0d7c117 924bbbc a21adf1 d1be5db e5f7070 ed4e889 7fe0d84`）。当前工作树不再干净——**8 个文件为 `M`**（5 个前端文件 + `primer3/web/services/genome_service.py` + `tests/test_feature_store.py` + `tests/test_repeat_annotation_api.py`）、本文件为 `??`，**全部属本任务实现者的工作产物，不是使用者 preexisting 改动**，任何人接手时不得按「先动别人的未提交改动」处理。
> 本轮角色：只同步本设计文件的真实状态，不改产品代码、不提交、不安装、不启动服务、不派发子任务。
> 工作项 C **已实施于当前工作树、尚未提交**：`genome_service.py` +7、`test_feature_store.py` +104、`test_repeat_annotation_api.py` +63（§4.4/§4.5/§8.2）。**实施完成 ≠ 已验收**：C 的定向与全量验证、后端 ruff、以及独立质量审查**均未完成**（§11.3）。
> **C 的定向证据来自实施者的独立实施报告，本轮未复跑**；本文件不登记任何 C 的用例计数。§0.1 与 §10.1 表中的后端门禁数字（`1571 passed / 1 skipped / 34 deselected`、ruff 0 findings）是**C 实施之前**的基线，**现已过期，不能读作 C 的验证**——C 落地后必须按 §10.1 重跑后端定向、后端全量与 ruff 并记录退出码。
> **全稿残留口径已同步（2026-10-11 文档同步轮）**：上一轮点名的残留点——§1 目标第 3 条、§1 兼容性边界表的 `GET /genomes/{id}/features` 行、§9 第 2 条、§10.1（前后两处）、§13.3——**已在本轮逐处改正**，正文不再留有「C 尚未实施 / 后端一行未改 / 该变化尚未发生」的过期表述。（本轮只校正了上列指向：原写的「§1.3」「§9.2」在本稿中不存在这两个小节号，指的是上述两处。）
> **本轮做了什么、没做什么**：只改这一个设计文件的文字。核实依据是 `git status --porcelain=v1`、`git diff --stat`、`git diff`（静态 diff）与 `grep -n` 定位行号。**本轮未运行任何测试、未执行 lint/ruff、未安装依赖、未提交、未派发子任务**，因此本文件中的任何测试数字仍然只是转录，一律**未复跑、未复算**。
> **源码行号口径（2026-10-11 同步轮补记）**：§2.1、§2.4、§3.1、§3.2、§4.1、§4.3、§6.2 引用的是**基线提交 `0d7c117`（A/B/C 实施前）的行号**，与当前工作树不同，各处已在原处补注当前工作树位置；§2.2/§2.3、§2.6、§3.3、§4.4/§4.5、§8.1/§8.2 引用的是**当前工作树**的行号。行号更正只依据工作树实际内容，不改变任何行为结论。
> **2026-10-11 第二次同步轮**：再次通读全稿，确认 C 的口径**已经是**「已实施于当前未提交工作树、但运行时门禁与独立审查未完成」，未发现残留的「C 未实施 / 后端未改动」表述；本轮只做了三处订正——页首残留点清单的失效小节号（§1.3 / §9.2 → 实际所指）、§2.4 的 `:816`（实为 `:824`）、§3.1 的 `:117-119`（实为 `:116-119`），并给 §4.2 的复现输出补上「产出物属于 C 实施之前的代码状态」的限定。**该轮同样只改这一个文件**：未运行测试、未执行 lint/ruff、未安装依赖、未提交、未 checkout/reset/stash、未派发子任务（命令清单见 §11.3 末第二条）。
> **2026-10-11 第四次同步轮（本轮，前端资源一致性取证）**：本轮把**其他代理在 `/tmp` 影子副本上执行 `node scripts/sync-web-assets.mjs` 的实测报告**写入验证记录（新增 §0.2.6），并据此**更正** §10.1 与 §11.3 中两处已过期的「同步未执行」旧句。三条不可越过的边界，本轮逐条守住：① **影子副本上的 exit 0 不等于资源门禁通过**——主工作树的 sync 与 `git diff --exit-code -- primer3/web_assets` **至今未执行**，**本轮也没有执行**（脚本会先 `rmSync` 整个跟踪目录再重写，在 A/B 未提交的状态下执行等于把在途产物写进 37 个被跟踪文件）；② **未验证清单只增不减**——§11.3 原有条目全部保留，本轮只在原条目上补注并新增 5 条；③ **未改任何科学判据**，§13.2 / §12 O6 的 lazy blocked 口径原样保留。本轮对 `frontend/dist` 与 `primer3/web_assets` 的全部比对**均为只读**（`diff -rq` / `cmp -s` / `stat` / `ls`），**不是运行时门禁**。
> **2026-10-11 第五次同步轮（本轮，门禁执行轮 — 退出码已落定）**：本轮**首次取得带退出码的后端门禁证据**，写入新增 §0.3，并在 §10.1 / §11.2 / §11.3 同步口径。后端三条：**合并定向 pytest 35 passed + 1 warning / exit 0**、**默认参数 `ruff check primer3 tests` exit 0（`All checks passed!`）**、**后端全量 1576 passed / 1 skipped / 34 deselected / 1 warning / exit 0**；其中 **skip 已归因到 `tests/test_p1_fasta_validator_equivalence.py:378` 的 opt-in 真实 4 GiB 计时**、**34 deselected 已归因到 `pyproject.toml:83` 的 `addopts = "-m 'not legacy'"`**。前端三条（Node **24.12.0**）：**全量 test exit 1（564 passed / 1 failed，`HeaderCompressed.review.test.jsx:330` 原文失败）**、**lint exit 0**、**build exit 0**。四条不可越过的边界，本轮逐条守住：① **前端全量仍是不通过，本稿不写「前端通过」**——那 1 项失败的「HEAD 基线同样失败」对照**必须在独立 worktree 上复核**（在主工作树做基线对照需要 stash/checkout，会覆盖 8 个未提交改动，**本轮未做、也不得做**）；② **`node scripts/sync-web-assets.mjs` 在主工作树仍未执行 → 该子任务未执行**，`primer3/web_assets` 同步仍未验证（§0.3.3）；③ **未提交修改保护**：本轮全程未执行 checkout / reset / stash，`git status` 的 8 个 `M` + 1 个 `??` 与 HEAD 基线 `0d7c117` 均原样保留；④ **lazy 仍 blocked**（§13.2 / §12 O6）、**Python 3.15 与公开 Release 等未验证平台状态不变**、**未改任何科学判据**（Tm 模型 / 3′ 规则 / 评分常数 / 默认参数）。
> **本轮文档写入子任务的验证边界（与上面的门禁执行严格分开）**：写入本节的子任务**只改这一个设计文件**，其实际执行的命令仅 `git rev-parse HEAD`、`git status --porcelain=v1`、`git status --porcelain -- primer3/web_assets`、`git log --oneline -3`、`git ls-files primer3/web_assets | wc -l`、`node --version`、`.venv/bin/python -V`、`grep -n` / `sed -n` 行号核对（**均 exit 0**）。**该子任务没有运行任何测试、没有执行 lint/ruff/build、没有安装依赖、没有执行 `sync-web-assets.mjs`、没有提交、没有 checkout/reset/stash、没有派发子任务、没有改动任何产品代码或测试文件**。§0.3 的门禁数字是**本轮门禁执行的输出**（命令与退出码见 §10.1），**不是本写入子任务跑出来的**，两者不得混记。
> **2026-10-11 第三次同步轮**：本轮把**其他代理本轮实际跑出并报告的证据**诚实写入验证记录（新增 §0.2），并据此更新 §4.4、§4.5、§8.2、§10.1、§11.2、§11.3、§13.1、§13.2、§12。**这些数字全部是转录，本轮文档同步者一条都没有复跑**（本轮实际执行的命令见 §11.3 末第三条）。三条不可越过的边界，本稿逐条守住：① §0.2 的任何一行**都不是全量门禁通过**——后端全量与前端全量都带未归因/未通过的成分，详见 §0.2 的「不可读作」列；② 未验证范围**只增不减**，本轮把新证据写进「已取得」一栏，同时把仍然未验的部分原地保留（§11.3 的既有条目全部保留，只在原条目上补注）；③ 本轮**未改任何科学判据**，涉及的只是验证记录与状态口径。

---

## 0. 本稿基线与实测取证

下表区分「本轮实跑复核」与「沿用既有记录」。二者不可混写。

| 事实 | 证据 | 性质 |
|---|---|---|
| 基线为干净的 `main@0d7c117` | `git status --porcelain=v1` 空；`git rev-parse HEAD` = `0d7c117fa9952b169eb7941de79fa89668fddc0e` | 本轮实跑（**这是本文件写入前的快照**，非当前状态；见页首） |
| Node 26 单文件 `HeaderCompressed.review.test.jsx` → **20 passed / exit 0** | `cd frontend && npm run test:run -- src/shared/components/layout/HeaderCompressed.review.test.jsx --pool=threads --poolOptions.threads.singleThread=true`，Node v26.10.0，vitest 2.1.9，Duration 2.90 s | 本轮实跑 |
| Node 24 单文件同一文件 → **1 failed \| 19 passed (20) / exit 1** | 同命令，`PATH=/usr/local/bin:$PATH`（Node v24.12.0）。失败用例为多成员 gzip 场景，`screen.findByRole("alert")` 在 `HeaderCompressed.review.test.jsx:330` 超时，`STRINGS["header.sequenceFileMultiMember…"]` 未出现 | 本轮实跑 |
| 该 gzip 失败**不是产品缺陷**，是 `DecompressionStream` 引擎差异 | [goal-closeout-audit-and-gzip-test-2026-10-10.md:34-67](goal-closeout-audit-and-gzip-test-2026-10-10.md)（Chrome 拒绝拼接并给专属提示；Node 24 静默拼接） | 沿用既有记录 |
| 默认 forks 池在本机 `spawn bash EAGAIN`；须用 `--pool=threads --poolOptions.threads.singleThread=true` | 本轮两次单文件运行均显式指定 threads/singleThread 并成功 | 本轮实跑（规避路径已验证） |
| ~~Node 26 下前端全量测试未跑~~ | **已被 §0.1 取代**：实施后两个 Node 的前端全量均已跑过，**均 exit 1**。此处保留设计阶段的原始记录以示时序 | 设计阶段：明确未验证 → 现：已跑但不通过 |
| BED 区域过滤缺陷可复现（详见 §4） | 见 §4.2 的自包含复现脚本与输出 | **历史实跑**（产出物属 C 实施之前的代码状态，见 §4.2 首段限定；不是当前行为，也不是 C 的验证） |

> Node 24 结论在两个解释器上**方向相反**（同一文件 20 pass vs 19+1 fail）。因此**设计阶段**只声明「Node 26 单文件通过」，不声明前端门禁全绿。实施后的全量结果见 §0.1——**两个 Node 都是 exit 1，前端门禁仍未完成**。

### 0.1 实施后的门禁结果（转录自独立实施报告，本轮未复跑）

> **来源声明**：下表数字来自**实施者提交的独立验证报告**（2026-10-10，前端实现角色 + 后端实现角色分别提供）。**本轮文档同步者没有执行这些命令**，逐条数字按报告原样转录，未复算、未改写。复跑留待独立质量审查。

| 门禁 | 环境 | 结果 | 退出码 | 判定 |
|---|---|---|---|---|
| 前端定向（A、B 触及的全部文件） | Node **24.12.0** | **263 passed** | **0** | 通过 |
| 前端新增/受影响用例 | Node **24.12.0** | **36 passed** | **0** | 通过 |
| 前端全量 | Node **24.12.0** | **564 passed / 1 failed**（多成员 gzip，§0 已定性为引擎差异） | **1** | **不通过** |
| 前端全量 | Node **26.10.0** | **470 passed / 95 failed**（`localStorage` / jsdom 环境性） | **1** | **不通过** |
| 后端全量 | Python **3.14.8** | **1571 passed / 1 skipped / 34 deselected**（**历史基线，取自 C 实施之前的工作树；现已过期，不可充当 C 的验证**） | **0** | 通过（对该历史基线而言） |
| 后端 ruff | Python **3.14.8** | 0 findings | **0** | 通过 |

结论，**必须原样带入验证记录**：

- **前端门禁未完成。** 两个 Node 上全量都是 exit 1，没有一个解释器给出全绿。「定向 263 passed / exit 0」是定向子集，**不能**替代全量门禁，也不能写成「前端已验证」。
- 后端的 1571 passed 与 34 deselected 是**迁移前**的后端原样基线——产出该数字的那一轮**未动后端**，该数字的作用是「后端未被那一轮工作波及」的对照，不是「C 已验证」。**该口径同样只对产出它的那个历史基线成立**：C 现已实施于当前工作树，`primer3/web/services/genome_service.py` 与两个测试文件均为 `M`，「后端一行未改」不再成立（§8.2）。
- 那 **1 skipped 不是本轮新增的跳过**：`tests/` 中该跳过是既有的 4 GiB 内存 opt-in 用例，需显式开关才运行。不得读作「新增了一条 skip」。
- Node 26.10.0 下的 95 项失败**仍在处置中**：另一 agent 正在探查「受支持的关闭 webstorage 方案 / 加对应 flag」的路径。**该探查尚未验证**，因此本稿**不写任何「Node 26 已解决 / 已转绿」的结论**，也不预先把 95 记为可关闭。

### 0.2 本轮新增证据（2026-10-11，转录自其他代理的实测报告）

> **来源声明（务必连同本节一起读）**：下表**每一行都是转录**。证据由本轮**其他代理实际执行并报告**，**本轮文档同步者没有执行其中任何一条命令**，未复跑、未复算、未核对退出码原文。报告未随附的信息（精确命令行、退出码、失败用例名、skipped/deselected 明细、机器与数据集指纹）在表中一律写作「**未随附**」，**不由本稿代为补写或推断**。表中「不可读作」一列是本轮为每行加的边界约束，不是报告原文。
>
> **与 §0.1 的关系**：§0.1 是 2026-10-10 实施报告的门禁表；本节是 2026-10-11 的新增实测。**两节数字不得相加、不得互相替代**——它们的运行点、工作树状态与解释器可能不同。

#### 0.2.1 后端（Python 3.14 为目标环境）

| 事实（按报告原文） | 退出码 | 证据性质 | **不可读作** |
|---|---|---|---|
| 定向 `tests/test_feature_store.py` → **24 passed** | 未随附 | 其他代理本轮实测报告 | 不可读作 `pytest tests/ -q` 通过；不可读作「后端全量门禁通过」 |
| 定向 `tests/test_repeat_annotation_api.py` → **11 passed + 1 warning** | 未随附 | 其他代理本轮实测报告 | 不可读作后端全量通过；**那 1 条 warning 未随附原文，本稿不判定其性质**（既不记为已知无害，也不记为新回归） |
| 后端 ruff → **exit 0**，**且该次是以受限线程参数运行**（`RAYON_NUM_THREADS=1`） | **0** | 其他代理本轮实测报告 | **不可读作「默认 ruff 命令通过」**——见下方 0.2.2 |
| Python 3.14 全量：**首轮 2 failed**；其后**两次**各 **1576 passed** | 未随附 | 其他代理本轮实测报告 | **不可读作后端全量门禁通过**：① 首轮那 2 项失败的**成因未归因**，其「自行消失」没有已知解释；② 报告**未随附** skipped / deselected 计数，与 C 实施前基线（1571 passed / 1 skipped / 34 deselected）的差异**未逐项核对**；③ 1576 与 1571 的差额**未被任何一方归因**到 C 新增的用例数 |

#### 0.2.2 Ruff 的运行条件（必须与上表同行一起读）

- 本轮 ruff 的 **exit 0 是受限线程参数下取得的**：`RAYON_NUM_THREADS=1`。
- **默认（不受限）的 Ruff 在本轮曾因资源问题 panic，exit 101。** 这是同一台机器上默认调用方式的实测失败记录。
- 因此本稿登记的口径**只有一条**：**受限线程参数下 ruff exit 0**。**默认 ruff 路径是否可通过，本轮未验证**，不得由受限参数的结果外推。CI 门禁（AGENTS.md 的 `python -m ruff check primer3 tests`）走的是**默认参数**，该路径当前**没有通过证据**。

#### 0.2.3 前端（Node 24.12.0）

| 事实（按报告原文） | 退出码 | 证据性质 | **不可读作** |
|---|---|---|---|
| A/B 定向 → **36 passed** | 未随附 | 其他代理本轮实测报告 | **不可读作前端全量门禁通过**。另注：报告**只给出计数、未给出用例集合清单**，因此**无法判定**它与 §0.1 的「263 passed 定向集」或「36 passed 新增/受影响集」是否为同一集合——本稿**不合并、不去重**这两个 36 |
| `npm run lint` → exit 0 | **0** | 其他代理本轮实测报告 | 不可读作 build 或测试通过 |
| `npm run build` → exit 0 | **0** | 其他代理本轮实测报告 | 不可读作 `primer3/web_assets` 已对账（同步脚本未随报告执行，见 §11.3） |
| 前端全量 → **1 failure**；**且 HEAD 基线（干净 `0d7c117`）上跑出同一处失败** | 未随附 | 其他代理本轮实测报告 | 可读作「该失败非 A/B 引入」——**但全量仍不通过**。**不可读作前端门禁完成或全绿**：基线同样红说明它是既有失败，不是放行依据 |

#### 0.2.4 Python 3.15（§13.1 的探查进展，**不是**兼容性结论）

- **本轮拿到的 3.15 是 rc2 的标准 GIL 构建**，**不是** free-threaded 构建。（报告原文事实。）
- **requirements 钉版 `pandas==2.3.3`（`requirements.txt:9`）在 cp315 上无 wheel，安装失败。**（报告原文事实；钉版版本号已按仓库 `requirements.txt` 核对一致。）
- 因此本轮跑出数字的那个环境**不是 requirements 钉版环境**：改用**替代 `pandas 3.0.6`** 后全量为 **1 failed / 1571 passed / 5 skipped / 34 deselected**（退出码未随附）。
- **该结果不得称 3.15 正式版兼容。** 三条独立理由，任一即足够：① 解释器是 **rc2**，不是正式版；② 依赖集是**替代 pandas 3.0.6**，与 `requirements` 的钉版**不一致**，跑的是另一套依赖；③ 结果里**仍有 1 failed**，其失败项与成因**未随报告归因**。
- 附带一条**推论**（本稿标注为推论，**不属于报告证据**）：因为该构建是标准 GIL 构建，**任何只在 free-threaded 构建上成立的能力都不能由它承载验证**。这直接限制了 §13.2 lazy import 的可验证面，见 §0.2.5。

#### 0.2.5 native explicit lazy（§13.2）

- **状态：blocked / needs-verification，尚未实施。** 本轮**没有**为 lazy import 写任何代码，**没有**任何测量结果可登记。
- 阻塞来源如实登记：**3.15 的 rc2 标准 GIL 构建不能承载 free-threading 侧的验证**（§0.2.4 末条，本稿标注为推论），叠加 §0.2.4 的 rc2 / 依赖不一致 / 仍有 1 failed 三项，**当前没有任何可用的验证靶场**。
- 因此 §13.2 的排期理由（用户明示的「与 3.15 升级分开立项」）**不变，且本轮得到加强**：不仅风险要分开，**验证环境本身尚不具备**。**不得**把 lazy import 写成进行中、已实现、或已验证。

#### 0.2.6 前端资源一致性（`frontend/dist` ↔ `primer3/web_assets`）

> **来源声明**：本小节中「**27 files changed**」与 **exit 0** 两项来自**其他代理在 `/tmp` 影子副本上执行 `node scripts/sync-web-assets.mjs`（Node 24.12.0）后的报告**。**该影子副本现已不存在**（`ls -lt /tmp` 为空输出，exit 0），因此那一次的原始输出**无法再复读、无法复算**。**本稿文档同步者没有在主工作树执行过该脚本。**

| 事实（按报告原文） | 退出码 | 证据性质 | **不可读作** |
|---|---|---|---|
| `/tmp` 影子副本上 `node scripts/sync-web-assets.mjs`（Node 24.12.0）→ **exit 0**，报告称 **27 files changed** | **0** | 其他代理本轮实测报告（**影子副本**） | **不可读作资源门禁通过。** 脚本 exit 0 只说明 `rmSync` + `cpSync` 走完；门禁的后半段 `git diff --exit-code -- primer3/web_assets` **未随报告执行**，且影子副本的产物**从未落回主工作树**。报告**未随附**其「27」的计数基准（按新增 / 删除 / 修改中的哪一类统计） |
| 真实内容变化包含：**`GenomeWorkspace` chunk +111 B**、**`PrimerDesignPage` chunk +51 B**、**index 入口变化** | 未随附 | 报告事实 | 不可读作「只是哈希改名、无实质内容变化」——两个 chunk 的**字节数确实增加**；亦不可读作「A/B 因此已验证」，构建产物差异不含任何验证含义 |

**本稿同步者的只读复核（与上表分开记，不是上表的复跑）**：以下数字由本轮文档同步者在主工作树**只读**取得（命令与退出码见 §11.3 末第二条）：

- `diff -rq frontend/dist primer3/web_assets` → **49 条差异条目** = **24 个 chunk 仅存在于 dist** + **24 个 chunk 仅存在于 `web_assets`** + **1 个同名文件内容不同**（`index.html`）。两棵树**各 37 个文件**（`assets` 35 + `static` 1 + `index.html` 1）。
- **字节口径与报告完全一致**：`GenomeWorkspace` dist 35215 B / `web_assets` 35104 B → **+111 B**；`PrimerDesignPage` dist 186973 B / `web_assets` 186922 B → **+51 B**。**这两项可视为对报告的独立佐证**（仅这两项，不含「27」）。
- `index.html` 的差异**仅在入口一处**：`<script type="module" crossorigin src="/assets/index-CWye8-WX.js">`（dist）对 `…/index-DVUUc4AO.js`（`web_assets`），即**入口 chunk 的内容哈希改名**，无其他行差异。
- **同名文件中只有 `index.html` 内容不同**；字体（`static`）与全部同名共享 chunk **逐字节相同**。
- **计数口径必须分开**：报告的「27」与本稿只读核对的「49」**口径不同**，且报告未随附其基准。**两者不得相加、不得互相替代**，本稿也**不判定**其中任何一个有误。

**成因（按时间戳与字节口径登记，非逐文件归因）**：

- `frontend/dist` 的 mtime 为 **2026-10-11 20:56**，而 A/B 涉及的五个前端源文件 mtime 为 **2026-10-10 22:20–22:24**——**dist 晚于 A/B 源码**，即工作树里这份 dist 是**当前在途、未提交**的 A/B 源码的构建产物。
- `frontend/dist/` 由 `.gitignore:42` 忽略（`git check-ignore -v` 确认，exit 0），**未被跟踪**；`primer3/web_assets` 有 **37 个被跟踪文件**，且当前 `git status --porcelain -- primer3/web_assets` 为**空输出**。
- 脚本实现（`scripts/sync-web-assets.mjs`）是 `rmSync(target, { recursive: true, force: true })` 之后 `cpSync(source, target, { recursive: true })`——即**先删掉整个跟踪目录，再整体重写**。

**结论（必须原样带入验证记录）**：

1. **两侧差异来自未提交的 A/B 源码构建**，不是同步脚本缺陷，也不是 Primer3 打包或后端问题。**逐文件归因仍未完成**（见 §11.3 新增条目），本稿只按时间戳与字节口径登记该成因。
2. **直接同步会把在途产物写入跟踪目录。** 在 A/B 尚未通过独立质量审查与前端全量门禁的当下，于主工作树执行该脚本，等于以约 49 个路径的规模改写 `primer3/web_assets`，让「在途实现」与「已验收产物」落进同一个提交。**本轮没有执行这一步**，`web_assets` 保持干净（§8 写范围也本就把它列为禁改项，§8.3 口径不变）。
3. **因此不得声称资源门禁通过。** AGENTS.md 的前端门禁是 `npm run build` → `node scripts/sync-web-assets.mjs` → `git diff --exit-code -- primer3/web_assets`；本轮只完成了 build（exit 0，§0.2.3），**后两步在主工作树从未执行**。影子副本上的 exit 0 与 27 files changed **不是主工作树的对账结果**，读作门禁通过是把「复制成功」误当作「两侧一致」。
4. **复跑顺序（前置条件，不是可选项）**：先完成 A/B 的独立质量审查与前端全量门禁（§11.3）→ 再在主工作树执行 sync → 记录 `git diff --exit-code` 的**退出码与差异路径数**。在此之前，资源门禁**既无通过证据、也不具备取得通过证据的条件**。

### 0.3 本轮实际门禁执行证据（2026-10-11，退出码已落定）

> **来源声明（务必连同本节一起读）**：本节是**本轮实际执行门禁的输出**，与 §0.1（2026-10-10 实施报告转录）、§0.2（2026-10-11 其他代理报告转录）**分属不同来源**。§0.3 的每行都带**退出码**，是本稿第一次有退出码的后端证据；§0.1/§0.2 的多行退出码仍是「未随附」。**三节数字不得相加、不得互相替代**——它们的运行点与解释器可能不同。
>
> **运行对象**是**当前未提交工作树**（HEAD 仍为 `0d7c117fa9952b169eb7941de79fa89668fddc0e`，`git status --porcelain=v1` 为 8 个 `M` + 本文件 `??`，本轮未执行 checkout / reset / stash）。**因此 §0.3 的后端数字是对「C 已实施的工作树」的验证，不是对基线 `0d7c117` 的验证。**
>
> **环境（记录时核对，exit 0）**：`.venv/bin/python -V` = **Python 3.14.8**；`/usr/local/bin/node --version` = **v24.12.0**——即 §10.1 声明的目标环境。

#### 0.3.1 后端（Python 3.14.8，目标环境）

| 事实 | 退出码 | 判定 | **不可读作** |
|---|---|---|---|
| **合并定向**（C 触及的两个测试文件合并一次运行）→ **35 passed + 1 warning** | **0** | 通过 | **不可读作后端全量通过**。35 是**两个文件的定向子集**：与 §0.2.1 的 `24 passed`（`test_feature_store.py`）+ `11 passed`（`test_repeat_annotation_api.py`）**算术一致**（24 + 11 = 35），但本轮**未核对**它是否与那两次为同一运行 |
| **默认参数** `ruff check primer3 tests` → **`All checks passed!`**，0 findings | **0** | 通过 | **不可读作** lint 已覆盖前端（前端 lint 另见 §0.3.2）；**也不可抹去** §0.2.2 记录的同机默认调用 **exit 101** 资源 panic——**本轮这一次 exit 0 是单次观测，不等于该路径已稳定**（§11.3 保留该风险条目） |
| **后端全量** → **1576 passed / 1 skipped / 34 deselected / 1 warning** | **0** | 通过 | **不可读作**「§0.2.1 首轮 2 failed 的成因已知」——本轮 exit 0 **没有解释**那 2 项为何消失；也**不可读作** §0.1 的 `1571` 已被推翻或替代（§13.1 第 2 条） |

**skip 的归因（本轮核对到行）**：那 **1 skipped** 是既有 opt-in 用例，**不是本轮新增的跳过**，也不是「跳过了一条失败」：

- 用例 `test_real_4gib_genome_validates_at_target_throughput`，`tests/test_p1_fasta_validator_equivalence.py:370`（`def`），**跳过调用在 `:378`**：`pytest.skip("set PRIMER_REAL_GENOME_TIMING=1 to time the real 4 GiB genome")`。
- 它是**真实 4 GiB 基因组的端到端计时**（读运行中服务拥有的目录），**需显式设 `PRIMER_REAL_GENOME_TIMING=1` 才运行**，docstring 明确写「Skipped by default so the gate does not re-read 4 GiB …」。**因此门禁默认口径下它永远不执行，且这与本轮改动无关。**

**34 deselected 的归因（本轮核对到行）**：来自 `pyproject.toml:83` 的 `addopts = "-m 'not legacy'"`，marker 定义在 `pyproject.toml:85`（`legacy: archived pre-v1 compatibility contract; not part of the supported release API`）。**因此 34 项是被 `-m` 取消选择的既有 legacy 用例，与本轮改动无关，不计入通过也不计入失败。**

**本轮新增的一条口径核对（推论，非报告原文）**：1576 与 §0.1 基线 1571 的差额为 **+5**，与 C 新增的用例项数吻合——`test_feature_store.py` 新增 **4 个用例项**（三个函数，其中 `@pytest.mark.parametrize("track", ["repeat", "te"])` 的那条占 **2** 项）与 `test_repeat_annotation_api.py` 新增 **1 个**（§4.5），合计 **5**。**本稿只登记这一算术一致性**，**不据此断言**差额已被逐项归因，也不改动 §0.1/§10.1 中「1571 属 C 实施前基线」的定性。

**1 warning 的处置**：合并定向与全量各报 **1 warning**，**很可能是同一条**（本轮**未取其原文、未判定其性质**）——既不记为已知无害，也不记为新回归。与 §0.2.1 那条「warning 原文未随附」的缺口是**同一条**未闭合项，**不是新问题、也不是已解决**。

#### 0.3.2 前端（Node 24.12.0，目标环境）

| 事实 | 退出码 | 判定 | **不可读作** |
|---|---|---|---|
| **全量 test** → **564 passed / 1 failed** | **1** | **不通过** | **不可读作前端门禁通过或全绿。** 唯一失败用例是 `frontend/src/shared/components/layout/HeaderCompressed.review.test.jsx:330`，即多成员 plain gzip 场景里 `const alert = await screen.findByRole("alert")`（用例自 `:322` 起，断言 `STRINGS["header.sequenceFileMultiMemberGzip"].en`）——**与 §0 记录的 Node 24 `DecompressionStream` 引擎差异是同一处失败，不是新失败** |
| **lint** | **0** | 通过 | 不代表测试或 build 通过 |
| **build** | **0** | 通过 | **不代表 `primer3/web_assets` 已对账**（同步子任务未执行，见 §0.3.3） |

**关于这 1 项失败，本轮只登记到「以下这一层」为止**：

- **静态事实（已核对，exit 0）**：该失败用例所在文件**不在本轮 8 个改动文件之列**——`git status --porcelain -- frontend/src/shared/components/layout/HeaderCompressed.review.test.jsx` 为**空输出**，其 mtime 为 **2026-09-27 17:27**，**早于** A/B 源文件的 2026-10-10 22:21–22:24。
- **因此可以说**：这是一个**HEAD 已存在、本轮未改动**的测试文件里的失败。**但不能说**「它在基线上同样失败」——那需要**在独立 worktree 上检出 HEAD 基线再跑一次对照**。
- **该对照本轮未执行（子任务未执行）**，且**不得在主工作树执行**：主工作树有 8 个未提交改动，做基线对照需要 stash / checkout / reset，会覆盖在途实现。**这是「未提交修改保护」的直接约束**，不是可选项。
- 在该对照完成之前，§11.3「前端全量不通过」这一条**维持不变**；§0.2.3 记录的「HEAD 基线同一处失败」是**另一份报告的口径**，**不与本轮互相替代**。

#### 0.3.3 前端资源同步 `sync-web-assets.mjs` — **子任务未执行**

- **本轮在主工作树没有执行 `node scripts/sync-web-assets.mjs`，也没有执行 `git diff --exit-code -- primer3/web_assets`。该子任务未执行。**
- 因此 **`primer3/web_assets` 的同步在本轮之后仍然未验证**：既有证据仍只有 §0.2.6 那份 **`/tmp` 影子副本上的 exit 0 / 27 files changed**（影子副本已不存在、原始输出不可复读），以及本稿此前的**只读**差异核对（49 条差异条目、两侧各 37 个文件）。
- **`primer3/web_assets` 本轮保持干净**：`git status --porcelain -- primer3/web_assets` 为**空输出**（exit 0），`git ls-files primer3/web_assets | wc -l` = **37**。
- **不执行的理由不变**（§0.2.6 结论第 2/4 条）：脚本先 `rmSync` 整个跟踪目录再重写；在 A/B 未提交、且前端全量门禁**本轮仍然 exit 1** 的当下于主工作树执行，等于把在途产物写进 37 个被跟踪文件。**build exit 0 不是提前执行的理由。**
- **补做的前置条件不变**：A/B 独立质量审查 → 前端全量门禁 → 再执行 sync → 记录 `git diff --exit-code` 的退出码与差异路径数。

---

## 1. 目标与非目标

### 目标

1. 让上下文面板的悬浮/钉住详情在**基因组身份**与**注释快照修订号**变化时释放，不再把上一条记录的描述挂在新窗口上。
2. 让同名条目在**删除确认对话框**里仍可区分，使「行 aria-label / 删除按钮 aria-label / 确认文案」三处共用同一身份标识函数。
3. 记录一项已复现的后端区域过滤缺陷的最小修复设计。**已获所有者增补批准，并已实施于当前工作树（未提交）**；运行时门禁与独立审查未完成（见 §4、§11.3）。
4. 收口 `plan.md` 的状态/编号/PR 合并记录与 10 月 10 日记录，并把 `remaining-gaps.md` 中已被既有测试证伪的 BED 行改为如实状态。

### 非目标

- 不修改任何科学判据：Tm 模型、3′ 规则、评分常数、默认参数一律不动（AGENTS.md 硬约束）。
- 不改坐标体系口径：本稿所有区域谓词都是既有 1-based 闭区间语义的复制，不引入新换算。
- 不拦截、不自动重命名同名基因组条目（既有产品决策，见 `context-panel-simplify-name-conflict-sidebar-2026-10-10.md`）。
- 不新增依赖、不改后端响应 schema、不动 `primer3/web_assets`。
- 不改 `docs/README.md` 索引登记（交给后续文档 owner 统一处理，见 §5.3）。
- 不做前端全量门禁与后端全量门禁的「已完成」声明；本稿只声明实际跑过的项。

### 兼容性边界

| 面 | 承诺 |
|---|---|
| `GenomeContextPanel` 既有调用方 | 新 prop（实现命名为 `scopeKey`，设计稿原写 `scope`）有默认值 `null`，缺省时行为与当前完全一致（现有 3 个测试文件不改一行即可继续通过） |
| 同 scope 内的钉住语义 | 完全保留：点击图上元素打开、对话框内部点击不关、点空白图关闭、翻页不丢（同 T06 与跨页用例） |
| `GenomeLibraryPanel` 文案 | 名称唯一时删除确认文案**逐字节不变**；`aria-label` 与 `title` 保持同步 |
| `GET /genomes/{id}/features` | 工作项 C 已获批、**并已实施于当前工作树（未提交）**；修复后 `track=repeat/te` 且带 `start/end` 但无 `seqid` 时 `total`/`total_pages` 会变小（这正是修复内容本身），详见 §4.4。**口径更正（2026-10-11 门禁执行轮）**：原文「工作树上的修复**尚未经任何运行时验证**（后端 pytest / ruff 未跑）」**已过期**——本轮已取得**带退出码**的运行时证据（合并定向 **35 passed + 1 warning / exit 0**、后端全量 **1576 passed / 1 skipped / 34 deselected / 1 warning / exit 0**、默认 ruff **exit 0**，§0.3.1）。**但结论不变**：**已提交的基线 `0d7c117` 仍带着缺陷**；**独立质量审查未开始**、**未登记调用方排查未完成**（§11.2/§11.3），因此**仍不得读作「契约问题已关闭」** |
| 数据库/持久化 | 无 |

---

## 2. 工作项 A — 上下文面板的 scope 身份（已批准）

### 2.1 现状与缺陷

**行号口径**：本小节描述的是**基线提交 `0d7c117`（A 实施前）**的「现状」，行号取自该基线。当前工作树中同一段代码已随 A 移位（`scopeKey` 引入后，该 `useEffect` 位于 `GenomeContextPanel.jsx:644-647`，依赖数组末尾追加了 `scopeKey`）——即缺陷**已在工作树内被修复**，此处保留的是修复前的原样记录，不是当前状态。

`frontend/src/features/primer-design/GenomeContextPanel.jsx:631-634`（**基线 `0d7c117` 的行号**）：

```jsx
useEffect(() => {
  setHoverInfo(null)
  setPinnedInfo(null)
}, [context?.seqid, context?.start, context?.position])
```

钉住/悬浮详情（`:597-598` 的 `hoverInfo` / `pinnedInfo`；同样为**基线 `0d7c117`** 的行号，当前工作树为 `:605-606`）描述的是**某一条注释记录**。这条记录的身份有四个维度，而 effect 只观察了三个：

| 维度 | 是否被观察 | 所有者（行号为基线 `0d7c117`；`PrimerDesignPage.jsx` 这两处在当前工作树未移位） |
|---|---|---|
| 窗口 `seqid` / `start` / `position` | 是 | `context` prop |
| 基因组身份 `selectedGenomeId` | **否** | `PrimerDesignPage.jsx:692` |
| 注释快照修订号 `contextAnnotationRevision` | **否** | `PrimerDesignPage.jsx:915` |

**可触发的真实场景**：注释重发布（P2-j 的 `annotation_revision` 变化）——类型下拉与行数据已按新快照刷新，详情卡仍写着**旧快照**的那条记录。**该缺陷已实测复现**：窗口与坐标完全不变，`annotation_revision` 变化后新行已经出现，而旧的 pinned 详情**不消失**。这是本项修复的真缺陷。

### 2.1.1 genome 切换场景的更正（原叙述不成立）

本稿早期版本把「切换模板基因组、坐标不变时详情卡挂上一个基因组的记录」写成与注释重发布同级的**已复现 owner 缺陷**。**该叙述不成立，现更正**：

- `useGenomeRegionWindow`（`frontend/src/shared/api/hooks.js:546-565`）**没有 `placeholderData`，也没有 `keepPreviousData`**。query key 随 `genomeId` 变化，切换瞬间 `contextData` 变为 `undefined`，`context?.seqid` 由 `"chr1"` 变为 `undefined`——**既有坐标释放规则当场触发**，详情会被释放。
- 因此 genome 切换**不存在**「三项依赖全等、effect 不触发、详情滞留」的路径。修复前后的 genome 切换行为一致。
- 结论：本次改动对 genome 维度是**契约加固**（让释放条件显式、不再依赖「中间态恰好是 `undefined`」这一间接路径），**不是修复一个已复现的 owner bug**。不得把它记为缺陷复现。

### 2.1.2 覆盖范围的诚实边界

- **repeat / TE 轨道的 revision 未纳入 scope key。** `contextAnnotationRevision` 只取自参考注释目录（`contextFeatureTypes?.annotation_revision`）；repeat 是另一份存储、有自己的 revision，**本项有意不覆盖**，登记为**已知非目标**。若将来 repeat 也要独立释放，需另设一项。
- **「目录加载完成释放一次」（`null` → 具体 revision）是边界条件，不是实测可达的用户场景。** 它在数学上必然产生一次 scope 变化（见 §2.4 末行、§9.1），但**本轮未构造出真实可达的复现**，不得写成「已观测到的用户可感知变化」。

面板本身**看不见**这两个事实——它没有 genome id，也不消费修订号。让组件去猜等于在组件里复制一份查询身份，那种副本迟早与真正的查询身份分叉。

### 2.2 设计数据流

```
PrimerDesignPage.jsx（当前工作树行号）
  selectedGenomeId      (line 692, watch("genome_id"))
  contextAnnotationRevision (line 915, contextFeatureTypes?.annotation_revision || null)
        │
        │  → 一个可比较的标量 scope key（inline，line 924）
        ▼
  <GenomeContextPanel scopeKey={genomeContextScopeKey} … />     (line 1950 起，scopeKey prop 在 line 1952)
        │
        │  props 传递（不新增请求、不新增状态、不改渲染）
        ▼
  GenomeContextPanel.jsx:644-647（当前工作树；基线同段为 :631-634）
  useEffect(..., [context?.seqid, context?.start, context?.position, scopeKey])
        │
        ▼
  setHoverInfo(null) / setPinnedInfo(null)
```

**边界**：请求发起、缓存身份、渲染都留在 owner；面板只做「scope 变了 → 我手上这份描述作废」。面板不新增任何 hook 之外的职责，也不自己算 scope。

### 2.3 最小改动（设计）→ 实际落地形态

设计稿原写三条；实施后的真实形态如下（差异逐条登记，不做粉饰）：

| # | 设计稿写法 | 实际落地 |
|---|---|---|
| 1 | `GenomeContextPanel.jsx` 默认值区新增 `scope = null` | 新增 **`scopeKey = null`**（prop 改名，`scope` 过于宽泛） |
| 2 | 依赖数组**前置** `scope` | **追加到末尾** `[…context?.position, scopeKey]`。语义等价：effect 不关心顺序 |
| 3 | `PrimerDesignPage.jsx` 新增**具名 memo** | **未加 memo、未导出纯函数**。直接在 `PrimerDesignPage.jsx:924` 内联一行（当前工作树行号；基线 `0d7c117` 该处无此行） |

scope key 的实际算式（`PrimerDesignPage.jsx:924`，当前工作树行号）：

```jsx
const genomeContextScopeKey = JSON.stringify([selectedGenomeId || null, contextAnnotationRevision || null])
```

关于**为什么没有 memo**：`useEffect` 的依赖按 `Object.is` 比较。`JSON.stringify(...)` 对同样的两个标量输入**每次渲染都返回逐字节相同的字符串**，即字符串字面量比较下的 `Object.is` 为真——它本身就是稳定标量，无需 `useMemo` 包裹。多包一层 `useMemo` 在这里不增加任何稳定性保证，只增加一处可失效的缓存。

**关键的安全性质**：`JSON.stringify` 产出的是**原始字符串**，不是每次新造的对象或数组。若当初按原设计传入 `[id, rev]` 这样的数组，`Object.is` 每次为假，effect 会在每次渲染后清空，钉住功能当场失效——这正是 §2.5 T-A2 要守的防线。

> 设计稿 §2.6 曾推荐「导出纯函数 + `useMemo` + 在 `PrimerDesignPage.test.jsx` 单测该函数」。**该推荐未被采用**，理由与替代守卫见 §2.6。

### 2.4 行为矩阵（回归判据）

**行号口径**：表内两处引用的是**基线提交 `0d7c117`** 在 `GenomeContextPanel.test.jsx` 中的行号（`:672-699` / `:267-270`）。A 的新增用例全部**追加在文件尾部**（当前工作树的第三个 `describe` 起于 `:824`，其说明注释自 `:815` 起，未插入既有断言中间），仅文件头部多了 3 行导入，因此同两处在当前工作树为 `:675-702` / `:270-273`。

| 变化 | scope | seqid/start/position | 期望 | 理由 |
|---|---|---|---|---|
| 同 scope 内点图上元素 | 不变 | 不变 | 打开详情 | 既有行为 |
| 同 scope 内点对话框内部 | 不变 | 不变 | 保持打开 | 既有 T06（`GenomeContextPanel.test.jsx:672-699`） |
| 同 scope 内点空白图 | 不变 | 不变 | 关闭 | 既有 T06 |
| 同 scope 内翻页 | 不变 | 不变 | 钉住保留 | 既有跨页用例（`:267-270`） |
| 换染色体/窗口 | 不变 | **变** | 释放 | 既有行为，本稿不变 |
| 换基因组（两库都叫 chr1，窗口不变） | **变** | 中间态变 `undefined` | **释放** | **更正**：修复前既有坐标规则已释放（§2.1.1），本项为契约加固，非新修复 |
| 注释重发布（revision 变） | **变** | 不变 | **释放** | 本稿新增，**已实测复现**（§2.1） |
| 注释目录加载完成（`null` → 具体 revision） | **变** | 不变 | **释放** | 边界条件，**未实测可达**；见 §2.1.2 与 §9.1 |
| repeat / TE 注释重发布 | 不变 | 不变 | **不释放** | **已知非目标**，repeat 有独立 revision 未纳入 key（§2.1.2） |

### 2.5 最小回归要求

`GenomeContextPanel.test.jsx` 追加（沿用既有 `rerender` 写法）。实施时 prop 名已由 `scope` 改名为 `scopeKey`：

- **T-A1 scopeKey 改变释放**：pin → rerender 新 `scopeKey`、同 `context` → `queryByRole("dialog")` 为 null。
- **T-A2 scopeKey 不变保留**：pin → rerender **完全相同**的 props（仅换无关 props 制造重渲染） → dialog 仍在。这条是防线：防止有人把 scope key 写成每次渲染新值。
- **T-A3 基因组身份维度**：`scopeKey` 从 g1 变 g2、revision 不变 → 释放（证明 genome 进了 key）。
- **T-A4 修订号维度**：`scopeKey` 从 rev1 变 rev2、genome 不变 → 释放（证明 revision 进了 key）。
- **T-A5 既有坐标维度不回归**：`scopeKey` 不变、只改 `context.position` → 释放。
- **T-A6 默认值兼容（既有回归，保留而非新建）**：**这条不是新增用例。**「完全不传 `scopeKey` 时，既有 T06 与既有坐标释放用例全部照旧通过」指的是**既有断言本身原样通过**，实施中保留为既有回归覆盖。把它列在本表只是登记它被覆盖，不是一次新增。

### 2.6 owner 传值的集成守卫 — 原推荐未采用，替代方案已落地

设计稿原判断：写范围限定为 `GenomeContextPanel.jsx` / `PrimerDesignPage.jsx` / `GenomeContextPanel.test.jsx`，「这三个文件里放不下真正的 owner 守卫」，因此**推荐**导出纯函数 `contextPanelScopeKey(id, rev)` 并在 `PrimerDesignPage.test.jsx` 单测它，据此要求把该文件并入写范围（§8.1 增补项、§12 O3）。

**实施结果与该推荐不同，如实登记**：

| 项 | 原推荐 | 实际 |
|---|---|---|
| 导出纯函数 | 要 | **未导出**（无具名函数，无默认导出的辅助符号） |
| `useMemo` 包裹 | 要 | **未用**（`JSON.stringify` 对同输入已稳定，见 §2.3） |
| `PrimerDesignPage.test.jsx` 增补 | 要 | **未改动该文件**，写范围**未扩大** |
| owner 守卫位置 | `PrimerDesignPage.test.jsx` | **`GenomeContextPanel.test.jsx`** 内的第三个 `describe`（`PrimerDesignPage hands the context panel a real scope`，当前工作树 `:892`，含 1 条用例） |

**替代守卫的做法（真实 owner 守卫，不是替身）**：在 `GenomeContextPanel.test.jsx` 里渲染**真 `PrimerDesignPage`**，外套真 `QueryClientProvider`（`retry: false`、`gcTime: Infinity`），只把**运输层** `apiClient.get` 换成 spy 返回可控夹具。这是原判断中「成本远高于修复本身」的那条路，但它同时证明了 `PrimerDesignPage` 真的算了 scope key 并传下去——**单测一个纯函数做不到这一点**。夹具在注释里写明了理由：面板能看到的只有它自己那份详情，页外的东西看不见。该 `describe` 为**追加在文件末尾的第三个块**（当前工作树 `:892` 起），未插入既有 `describe` 内部。

**该守卫复现并守住的是注释 revision 路径**（窗口不变、revision 变、新行出现而旧 pinned 不消失），即 §2.1 认定的真缺陷。它**没有**、也不声称守住 genome 切换路径——那条路径修复前就已正常（§2.1.1）。

---

## 3. 工作项 B — 同名条目的删除确认身份（已批准）

### 3.1 现状与缺陷

**行号口径**：本小节描述的是**基线提交 `0d7c117`（B 实施前）**的「现状」，表中行号取自该基线。修复已在当前工作树内落地（§3.3 给出实施后的位置），此处保留的是修复前的原样记录，不是当前状态。

`frontend/src/features/genome/GenomeLibraryPanel.jsx` 三处需要条目身份（**行号为基线 `0d7c117`**）：

| 位置 | 现状（基线） | 是否带区分符 | 当前工作树对应行 |
|---|---|---|---|
| 行 `aria-label` | `:105` `displayName + disambiguator` | 是 | `:123` |
| 删除按钮 `aria-label` / `title` | `:130-131` `t("genome.libraryDelete", {name}) + disambiguator` | 是 | `:148-149` |
| 删除确认 `ConfirmDialog description` | `:150` `t("genome.libraryDeleteConfirm", { name })` | **否** | `:168`（已修） |

缺陷：两个同名条目各自带删除按钮，屏幕阅读器与键盘用户能靠行标签和删除按钮标签区分，但**按下之后弹出的确认框写着「将删除「Run A」…」**——两条确认文案完全相同。此时用户已失去第二个区分维度，而这是不可撤销操作（`genome.libraryDeleteConfirm` 文案本身写明「此操作不可撤销」）。

识别函数已在 `:96-101` 逐行内计算（基线行号；当前工作树在 `.map()` 内为 `:116-119`），`ConfirmDialog` 在 `.map()` 之外（基线 `:147-153`；当前工作树 `:165-171`），因此它拿不到那个值——这是**结构位置**造成的，不是逻辑漏写。

### 3.2 设计数据流

**行号口径**：下图标注为**基线提交 `0d7c117`** 的行号（`row map` `:89-137`、`ConfirmDialog` `:147-153`、行 aria `:105`、按钮 aria/title `:130-131`、description `{name}` `:150`）。当前工作树中，文件顶部新增了 22 行身份函数（`:13-34`），`.map()` 内的内联块也被改写，因此下方各处在当前工作树的位移并不相同——**逐处对应见 §3.1 表的最后一列与 §3.3**（§6.2 的同一批行号亦为基线口径）。

```
row map (:89-137)          ConfirmDialog (:147-153)
        │                          │
        └──────►  entryIdentity(genome, t)  ◄─────┘
                     return { displayName, entryId, conflicted, disambiguator, label }
                                │
                  label = displayName + disambiguator
                                │
        ┌───────────────────────┼───────────────────────┐
        ▼                       ▼                       ▼
   行 aria (:105)      删除按钮 aria/title (:130-131)   description 的 {name} (:150)
```

**关键事实**：`pendingDelete` 存的是整个 `genome` 对象（基线 `:132 setPendingDelete(genome)`，当前工作树 `:150`），已含 `genome_id` 与 `name_conflict`。因此**不需要新增状态、不需要改 payload、不需要额外请求**——确认框在 `.map()` 之外只是渲染位置问题，不是数据不可得问题。

### 3.3 最小改动（设计）→ 实际落地形态

把 `:96-101` 的四行提取为模块级函数，与 `isReference`（`:12`）同层。**行号口径**：`:96-101` 与 `deleteFailureText` 的 `:20-28` 是**基线 `0d7c117`** 的位置；当前工作树中 `isReference` 仍在 `:12`，`deleteFailureText` 已下移至 `:42-48`，四个新函数占据 `:14-34`。

**实际没有落成单一的 `entryIdentity(genome, t)` 返回对象**，而是拆成四个平级的小函数（`GenomeLibraryPanel.jsx:14-34`，当前工作树行号），语义等价、粒度更细：

| 实际函数 | 对应设计稿字段 | 实际算式 |
|---|---|---|
| `genomeEntryName(genome)` | `displayName` | **`genome?.name \|\| genome?.genome_id \|\| ""`** |
| `genomeEntryId(genome)` | `entryId` | `String(genome?.genome_id \|\| "").slice(0, 8)` |
| `genomeEntryDisambiguator(genome, t)` | `conflicted` + `disambiguator` | `name_conflict === true` 时给 ` · <id>`，否则 `""` |
| `genomeEntryLabel(genome, t)` | `label` | `genomeEntryName + genomeEntryDisambiguator` |

**回退链的诚实口径**：`name || genome_id || ""` 是**原先 `:150` 那行内联回退的真实算式**，本项把它原样提到模块级函数里，**没有改变任何一个输入的输出**。特别地，`name` 为空字符串时回退到 `genome_id`、两者皆空时得到 `""`——三种情形与修复前逐字一致，并有专门用例覆盖（`GenomeLibraryPanel.nameConflict.test.jsx` 的「falls back to the entry id when the entry carries no name」）。

**删除对象未改**：`setPendingDelete(genome)` 仍存**整个 genome 对象**（当前工作树 `GenomeLibraryPanel.jsx:150`；基线为 `:132`），确认框在 `.map()` 之外仍能拿到 `genome_id` 与 `name_conflict`。没有新增状态、没有改 payload、没有第二份真相源——B2 方案的缺点未被引入。

三处消费 `label`（括号内为**基线行号 → 当前工作树行号**）：

- 行 `aria-label`：仅当 `conflicted` 时给 `label`（**保持 `:105` 的条件式（现 `:123`）**，唯一名当前是 `undefined`，不改成显式名字）。
- 删除按钮：`t("genome.libraryDelete", { name: label })`，同时供 `aria-label` 与 `title`，保持 `:130-131`（现 `:148-149`）的同步关系。
- 确认 `description`：`t("genome.libraryDeleteConfirm", { name: genomeEntryLabel(pendingDelete, t) })`（现 `:168`），`pendingDelete` 为 null 时经 `?.` 仍回落到原来的 `""`。

**唯一名的原文不变**：`conflicted === false` ⇒ `disambiguator === ""` ⇒ `label === displayName` ⇒ 渲染结果与现状逐字节相同。i18n 键（`frontend/src/shared/lib/i18n.jsx:906-911`）一个都不动。

### 3.4 最小回归要求

`GenomeLibraryPanel.nameConflict.test.jsx` 追加（第二个 `describe`：`GenomeLibraryPanel deletion confirmation`）：

- **T-B1 两条同名确认文案互异**：渲染两条同名条目 → 点第 1 个删除 → 记录 `dialog.textContent` → 取消 → 点第 2 个 → 断言两段文案不相等。**必须真的走两次点击**，不能只断言函数返回值（既有 `new Set(labels).size` 断言读的是 DOM，这次要读对话框）。两次点击由 `confirmationText(index)` 夹具封装（点删除 → 读 dialog → 点取消），保证两条条目可独立触达。
- **T-B2 确认文案仍指明不可撤销**：断言对话框同时含条目身份与 `libraryDeleteConfirm` 的原文片段（防止重写文案时丢掉身份或丢掉「不可撤销」）。
- **T-B3 唯一名逐字不变**：用 `sole(...)` 渲染 → 打开确认 → 断言 description **等于** `t("genome.libraryDeleteConfirm", { name: "Reference" })` 的原文（`exact` 相等，不是 `match`）。
- **T-B4 既有 4 条断言不回归（既有回归，保留而非新建）**：**这条不是新增用例。** 既有 4 条（`adds no disambiguator…` 等，现 `:52-90`；基线时为 `:39-77`）原样通过，其中「唯一名不加任何区分符」（现 `:85-90`，基线 `:72-77`）是本项最直接的护栏。实施中它们保持一字未改；本表登记的是「它们被保留为回归护栏」这一事实。

实施时另加两条设计稿未列的用例，均为设计稿已述语义的直接落地，不扩大范围：**回退链**（条目无 name 时确认文案回落到 `genome_id`，见 §3.3）与**删除指向不变**（确认第 2 条后 `onDeleteGenome` 只被调用一次且参数是该条目的 `genome_id`，防止命名改动意外重指向删除目标）。

---

## 4. 工作项 C — repeat/TE 轨道区域过滤（**已获所有者增补批准，已实施于当前工作树，未提交**）

### 4.1 缺陷

**行号口径**：本小节描述的是**基线提交 `0d7c117`（C 实施前）**的缺陷原样，引用行号取自该基线。修复已在当前工作树内落地（§4.4 给出实施后的位置），此处保留的是修复前的原样记录，不是当前状态。

`primer3/web/services/genome_service.py:1696-1699`（**基线 `0d7c117` 的行号**）：

```python
stream_repeat_page = seqid is None and feature_type is None and normalized_track in {"repeat", "te"} and not include_ancestors
features = ((feature, ("repeat", None)) for feature in self._iter_unscoped_repeat_features(genome_id)) if stream_repeat_page else self._iter_annotation_features(
    genome_id, feature_type, seqid, region_start, region_end, annotation_track,
)
```

`stream_repeat_page` 为真时走 `_iter_unscoped_repeat_features`（基线 `:1653-1659`，当前工作树同为 `:1653-1659`——该函数未改；逐条 `yield from iter_feature_json`，不经分区、不做区域过滤）。而 `get_features` 的主循环（基线 `:1706-1732`，当前工作树因新增 7 行而为 `:1706-1739`）**没有任何区域谓词**——它只有 `seqid`、`strand`、长度与 `search` 过滤。

对照：参考轨道在 `_iter_annotation_features:1629`（基线与当前工作树同为 `:1629`，位于插入点之前，未移位）有 1-based 闭区间 overlap 谓词

```python
if region_start is not None and region_end is not None and (f_end < region_start or f_start > region_end):
    continue
```

结果：**同一条 `?track=repeat&start=&end=` 请求，加 `seqid` 正确、不加 `seqid` 把全基因组所有染色体的记录都算进来**。`total`/`total_pages` 一并失真，分页与页控件随之失真。

### 4.2 复现（exit 0，**产出物属于 C 实施之前的代码状态**）

复现脚本自包含，`/tmp/repro_repeat_region.py`，`.venv/bin/python`（Python 3.14）执行。**下列输出是 C 实施之前跑出的历史复现记录**（等价于基线 `0d7c117` 的 `get_features`）：C 现已实施于当前工作树（§4.4），在当前工作树上重跑该脚本**不会再得到这组输出**。因此本节输出只证明缺陷曾经存在，**既不代表当前行为，也不能充当 C 的验证证据**（C 的运行时门禁见 §11.3）。

```python
import json, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, ".")
from primer3.web.services.genome_service import GenomeService

tmp = Path(tempfile.mkdtemp())
genome_dir = tmp / "genome"; genome_dir.mkdir()
features = [
    {"feature_id": "chr1-repeat", "seqid": "chr1", "type": "repeat_region", "start": 150, "end": 220},
    {"feature_id": "chr9-repeat", "seqid": "chr9", "type": "repeat_region", "start": 9901, "end": 9950},
]
(genome_dir / "repeat_features.json").write_text(json.dumps({"features": features}), encoding="utf-8")
svc = GenomeService(upload_repo=SimpleNamespace(
    genome_dir=lambda _g: genome_dir, get_genome_dir=lambda _g: genome_dir))

scoped = svc.get_features("g", seqid="chr1", region_start=100, region_end=300,
                          page=1, page_size=50, annotation_track="repeat")
print("SCOPED  (seqid=chr1):", [(i["seqid"], i["start"], i["end"]) for i in scoped["items"]], "total=", scoped["total"])
unscoped = svc.get_features("g", region_start=100, region_end=300,
                            page=1, page_size=50, annotation_track="repeat")
print("UNSCOPED(stream path):", [(i["seqid"], i["start"], i["end"]) for i in unscoped["items"]], "total=", unscoped["total"])
unscoped_te = svc.get_features("g", region_start=100, region_end=300, page=1, page_size=50, annotation_track="te")
print("UNSCOPED te        :", [(i["seqid"], i["start"], i["end"]) for i in unscoped_te["items"]], "total=", unscoped_te["total"])
```

输出：

```
SCOPED  (seqid=chr1): [('chr1', 150, 220)] total= 1
UNSCOPED(stream path): [('chr1', 150, 220), ('chr9', 9901, 9950)] total= 2
UNSCOPED te        : [('chr1', 150, 220), ('chr9', 9901, 9950)] total= 2
```

`REPRO_EXIT=0`。窗口 `100..300` 返回了 `chr9:9901..9950`。

### 4.3 可达性的诚实口径

- **可达**：公开端点 `GET /genomes/{id}/features`（`primer3/web/api/v1/genome.py:505-517`，其中 `alias="start"` / `alias="end"` / `alias="track"` 在 `:514-518`）的参数组合允许这一情况，任何 API 客户端都能触发。
- **当前 UI 未观测到**：前端所有 repeat 轨道调用都带 `seqid`——`PrimerDesignPage.jsx:932-933`（**基线 `0d7c117`** 的行号；当前工作树因 A 在 `:924` 插入一行而移位至 `:941-942`，`track: "repeat"` 与 `seqid: contextRequest?.seqid` 两行内容不变），以及 `RepeatPagination.integration.test.jsx:84-86`、`PageSize.integration.test.jsx:54-57`、`hooks.test.jsx:236` 的夹具（这三个测试文件未被本轮改动，行号未移位）。
- 因此本项定性为**API 契约缺陷**，不是当前界面上的已观测故障。不夸大为「界面会显示错数据」。

### 4.4 最小修复（**已批准；已实施于当前工作树，未提交**）

在 `get_features` 主循环内，**复用 `:1711-1712` 已算出的 `f_start`/`f_end`**，插入与 `:1629` 逐字相同的谓词，位置在长度过滤（`f_len = f_end - f_start + 1`，当前工作树 `:1720`）之前（本段行号均为**当前工作树**行号，基线 `0d7c117` 中该处为 `:1713` 的长度计算）：

```python
if region_start is not None and region_end is not None and (f_end < region_start or f_start > region_end):
    continue
```

**实际落地形态（工作树审阅，2026-10-11）**：设计稿的三条要求**逐条兑现，无偏差**。

| 设计要求 | 实际 |
|---|---|
| 插入 `get_features` 主循环 | 已插入，`genome_service.py:1713-1719`（**5** 行注释 + 谓词 + `continue`），谓词本体在 **`:1718`** |
| 谓词与 `:1629` 逐字相同 | 是——两处表达式文本完全一致（`:1629` 参考轨道、`:1718` 主循环） |
| 复用已算出的 `f_start`/`f_end`，不重新解析 | 是——谓词紧接在 `:1711-1712` 的解析之后，**没有新增任何解析路径** |
| 位置在长度过滤之前 | 是——`:1718` 之后才是 `f_len = f_end - f_start + 1`（`:1720`）与 `min_length` 判定（`:1724`） |
| 不改 `_iter_unscoped_repeat_features` | 是——该函数**一行未动**，名字与 docstring 仍是「unscoped」 |
| 改动限于 `get_features` | 是——`genome_service.py` 全文件 **+7/-0**，无其它方法被触碰 |

新增的 5 行注释（`:1713-1717`）记录了复用理由（两条路径共用同一 overlap 规则、不引入第二套换算），未引入新逻辑分支。全文件 `+7/-0` 与「5 行注释 + 谓词 + `continue`」逐行对得上。

保持不变的：

- **流式内存上限**：仍是同一个生成器 + `iter_feature_json`，谓词只是 `continue`，不物化任何列表。
- **排序**：`sort_repeat_page = not stream_repeat_page and …`（`:1702`）在流式路径上本就为 `False`，不受影响。
- **分页**：`total` 只统计通过谓词的记录，`offset`/`limit`/`page` 计算不变。

刻意**不动** `_iter_unscoped_repeat_features`（`:1653-1659`）：它的名字与 docstring 就是「unscoped」，且 `tests/test_p1_genome_dir_no_litter.py:261` 直接调用它；把过滤塞进去会让那个函数的契约与名字相反。过滤属于**查询层**。

复用 `f_start`/`f_end` 而不重新解析：不引入新的解析路径。该路径上 `int()` 无 try/except（对比 `:1624-1628` 有），这是**既有**行为，本稿不扩大也不缩小它。

**响应契约变化——已发生，且只发生在无 `seqid` 的组合上**：当 `track=repeat/te`、带 `start`/`end`、**不带 `seqid`** 时，`total`、`total_pages`、`has_more` 现在按窗口内记录计数（§4.2 复现出的错误数字已不复存在）。这是修复本身，不是副作用。

- **当前 UI 不受影响**：前端所有 repeat/TE 轨道的调用都带 `seqid`（§4.3：`PrimerDesignPage.jsx:941-942`，即基线的 `:932-933`，及三个集成测试夹具），而带 `seqid` 时谓词与既有 `seqid` 过滤叠加、不改变已正确的结果。因此**没有任何现存界面调用方会看到数字变化**。
- 变化只对**不传 `seqid` 的 API 客户端**可见——那正是缺陷方。任何依赖旧（错误）数字的消费者会看到差异，属预期。
- 本项仍定性为 **API 契约缺陷修复**，不是界面故障修复（§4.3 的口径不变）。

**本轮的验证边界**：以上为对工作树改动的**审阅**，不是运行结果。**口径更新（2026-10-11 门禁执行轮）**：审阅部分不变，但「C 的运行时门禁未跑」这句**已过期**——本轮 C 已取得**带退出码**的运行时证据（合并定向 **35 passed + 1 warning / exit 0**、后端全量 **1576 passed / 1 skipped / 34 deselected / 1 warning / exit 0**、**默认参数** ruff **exit 0**，§0.3.1）。**这段文本本身仍是代码审阅的产物**：它不因门禁通过而变成运行时结论。**仍未闭合的是**：1 条 warning 的性质、§0.2.1 首轮 2 failed 的成因、默认 ruff 的负载依赖风险，以及 §11.2 的**未登记调用方排查**（全量 exit 0 **不覆盖**该项）。

### 4.5 回归要求（**已批准；已随修复一并施工**）

**实际落地（工作树审阅，2026-10-11）**：两个文件都动了——设计稿标为「首选」与「可选」的各一条**都已完成**，且都比设计稿描述得更细。

#### `tests/test_feature_store.py`（+104）— 首选项已完成，条数多于设计稿

设计稿写「紧邻既有 `:244-265` 的流式用例新增**一条**」。实际新增的是**一个共享夹具 + 三条用例**，紧邻既有 `:244-265`（`test_unscoped_repeat_query_streams_only_the_requested_page`）之后：

| 新增 | 位置 | 覆盖的设计要求 |
|---|---|---|
| `_window_repeat_service(monkeypatch, tmp_path)` | `:268` | 夹具。**确实复用了反物化桩**——`monkeypatch.setattr(service, "_load_annotation_features", …throw AssertionError("whole repeat store must not be materialized"))`，因此三条用例都测的是流式快路径，不是整库物化的另一条路径 |
| `test_unscoped_repeat_query_keeps_only_records_overlapping_the_window` | `:298` | 设计稿的核心断言「region `100..300` 只回 `chr1:150..220`；`total` 只计重叠」。**`@pytest.mark.parametrize("track", ["repeat", "te"])` 覆盖 repeat 与 te 两条轨道** |
| `test_unscoped_repeat_window_pagination_counts_only_matching_records` | `:322` | `total`/`total_pages`/`has_more` 描述窗口而非整库：两页分页 + 空窗口（`total == 0`、`total_pages == 0`） |
| `test_unscoped_repeat_query_without_region_keeps_whole_genome_pages` | `:353` | **反向守卫**：不带 region 时全基因组分页仍成立（`total == 6`、两页），防止谓词被误写成无条件生效 |

夹具的边界数据比设计稿更严：除窗口内的 `inside` 外，还有**恰好触边**的 `touches-left-edge`（`50..100`）与 `touches-right-edge`（`300..400`）——1-based 闭区间语义下二者**仍算重叠**，断言因此直接锁住口径；另有 `ends-before-window`（`10..99`）与 `starts-after-window`（`301..390`）各差一基被排除，以及跨染色体的 `other-chromosome`（`chr9:9901..9950`），即 §4.2 复现出的那条越界记录。

#### `tests/test_repeat_annotation_api.py`（+63）— 可选项已完成

设计稿标为「可选」，实际已加 `test_features_endpoint_filters_unscoped_repeat_track_to_the_requested_window`（`:253`），并**遵守了设计稿的硬要求**：`monkeypatch.setattr(genome_api, "get_genome_service", …)` 换成**真 `GenomeService`**（而非该文件既有的 `_AnnotationService` 桩），因此断言的是真实端点行为。

该用例走 `GET /api/v1/genomes/genome-1/features` 带 `start=100&end=300&track=repeat` 且**不带 `seqid`**，并对 `track=te` 重复同一断言（确认 TE 别名到达同一条无 scope 路径），另加 `page=1&page_size=2` / `page=2` 两页断言 `total`/`total_pages`/`has_more`。注释里写明了它与既有 `test_feature_route_forwards_repeat_track_alias` 的分工——后者只验证路由转发参数，看不到服务层对参数做了什么。

#### 本节的验证边界

以上是**代码审阅**结论，不是运行结果：

- **口径更新（2026-10-11 门禁执行轮）**：以下是**代码审阅**结论，审阅本身仍不是运行结果。上一轮「本轮未复跑任何命令」的限定**到此结束**——本轮已取得**带退出码**的运行时证据（§0.3.1）：C 的两个测试文件**以文件级调用合并跑一次** → **35 passed + 1 warning / exit 0**；后端全量 → **1576 passed / 1 skipped / 34 deselected / 1 warning / exit 0**；**默认参数** `ruff check primer3 tests` → **exit 0（`All checks passed!`）**。§0.2 那两条「退出码未随附」的记录仍是**历史口径**，本轮已补上退出码。
- **仍然未验证**：① **1 条 warning 的原文与性质**——本轮仍**未取其原文**，既不记为已知无害，也不记为新回归（与 §0.2.1 同一缺口）；② §0.2.1 **首轮 2 failed 的成因仍未归因**——本轮一次 exit 0 不解释它；③ **默认 ruff 的负载依赖风险**——同机默认调用曾 exit 101，本轮 exit 0 是单次观测；④ **1576 与 1571 的 +5 差额只做了算术核对**（与 C 新增的 5 个用例项一致），**未逐项归因**。
- **既有流式用例的回归：原判「仍未被确认」已由本轮证据闭合。** 本轮的合并定向是**文件级调用**（`pytest tests/test_feature_store.py tests/test_repeat_annotation_api.py`），exit 0、35 passed —— 文件级调用会收集并运行这两个文件的全部用例，因此 **`test_feature_store.py:244-265`（`test_unscoped_repeat_query_streams_only_the_requested_page`）在本次运行中确实被执行且未失败**。**这不是间接推断**（不再依赖「夹具复用同一反物化桩」那种推理）。**两点限定**：① 35 是两个文件的合计数，**本轮未随附按文件的拆分**，24 + 11 的分拆属算术一致（§0.3.1）；② 该结论只覆盖**这两个文件**的既有用例，**不覆盖**其余 1576 − 35 项——那些由后端全量的 exit 0 覆盖，**两者是互补而非替代**。

---

## 5. 工作项 D — 文档收口（纯文档，无代码）

### 5.1 `plan.md` 的四处落后（逐处带行号）

| # | 位置 | 现状 | 应改为 |
|---|---|---|---|
| D1 | `plan.md:539` | `## 17.` 直接跟在 `:531` 的 `## 15.` 之后，**§16 整节缺失** | 补齐缺失的 §16，或重编号使其连续。**编号如何处理需所有者定**，本稿不擅自重排既有节号 |
| D2 | `plan.md:501`（§12）、`:511`（§13，PR #1）、`:521`（§14，PR #14）、`:539`（§17） | 四节全部记为「未合并/发布」「待验收」 | 与 `main@0d7c117`（领先 `cnb/main` 7 个提交）对齐。**合并与否只能按实际仓库状态写**，本轮未查询远端 PR，一律按未验证登记 |
| D3 | 全文 | 无任何 2026-10-10 记录 | 补一节，收口 10-10 的 8/9/10 三轮（见 `docs/README.md:3`、`:5`、`:7`、`:9`） |
| D4 | `plan.md:4`（状态头） | 锚在「2026-09-26 状态复核」，以 3.8.5 门禁为基线 | 仓库版本已是 3.9.0（`frontend/package.json` `version` = `3.9.0`）。更新时**只更新事实，不改科学判据口径** |

### 5.2 公开 Release 事实 — 不得改写为已发布

`docs/README.md:80` 与 `plan.md:531`（§15）已记录：GitHub Actions 自 2026-09-25T16:20Z 起因账户计费被拦截，v3.8.4/v3.8.5 便携包与 GitHub Release 未产出，最新已发布 release 为 v3.8.3。

**本轮未做任何网络查询，公开 Release 的当前状态属未验证。** 文档收口时保持 `未验证` / 沿用既有记载，**不得**改成「已发布」「发布成功」，也不得因为本地版本号是 3.9.0 就推断 Release 已产出。§15 已写明的失败/回滚口径（失败则保持原已发布最新版、绝不假称发行成功）继续有效。

### 5.3 `docs/optimization/remaining-gaps.md` 的 BED 行已被证伪

`:93`（P1 表）与 `:201`（索引行）称 BED「仍缺直接坐标语义回归」，证据指向 `bed_parser.py` / `gff_parser.py:104-147`。

**证伪证据**（既有测试，非本轮新增）：

| 测试 | 断言内容 |
|---|---|
| `tests/test_annotation_parsers.py:7-23` `test_parse_bed_converts_half_open_coordinates_once` | BED 0-based 半开 → 内部 1-based 闭区间，且长度语义正确：`chr1 0 10` → `(1, 10)`、`chr1 10 20` → `(11, 20)`，两条长度均为 10 |
| `tests/test_annotation_parsers.py:26-43` `test_annotation_dispatch_preserves_bed_coordinate_contract` | 经 `parse_annotation_file` 分发后契约不丢失：`chr7 99 101` → `start=100, end=101` |
| `tests/test_feature_store.py:181-182` | 端到端到 API 结果：`BED [149, 220) is normalized to the same 1-based inclusive bases 150..220`，并断言返回记录的 `(start, end) == (150, 220)` |

**证据等级须如实写**：上述定向子集已跑通（53 项 / 48 项子集），**不等于全量门禁在该基线通过**——全量未由本轮执行。

因此该行应从「开放/缺回归」改为**已闭环（定向测试覆盖）**，并保留一条限定：全量门禁在该基线的结果未验证。「证伪」指的是「缺口不存在」，**不是**「全量已跑」。

### 5.4 `docs/README.md` — 本稿不动

索引登记（`docs/README.md:164-203` 的优化文档表 + 顶部轮次块）由后续文档 owner 统一处理，不在本稿写范围内。本稿只在此声明移交，不代改。

---

## 6. 替代方案（简）

### 6.1 工作项 A

| 方案 | 评价 |
|---|---|
| **A1（推荐）owner 显式传 `scopeKey` 标量（已采用，实名 `scopeKey`）** | 面板不猜查询身份；改动 2 文件 3 处；缺省行为与现状逐字一致；新增依赖项只是多一个，不改动原有三项 |
| A2 面板内部读 context/QueryClient 自行推断 | 否决。面板会去复制 `useGenomeFeatures` 的查询身份，那种副本必然与真正发请求的身份分叉——这正是 P2-j 当初埋的同类坑 |
| A3 每次收到新 `features`/`repeatFeatures` 就清空 | 否决。会连带清掉「翻页后仍钉住同一条记录」的既有语义，破坏 §2.4 的第 4 行 |

### 6.2 工作项 B

| 方案 | 评价 |
|---|---|
| **B1（推荐）提取身份函数，三处共用（已采用，落为 `genomeEntry*` 四函数，见 §3.3）** | 单一事实源；`pendingDelete` 已含全部所需字段；唯一名文案零变化 |
| B2 `setPendingDelete` 时把算好的 label 一起存 | 可行但引入第二份状态，两个真相源；且 `pendingDelete` 已是完整对象，存冗余字段没有收益 |
| B3 只给 `description` 追加 hash，不动别处 | 否决。三个身份不一致正是缺陷本身；且 row 的 `aria-label` 条件式（基线 `:105`，现 `:123`）会被顺手改坏 |

### 6.3 工作项 C

| 方案 | 评价 |
|---|---|
| **C1（推荐）主循环加与 `:1629` 相同的 overlap 谓词** | 与参考轨道同一口径；流式/排序/分页不变；改动限于 `get_features` |
| C2 在 `_iter_unscoped_repeat_features` 内过滤 | 否决。函数名与 docstring 就是 unscoped；`tests/test_p1_genome_dir_no_litter.py:261` 直接调用它；把过滤下沉会让契约与名字相反 |
| C3 关闭 `stream_repeat_page` 快路径 | 否决。`tests/test_feature_store.py:244-265` 的反物化桩正是为这条快路径而立，关掉等于退回整库物化，与 P2 的内存结论相反 |

---

## 7. TDD 路线

- 路线：`auto`
- 决策：**off（skipped）**
- **更正**：本稿早期版本记为 `strict`，并援引「所有者已批准『先写失败测试』的做法（见 `docs/README.md:3`）」作为权限依据。**该推断已删除。** `docs/README.md:3` 是**上一轮（2026-10-10 轮次 10）事实记录的复述**，记的是那一轮实际怎么做；它不是、也未被引为对本项的 TDD 授权。**所有者本项的要求是批准 A/B/C 与文档收口，并未要求 strict TDD。** 把上一轮的实践记载读成本轮的流程授权，是本稿的一处凭空推断。
- 实际发生的顺序是**诊断性复现优先**：A 的注释 revision 缺陷先用真 `PrimerDesignPage` + 真 `QueryClient` + `apiClient.get` 运输接缝复现（新行出现、旧 pinned 不消失），随后才在 `/tmp` 影子副本上去掉接线确认**由 pass 转 fail**、接回后**恢复 pass**。这是 AGENTS.md「Prefer failing tests before fixes」与「不要仅凭静态扫描声称运行时行为」的**核实**动作，**属于验证纪律，不等于获得了 strict TDD 的授权**。两者不可互相冒充。
- 测试姿态（实际）：为每项改动补上覆盖其语义的回归用例；**不要求**每项都先落一条「修复前必然失败」的断言。
- 验证：定向子集按 §10.1 执行并记录退出码；全量门禁按 §0.1 的既有结果登记，**两个 Node 上均 exit 1，不声明前端门禁全绿**。**2026-10-11 门禁执行轮更新**：后端定向、全量、默认 ruff 三项**均已记录退出码**（§0.3.1）；前端全量**再次 exit 1**（564 passed / 1 failed，`HeaderCompressed.review.test.jsx:330`），**「不声明前端门禁全绿」这一条原样有效**。

**不受本节影响的硬约束**（TDD 路线如何设都不改变）：

- 不修改任何科学判据：Tm 模型、3′ 规则、评分常数、默认参数（AGENTS.md 硬约束，见 §1 非目标）。
- 不改坐标体系口径，区域谓词只是既有 1-based 闭区间语义的逐字复制。
- `not_screened` / `unavailable` / 截断 / 失败证据不得显示或记录为 "pass"。

---

## 8. 精确写范围

### 8.1 已批准并已实施（A、B）— **实施完成，待独立质量审查**

**这 5 个文件是本轮任务实现者的产出，当前工作树为 `M` 状态。实现完成 ≠ 已验收：独立质量审查未完成，因此不得声称 A/B 已 full-verified。**

| 文件 | 改动性质 | 实际落地 |
|---|---|---|
| `frontend/src/features/primer-design/GenomeContextPanel.jsx` | 新增 `scope = null` 默认 prop；依赖数组追加 `scope` | prop 实名为 **`scopeKey = null`**；依赖数组 `[…context?.position, scopeKey]` |
| `frontend/src/features/primer-design/PrimerDesignPage.jsx` | 新增 `contextPanelScopeKey` 纯函数 + memo；调用点前作为 prop 传入 | **无纯函数、无 memo**；当前工作树 `:924` 内联 `JSON.stringify([selectedGenomeId \|\| null, contextAnnotationRevision \|\| null])`；`:1952` 以 `scopeKey` 传入（组件调用起于 `:1950`） |
| `frontend/src/features/primer-design/GenomeContextPanel.test.jsx` | 追加 T-A1…T-A5（追加，不改既有断言） | 组件级 `describe`（4 条，含 T-A6 覆盖的既有回归）+ **owner 级 `describe`**（真 `PrimerDesignPage` 夹具，§2.6） |
| `frontend/src/features/genome/GenomeLibraryPanel.jsx` | 提取 `entryIdentity`；四处改为共用 | 拆为 `genomeEntryName` / `genomeEntryId` / `genomeEntryDisambiguator` / `genomeEntryLabel` 四个模块级函数（§3.3） |
| `frontend/src/features/genome/GenomeLibraryPanel.nameConflict.test.jsx` | 追加 T-B1…T-B3（追加，不改既有 4 条断言） | 第二个 `describe` 共 4 条（T-B1…T-B3 + 回退链；T-B4 为既有 4 条保留） |

**原「范围增补」已作废**：`frontend/src/features/primer-design/PrimerDesignPage.test.jsx` **未被修改，写范围未扩大**。原增补理由（§2.6「owner 守卫无处安放」）不成立——真实 owner 守卫改为落在 `GenomeContextPanel.test.jsx` 内，见 §2.6。§12 O3 随之关闭。

### 8.2 已批准并已实施（C）— **实施完成，后端门禁已取得退出码；待独立质量审查与未登记调用方排查**

**C 已于 2026-10-10 实施于当前工作树，三个文件均为 `M` 状态、尚未提交。** 实施者的工作范围与设计稿的批准清单**逐项一致，无越界**：除下列三个文件外，`primer3/` 与 `tests/` 其余部分一行未改。

| 文件 | 状态 | 改动性质 | 实际落地 |
|---|---|---|---|
| `primer3/web/services/genome_service.py` | `M` **+7/-0** | **仅** `get_features` 主循环一处谓词；不改 `_iter_unscoped_repeat_features`，不改其它方法 | 注释 `:1713-1717` + 谓词 `:1718-1719`，与 `:1629` 逐字相同；复用 `:1711-1712` 已解析的坐标（§4.4） |
| `tests/test_feature_store.py` | `M` **+104/-0** | 追加一条（复用 `:253-257` 的反物化桩） | 追加**一夹具（`:268`）+ 三用例**（`:298` parametrize repeat/te、`:322` 分页、`:353` 无 region 反向守卫）。设计稿写「一条」，实际三条，**均为追加，未改动既有 `:244-265` 的任何断言** |
| `tests/test_repeat_annotation_api.py` | `M` **+63/-0** | 可选追加；须换真 `GenomeService` 而非现有 `_AnnotationService` 桩 | 已追加 `test_features_endpoint_filters_unscoped_repeat_track_to_the_requested_window`（`:253`），`monkeypatch` 换真 `GenomeService`，走真实端点、**不带 `seqid`**（§4.5） |

**设计稿标为「可选」的那一项实际也做了**——`test_repeat_annotation_api.py` 不是待施工清单的一部分，是已完成的公开契约层回归。

**实施完成 ≠ 已验收**（与 §8.1 对 A/B 的同一口径）：

- 独立质量审查**未完成**（§11.3）。
- 后端**定向**与**默认参数 ruff** 已取得退出码（2026-10-11 门禁执行轮，§0.3.1）：合并定向 **35 passed + 1 warning / exit 0**、**默认参数** `ruff check primer3 tests` **exit 0**。§0.2 记录的那份「受限线程 `RAYON_NUM_THREADS=1` 下 exit 0」是**历史口径**，**不得**再作为「默认路径无证据」的依据。
- 后端**全量**亦已取得 **exit 0**（**1576 passed / 1 skipped / 34 deselected / 1 warning**，§0.3.1），且 skip / deselected 已核对到行。**§0.1 / §10.1 的 `1571 passed` 仍是 C 实施前的基线**，定位不变。**仍未闭合**：1 条 warning 的性质、§0.2.1 首轮 2 failed 的成因、默认 ruff 的负载依赖风险（§11.3）。
- 复跑命令见 §10.1，须记录退出码。
- C 属 cross-module 且改变公开响应数字，**须经 `ArchitectureReviewRequired`**（§11.2）；该要求不因「已实施」而消失。

**回滚单元**为 U3（§10.3）：`genome_service.py::get_features` + 两个测试文件整组还原；该路径无持久化副作用。因改动全部未提交，回滚等价于 `git checkout --` 这三个文件。

### 8.3 文档收口（D）

| 文件 | 改动性质 |
|---|---|
| `plan.md` | D1–D4：编号、PR 合并状态、10-10 记录、状态头 |
| `docs/optimization/remaining-gaps.md` | `:93` 与 `:201` 的 BED 行改为已闭环 + 限定语 |

**不在任何写范围内**：`docs/README.md`（交文档 owner）、任何科学参数文件、`primer3/web_assets/`、`frontend/dist/`。

---

## 9. 已接受后果与风险

1. **注释目录首次加载会释放一次钉住——但这是边界条件，不是已实测可达的用户场景。** `contextAnnotationRevision` 从 `null` 变为具体值本身就是 scope 变化，因此存在一次释放。方向是安全的（绝不展示属于一个正在被替换的快照的描述）。**口径更正**：本稿早期把它写成「用户可感知的行为变化」，那是**超出证据的断言**——本轮**未构造出真实可达的复现**（§2.1.2），它作为边界条件登记，不是已观测缺陷。
2. **工作项 C 会改变 API 的 `total`/`total_pages`。** 见 §4.4。**该变化已写入当前工作树的代码**（C 已批准、已实施、未提交）：就工作树而言，`track=repeat/te` + 带 `start`/`end` + 不带 `seqid` 的组合现在按窗口内记录计数。**但该变化未经任何运行时验证**（后端 pytest / ruff 未跑，§11.3），**已提交的基线 `0d7c117` 仍保持缺陷行为**，故不得读作「线上契约已修正」。
3. **前端门禁未完成：两个 Node 上全量都是 exit 1。** 见 §0.1。Node 24.12.0 为 564 pass / 1 fail（gzip 引擎差异），Node 26.10.0 为 470 pass / 95 fail（webstorage/jsdom）。**不得声称前端门禁完成或全绿。** Node 26 的失败处置**仍在探查中、未验证**（§0.1）。**补充（§0.2.3）**：本轮另有一份 Node 24 全量报告为 **1 failure、且 HEAD 基线 `0d7c117` 上同一处失败**（退出码与总计数未随附）——它把该失败定性为**既有、非 A/B 引入**，但**两份报告的计数不得合并，且都不构成放行**。**本轮复跑确认（2026-10-11 门禁执行轮）**：Node 24.12.0 全量 **564 passed / 1 failed / exit 1**，失败用例 `HeaderCompressed.review.test.jsx:330`（多成员 gzip）——**同一处失败、同一计数口径**。**该失败的基线对照仍需在独立 worktree 上复核**（§0.3.2 / §11.3：主工作树有 8 个未提交改动，做基线对照需 stash/checkout/reset，**本轮未做、也不得做**）。**前端 lint 与 build 本轮均 exit 0**，但**二者都不代表测试通过**。
4. **`remaining-gaps` 的 BED 行改为「已闭环」不代表全量门禁通过。** 见 §5.3。
5. **Node 26 全量前端测试的环境性失败已知**（`docs/README.md:11` 记载 vitest 2.1.9 在 Node 26 丢 `localStorage`）。跑全量前必须确认用的是哪个 Node，否则结论不可比。注：本轮实测 95 项与此前的 94 项为**同一类问题的不同计数**，不据此推断 Node 26 有回归。
6. **repeat / TE 的 revision 未纳入 scope key。** 已登记为已知非目标（§2.1.2），非遗漏。
7. **genome 切换维度不构成缺陷修复。** 该路径修复前即已正常释放，本次为契约加固（§2.1.1）。
8. **后端全量存在一次未归因的失败波动。** 3.14 上首轮 **2 failed**，其后两次各 1576 passed（§0.2.1）。**那 2 项为何消失没有已知解释**，因此既不能读作「已修复」，也不能假定它与本轮工作无关。这是一条**未归因的稳定性风险**，不是已关闭项。**本轮第四次运行（2026-10-11 门禁执行轮）为 exit 0**（**1576 passed / 1 skipped / 34 deselected / 1 warning**，§0.3.1）——**新增一次通过不等于波动消失**：该 exit 0 **没有解释**首轮那 2 项的成因，也**不能预测**它们是否复现。**风险维持原判，不因单次通过而关闭。**
9. **默认参数 ruff 在本机会以资源 panic 失败（exit 101）。** §0.2.2 记录的唯一 exit 0 来自 `RAYON_NUM_THREADS=1`。**后果：门禁命令的 exit code 取决于机器负载，而非仅取决于代码。** 后续任何「ruff 通过」的声明都必须注明是否受限，否则不可比、不可复现。**本轮更新（2026-10-11 门禁执行轮）**：**默认参数**（未加任何限制）已跑出 **exit 0 / `All checks passed!`**（§0.3.1），故「默认路径无通过证据」不再成立。**但本条风险不被撤销**：exit 101 是同机真实发生过的记录，**本轮这一次 exit 0 是单次观测**，**该路径在负载下是否稳定仍未验证**。
10. **3.15 与 lazy 的可用靶场缺失。** rc2 标准 GIL 构建 + `pandas` 钉版装不上 + 替代环境仍有 1 failed（§0.2.4），使 §13.1 与 §13.2 都无法取得可归因结论。**这是环境事实，不是代码事实**——本稿不据此对 3.15 或 lazy 作任何能力判断。

---

## 10. 验证、错误处理与回滚单元

### 10.1 验证命令（与 CI 同源，见 AGENTS.md）

**目标环境**：前端结论一律以 **Node 24.12.0** 为准；后端以 **Python 3.14.8** 为准。下表结果见 §0.1（转录自独立实施报告，本轮未复跑）。

```bash
# 前端定向（A、B）— 目标 Node 24.12.0
cd frontend
npm run test:run -- src/features/primer-design/GenomeContextPanel.test.jsx \
                       src/features/genome/GenomeLibraryPanel.nameConflict.test.jsx \
                       --pool=threads --poolOptions.threads.singleThread=true
npm run lint
npm run build

# 前端全量（须先声明 Node 版本；本机 Node 24.12.0 与 26.10.0 结论不同）
npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true

# 后端（C 已实施于当前工作树、未提交；以下是 C 落地后的定向/全量复跑与 ruff，退出码待记录）
.venv/bin/python -m pytest tests/test_feature_store.py -q
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m ruff check primer3 tests
```

**本轮实际状态（转录自独立实施报告，2026-10-10）**：

| 项 | 环境 | 结果 | exit |
|---|---|---|---|
| 前端定向全量（A、B 触及的全部文件） | Node 24.12.0 | **263 passed** | **0** |
| 前端新增/受影响用例 | Node 24.12.0 | **36 passed** | **0** |
| 前端全量 | Node 24.12.0 | 564 passed / **1 failed**（gzip） | **1** |
| 前端全量 | Node 26.10.0 | 470 passed / **95 failed**（webstorage/jsdom） | **1** |
| 后端全量 | Python 3.14.8 | **1571 passed / 1 skipped / 34 deselected**（**历史基线，C 实施前；现已过期，不可充当 C 的验证**） | **0** |
| 后端 ruff | Python 3.14.8 | 0 findings（同上，历史基线） | **0** |

**门禁判定**：前端**未完成**——两个 Node 上全量都 exit 1。定向 263 passed 与新增 36 passed 都是**子集**，不构成全量通过。§11.3 的未验证清单据此更新。

**本轮新增证据（2026-10-11，转录自其他代理报告，本稿未复跑）**——完整边界见 §0.2，逐行「不可读作」约束以 §0.2 为准：

| 项 | 环境/条件 | 结果 | exit | 判定 |
|---|---|---|---|---|
| 后端定向 `tests/test_feature_store.py` | Python 3.14 | **24 passed** | 未随附 | 定向子集，**非**全量门禁 |
| 后端定向 `tests/test_repeat_annotation_api.py` | Python 3.14 | **11 passed + 1 warning** | 未随附 | 定向子集；warning 原文未随附 |
| 后端 ruff | Python 3.14，**`RAYON_NUM_THREADS=1` 受限线程** | 无 finding 报告 | **0** | **仅在受限参数下成立**；默认调用曾 panic **exit 101** |
| 后端全量（3 次运行） | Python 3.14 | 首轮 **2 failed**；其后两次各 **1576 passed** | 未随附 | **不构成全量通过**：2 failed 成因未归因，skipped/deselected 未随附 |
| 前端 A/B 定向 | Node 24.12.0 | **36 passed**（用例集合未随附） | 未随附 | 定向子集；与 §0.1 的 263/36 是否同集**未判定** |
| 前端 lint | Node 24.12.0 | 通过 | **0** | 不代表 build/测试通过 |
| 前端 build | Node 24.12.0 | 通过 | **0** | 不代表 `web_assets` 已对账（同步只在 `/tmp` 影子副本上跑过，见 §0.2.6） |
| 前端资源同步 `sync-web-assets.mjs` | Node 24.12.0，**`/tmp` 影子副本** | 报告称 **27 files changed**（计数基准未随附） | **0** | **只是影子副本的一次复制，不是主工作树对账**；`git diff --exit-code -- primer3/web_assets` 未执行。**不可读作资源门禁通过**（§0.2.6） |
| 前端全量 | Node 24.12.0 | **1 failure**；HEAD 基线 `0d7c117` 上**同一处失败** | 未随附 | 既有失败、非 A/B 引入；**全量仍不通过** |
| 3.15 探查环境 | **rc2 标准 GIL**，`requirements.txt:9` 钉版 `pandas==2.3.3` **无 cp315 wheel 且安装失败**；改用替代 `pandas 3.0.6` | **1 failed / 1571 passed / 5 skipped / 34 deselected** | 未随附 | **不得称正式版兼容**（rc2 + 依赖不一致 + 仍有 failed） |

**默认 ruff 路径没有通过证据**：AGENTS.md 与 CI 的门禁命令是默认参数的 `python -m ruff check primer3 tests`，而本轮唯一 exit 0 来自 `RAYON_NUM_THREADS=1`。默认调用在本轮曾以资源 panic **exit 101**（§0.2.2）。复跑门禁时**必须显式记录是否受限**，否则 exit 0 不可比。

> **口径更正（2026-10-11 门禁执行轮）**：上一段所述「唯一 exit 0 来自受限调用」是**上一份报告时点的状态**。本轮**默认参数**的 `ruff check primer3 tests` 已跑出 **exit 0 / `All checks passed!`**（§0.3.1），故「默认路径当前没有通过证据」**不再成立**。**但两件事都保留**：① §0.2.2 记录的同机默认调用 **exit 101 资源 panic 是真实发生过的**，因此**「门禁退出码取决于机器负载而非仅取决于代码」这条风险未被本轮消除**；② 「显式记录是否受限」这条记录纪律**继续有效**，后续任何「ruff 通过」仍须注明条件。

那 1 skipped 是既有的 4 GiB 内存 opt-in 用例（需显式开关），**不是新增跳过**；34 deselected 同属既有配置。**本轮已把这两句核对到行**（§0.3.1）：skip 是 `tests/test_p1_fasta_validator_equivalence.py:370` 的 `test_real_4gib_genome_validates_at_target_throughput`、**跳过调用在 `:378`**（需 `PRIMER_REAL_GENOME_TIMING=1`）；34 deselected 来自 `pyproject.toml:83` 的 `addopts = "-m 'not legacy'"`、marker 定义在 `:85`。

后端数字是**迁移前的历史基线**，取自 **C 实施之前**的工作树状态——产出该数字的那一轮 `primer3/` 与 `tests/` 一行未变，因此 1571 passed 在当时的作用是「后端未被那一轮波及」的对照。**该说明现已不适用于当前工作树**：C 已实施，`genome_service.py`（+7）与两个测试文件（+104/+63）均为 `M`（§8.2），「后端一行未变」不再成立。故这两个数字**只能当作历史基线与待复核的对照**，**不得充当 C 的验证证据**，复跑（上一节命令）并记录退出码之前不得据其推断 C 未引入回归。那 1 skipped 是既有的 4 GiB 内存 opt-in 用例（需显式开关），**不是新增跳过**；34 deselected 同属既有配置。

`node scripts/sync-web-assets.mjs` + `git diff --exit-code -- primer3/web_assets` 仅在**产品代码有前端改动且跑过 build** 后执行。本轮前端产品代码有改动、build 已 exit 0，但**该同步在主工作树仍未执行**——它只在其他代理的 `/tmp` 影子副本上跑过一次（Node 24.12.0，exit 0，报告称 27 files changed，§0.2.6），而**该影子副本现已不存在**。

**本轮只读核对确认：两侧当前确实不一致，不是「同步已完成只是没提交」。** `frontend/dist` 与 `primer3/web_assets` 各 37 个文件，但有 **24 个 chunk 仅在 dist、24 个仅在 `web_assets`、`index.html` 同名而内容不同**；其中 `GenomeWorkspace` **+111 B**、`PrimerDesignPage` **+51 B**、index 入口为 `index-CWye8-WX.js` 对 `index-DVUUc4AO.js`——**与报告的字节数一致**（§0.2.6）。成因是 dist 为**未提交 A/B 源码**的构建产物（dist mtime 2026-10-11 20:56 晚于 A/B 源文件的 2026-10-10 22:20–22:24）。

**因此本条不得读作「资源门禁通过」**：脚本 exit 0 只代表复制完成，`git diff --exit-code` 未执行；且该脚本先 `rmSync` 整个跟踪目录再重写，**在 A/B 未提交状态下直接在主工作树执行，会把在途产物写入 `primer3/web_assets` 的 37 个被跟踪文件**——本轮**没有**执行，`web_assets` 经 `git status --porcelain` 确认仍为干净。正确复跑顺序见 §0.2.6 结论第 4 条。

**本轮实际执行（2026-10-11 门禁执行轮）——退出码已落定，与上面两张转录表分列**：完整边界见 §0.3。

```bash
# 后端合并定向（C 触及的两个测试文件并入一次调用）
.venv/bin/python -m pytest tests/test_feature_store.py tests/test_repeat_annotation_api.py -q

# 后端全量
.venv/bin/python -m pytest tests/ -q

# 后端 ruff（默认参数，未加 RAYON_NUM_THREADS 等任何限制）
.venv/bin/python -m ruff check primer3 tests

# 前端（Node 24.12.0）
cd frontend
npm run lint
npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true
npm run build
cd ..
```

| 项 | 环境/条件 | 结果 | **exit** | 判定 |
|---|---|---|---|---|
| 后端合并定向（两个 C 文件） | Python 3.14.8 | **35 passed + 1 warning** | **0** | 定向子集通过；**非**全量 |
| 后端全量 | Python 3.14.8 | **1576 passed / 1 skipped / 34 deselected / 1 warning** | **0** | **通过**。skip = `tests/test_p1_fasta_validator_equivalence.py:378` 的 opt-in 真实 4 GiB 计时；34 deselected = `pyproject.toml:83` 的 `-m 'not legacy'`（§0.3.1） |
| 后端 ruff | Python 3.14.8，**默认参数** | **`All checks passed!`**，0 findings | **0** | **通过**，且**不再只限于受限线程**。§0.2.2 的 exit 101 记录**保留**（同机默认调用曾 panic），故该路径的稳定性**未验证** |
| 前端 lint | Node 24.12.0 | 通过 | **0** | 不代表测试 / build 通过 |
| 前端全量 test | Node 24.12.0 | **564 passed / 1 failed**（`HeaderCompressed.review.test.jsx:330`，多成员 gzip） | **1** | **不通过。不得写成「前端门禁通过」** |
| 前端 build | Node 24.12.0 | 通过 | **0** | 不代表 `web_assets` 已对账 |
| 前端资源同步 | — | **未执行** | — | **子任务未执行**：主工作树的 `node scripts/sync-web-assets.mjs` 与 `git diff --exit-code -- primer3/web_assets` 本轮都没跑（§0.3.3） |

**因此本节口径更新如下**：**后端**定向、全量、默认 ruff 三项本轮**均取得 exit 0**——这是本稿第一次有退出码的后端证据，**此前「后端门禁无通过结论」「默认 ruff 未验证」两句的历史状态到此结束**。**前端仍不通过**（全量 exit 1），**资源同步仍未验证**（子任务未执行）。**A/B/C 的独立质量审查仍未开始**，故**不得**因后端三项 exit 0 就声称整体已验收。

本机可用的 Node：`/usr/local/bin/node` v24.12.0、`opencode` 环境 v26.10.0、`webdb` 环境 v26.8.2、`edta` 环境 v18.16.0。**没有** nvm。

### 10.2 错误处理

- **构建/测试失败**：停下，报出命令、退出码、失败用例名与输出原文；不做「顺手修掉无关失败」。既有 1 项 gzip 失败按 §0 登记为引擎差异，不计为本项回归，也不顺手改那条测试。
- **写范围外文件被改动**：停止并回滚该文件，不「既然已经改了」。
- **scope 依赖写成对象**：T-A2 会在 GREEN 阶段立刻失败（钉住被每次渲染清空），按失败处理，不放宽断言。
- **发现 C 的前提不成立**（例如某处确实依赖无 seqid 的全量 repeat 计数）：C 已实施，故此时的动作是**按 U3 整组回滚**那三个文件、停止其余工作，并回到本文件 §4 向所有者升级，而不是「不实施」。（该排查本身**尚未做**，见 §11.2/§11.3。）

### 10.3 回滚单元

| 单元 | 文件集合 | 回滚方式 |
|---|---|---|
| U1（工作项 A） | `GenomeContextPanel.jsx` + `PrimerDesignPage.jsx` + `GenomeContextPanel.test.jsx`（未含 `PrimerDesignPage.test.jsx`——该文件未改动，见 §8.1） | 整组还原；因新 prop 有默认值，单独还原组件亦可运行 |
| U2（工作项 B） | `GenomeLibraryPanel.jsx` + `GenomeLibraryPanel.nameConflict.test.jsx` | 整组还原；文案与现状逐字节相同，无残留状态 |
| U3（工作项 C，已实施于工作树、未提交） | `genome_service.py::get_features` + 对应测试 | 整组还原；该路径无持久化副作用。改动全部未提交，回滚等价于对这三个文件 `git checkout --`（本文件未做任何 checkout/reset/stash） |
| U4（工作项 D） | `plan.md` + `remaining-gaps.md` | 整组还原 |

A 与 B 之间无共享文件，可独立回滚。

### 10.4 TaskStartSnapshot

每个 Task 开始前由协调方记录一次：

```
TaskStartSnapshot
  task:        <A | B | C | D>
  git rev-parse HEAD          # 期望 0d7c117…
  git status --porcelain      # 基线时应为空；非空则先确认归属
  node --version              # 必须显式记录，决定前端结论可比性
  .venv/bin/python -V
  write_scope                 # §8 对应条目
  red_evidence                # 修复前失败用例名 + 退出码
```

**关于 `git status` 非空的处置（当前即处于此状态）**：本轮工作树的 5 个 `M` 前端文件与 `??` 的本设计文件，**全部是本任务实现者自己的产出**，不是使用者的 preexisting 改动。因此：

- 「工作树非空就不得开始」这条规则**不适用于本任务自己的改动**——它们是任务的一部分，不是外部污染。
- 反过来，**任何不属于上述清单的改动**（例如 13.1/13.2 的 Python 3.15 隔离探查若写入了仓库内文件）都必须先确认归属再处置。
- 判断依据是**归属**，不是「空/非空」这个布尔值。

**关于 `red_evidence` 字段**：§7 已更正 TDD 路线为 `off`，本任务不是「先落一条必失败的断言再改实现」。该字段记录的是**核实**过程中观察到的修复前行为（A 的真缺陷复现输出、影子副本上去掉接线后的 fail），不是 TDD 的 RED 阶段产物；两者不可混记。

提交边界：一个 Task 一个范围内提交，**整个 Task 复核并重新验证后才提交**。**本轮不提交**——前端全量门禁在两个 Node 上均 exit 1，且 A/B 的独立质量审查未完成，集成验证未收口，**不具备提交条件**。

---

## 11. 审查与未验证

### 11.1 架构复核

| 项 | 结论 |
|---|---|
| 新增 owner？ | **无。** A 不新增组件所有者，`scopeKey` 由既有 owner 传入；B 的 `genomeEntry*` 是模块级纯函数，无状态 |
| 新增/变更公开 API？ | A、B 无。C 会改变 `GET /features` 在特定参数组合下的 `total`（§4.4），故 **C 需 `ArchitectureReviewRequired`** |
| 兼容性分支 / fallback？ | **无新增分支。** A 走「追加依赖项」而非「旧路径保留 + 新路径」；B 走「统一函数」而非「条件式并存」。B 的 `name \|\| genome_id \|\| ""` 回退链是**原样搬移**，非新增回退 |
| 退役（retirement）？ | A、B 无退役项。C 已获批，`stream_repeat_page` 快路径**保留**（不是退役），其反物化保证仍由 `tests/test_feature_store.py:244-265` 守住 |
| 共享/核心影响？ | `genome_service.get_features` 是被多条轨道共用的查询入口，C 属 cross-module，需扩大验证（§10.1 后端全量） |

### 11.2 ArchitectureReviewRequired

**A、B：不要求。** 二者都是既有所有者内部的身份传递与函数提取，无新契约、无兼容分支、无退役项，改动面限于单组件与单文件。**但 A、B 的独立质量审查尚未完成**（§8.1），不得据此声称已 full-verified。

**C：要求。** 理由三条，任一独立成立：

1. `GenomeService.get_features` 是 reference / repeat / te 三条轨道与 `include_ancestors` 祖先闭包共用的查询入口，不是单轨道私有函数。
2. 该方法对一种参数组合的**响应内容**（`total` / `total_pages` / `has_more`）会改变，而不只是修一个内部漏判。
3. 修复的正确判据是「与参考轨道同一 overlap 谓词」，这等于把两条分叉路径合并到一个口径——属于查询契约收敛，须由所有者判定「是否还有未登记的、依赖当前无 seqid 全量计数的行为」。

所有者已作出该判定并**批准 C**。C 随后**已于 2026-10-10 实施于当前工作树、尚未提交**（§4.4/§8.2）。

**该要求不因「已实施」而关闭。** 当前状态如实登记为：

| 门槛 | 状态 |
|---|---|
| 所有者批准 | **已批准**（`ArchitectureReviewRequired` 的判定已作出） |
| 代码实施 | **已完成**，在工作树内、未提交 |
| §10.1 后端定向 + 全量 + ruff 复跑并记录退出码 | **本轮已取得退出码（2026-10-11，§0.3.1）**：合并定向 **35 passed + 1 warning / exit 0**、后端全量 **1576 passed / 1 skipped / 34 deselected / 1 warning / exit 0**、**默认参数** ruff **exit 0（`All checks passed!`）**。**这是运行时证据，首次具备退出码**。**仍未闭合**：§0.2.1 首轮 **2 failed 的成因未归因**（本轮 exit 0 未解释它）、1 条 **warning 原文未取**、默认 ruff 曾在同机 **exit 101** 的负载依赖风险仍在 |
| 独立质量审查 | **未完成**（§11.3） |
| 「是否还有未登记的、依赖当前无 seqid 全量计数的行为」的复核 | **未完成**。已知范围：前端所有 repeat/TE 调用**都带 `seqid`**（§4.3），故 UI 不受影响；未登记的调用方**未被系统性排查**。**后端全量 exit 0 不覆盖这一项**——全量测试验证的是既有契约下的行为，**不替代调用方盘点** |

**因此**C 的**后端运行时门禁三项已在 §0.3.1 落定**，但**不得**声称 C 已通过架构门禁或已 full-verified：`ArchitectureReviewRequired` 的**最后一项——未登记调用方排查——仍未完成**（§11.3），且 A/B/C 的独立质量审查未开始。§4.2 复现出的错误契约在当前工作树中已不成立，这一结论**现在同时有代码审阅与一次后端全量 exit 0 支撑**；但它**仍不能替代**未登记调用方的排查——后者是契约面盘点，不是测试通过与否的问题。

### 11.3 未验证清单（必须原样带入验证记录）

- **前端全量门禁未完成**：Node 24.12.0 为 564 pass / 1 fail（exit 1）、Node 26.10.0 为 470 pass / 95 fail（exit 1）。**没有任何一个 Node 给出全绿**，不得写成「前端门禁通过」。§0.2.3 另有一份 Node 24 全量报告（1 failure、HEAD 基线同一失败、退出码未随附）：它**未改变本条的判定**——前端全量依然未通过。
- **Node 26 下 95 项 webstorage/jsdom 失败的处置方案未验证**：另一 agent 正在探查受支持的关闭 webstorage 方案（加相应 flag）。该探查**正在进行（underway）、未出结论**，本稿不预写任何绿色结果（§0.1）。
- 工作项 A、B 的**独立质量审查**——未开始。实施完成 ≠ 已验收。
- 工作项 A、B 的**真实浏览器**呈现（注释重发布后详情是否如期消失、确认框换行与窄屏表现）——本轮无浏览器会话。注意：**genome 切换场景不是待验项**，该路径修复前即已正常释放（§2.1.1）。
- `HeaderCompressed.review.test.jsx` 在真实 Chrome 下多成员 gzip 的呈现——沿用 [goal-closeout-audit-and-gzip-test-2026-10-10.md](goal-closeout-audit-and-gzip-test-2026-10-10.md) 的记录，本轮未复测。
- 「注释目录首次加载释放一次钉住」的**真实可达性**——数学上必然，未实测可达（§2.1.2）。
- **repeat / TE 注释重发布不释放**这一已知非目标的处置——未决，留待后续独立项（§2.1.2）。
- 工作项 C 的 HTTP 端到端（真实 uvicorn/httpx 回环）——**未做**。新增的 `tests/test_repeat_annotation_api.py:253` 用例走的是 `TestClient` + 真 `GenomeService`，**仍不是真实 uvicorn 回环**，不能替代端到端。
- 工作项 C 的**定向 pytest 复跑、后端全量 `pytest tests/ -q`、后端 `ruff check primer3 tests`**——**原判「本轮（文档同步者）未执行，退出码未知」已于 2026-10-11 门禁执行轮被取代**：三项现均有退出码（合并定向 **35 passed + 1 warning / exit 0**、全量 **1576 passed / 1 skipped / 34 deselected / 1 warning / exit 0**、默认 ruff **exit 0**，§0.3.1）。**该取代只关闭「有无退出码」这一格**：1 条 warning 的性质、§0.2.1 首轮 2 failed 的成因、默认 ruff 的负载依赖风险**仍未验证**（见本节相应条目）。§0.1/§10.1 的 `1571 passed` 仍是 **C 实施前**基线，**其历史定位不变**，只是现在多了一条针对 C 实施后工作树的对照。
- 工作项 C 的**独立质量审查**——**未开始**。§4.4/§4.5 的落地形态是**代码审阅**结论（工作树 diff），不是验收。
- §0.1 / §10.1 记载的**后端门禁数字对 C 已失效**：`1571 passed / 1 skipped / 34 deselected` 与 ruff 0 findings 均取自 **C 实施之前**的 `primer3/` 与 `tests/`，其中「本轮后端原样」的说明现已不成立。复跑前**不得**引用它们，也不得据其推断 C 未引入回归。

**2026-10-11 第三轮同步后新增/修订的未验证条目**（本节原有条目全部保留，不因新证据而删除；以下每条都是「新证据到得了、但放行到不了」的位置）：

- **后端全量门禁仍无通过结论（原句；2026-10-11 门禁执行轮已部分取代，取代与未取代部分见本条末）**。§0.2 的 3.14 三次运行：首轮 **2 failed**，其后两次各 **1576 passed**。**2 failed 的成因未归因**——其自行消失没有已知解释，因此**不得**读作「已修复」；报告**未随附** skipped / deselected 计数，与 C 实施前基线（1571 / 1 skipped / 34 deselected）的差异**未逐项核对**；1576 与 1571 的差额**未被归因**到 C 的新增用例数。**门禁执行轮的推进**：本轮全量 **exit 0**（**1576 passed / 1 skipped / 34 deselected / 1 warning**，§0.3.1），skipped 与 deselected 已核对到行、差额 +5 与 C 新增的 5 个用例项**算术一致**。**仍未闭合**：① **首轮 2 failed 的成因依然未归因**——本轮一次 exit 0 **不能解释**它是否还会复现，该**稳定性风险不因单次通过而消除**；② **1 条 warning 原文未取**，性质未判定；③ 差额只做了**算术核对**，**未逐项归因**。
- **默认参数 ruff 未验证（原句；2026-10-11 门禁执行轮已取代其「无通过证据」部分，稳定性风险仍未闭合）**。唯一 exit 0 来自 `RAYON_NUM_THREADS=1` 的**受限调用**；默认（不受限）调用本轮曾以资源问题 panic、**exit 101**。CI/AGENTS.md 门禁走默认参数，该路径**当前无通过证据**（§0.2.2）。**门禁执行轮的推进**：默认参数已取得 **exit 0 / `All checks passed!`**。**仍未闭合**：**同机默认调用 exit 101 的记录不被抹去**——「门禁退出码取决于机器负载而非仅取决于代码」这条**稳定性风险未验证**；本轮只证明**这一次**默认调用通过，**不等于该路径已稳定**。后续任何「ruff 通过」的声明仍须注明是否受限。
- **C 定向用例的原样退出码与失败明细未随附（原句；退出码已由 2026-10-11 门禁执行轮补上，warning 原文仍未取）**。`test_feature_store.py` 24 passed、`test_repeat_annotation_api.py` 11 passed + 1 warning 的**退出码未随报告记录**（**门禁执行轮已补：合并定向 35 passed + 1 warning / exit 0**）；那 **1 条 warning 的原文未随附**，其性质**未判定**（既不记为已知无害，也不记为新回归）——**本轮仍未取其原文**，该缺口未闭合。
- **既有流式用例是否被 C 的定向回归覆盖，未确认（原句；已由 2026-10-11 门禁执行轮闭合）。** 原报告只给出文件级计数、**未随附**用例清单，故当时无法判定 `test_feature_store.py:244-265`（`test_unscoped_repeat_query_streams_only_the_requested_page`）是否在其中，且**不得**由「夹具复用同一反物化桩」间接推出。**闭合依据（不是间接推断）**：本轮的合并定向是**文件级调用** `pytest tests/test_feature_store.py tests/test_repeat_annotation_api.py` → **35 passed + 1 warning / exit 0**；文件级调用会收集并运行该文件的全部用例，故 `:244-265` **在本次运行中确实被执行且未失败**。**限定**：35 是两文件合计、按文件拆分未随附；本结论只覆盖这两个文件（§4.5）。
- **前端全量仍不通过。** §0.2 报告 Node 24 全量 **1 failure**，且 **HEAD 基线 `0d7c117` 上同一处失败**——这可读作「该失败非 A/B 引入」，但**基线同样红不是放行依据**，前端全量门禁依然未通过。
- **前端 A/B 定向的用例集合未判定。** 本轮报告的 **36 passed** 与 §0.1 的「263 passed 定向集」「36 passed 新增/受影响集」**是否同一集合未确认**（报告只给计数、集合未随附）。本稿**不合并、不去重**这三个数字。
- **`primer3/web_assets` 对账仍未执行（影子副本不算）。** §0.2 报告前端 `lint` 与 `build` 均 exit 0；同步脚本**只在 `/tmp` 影子副本上跑过一次**（其他代理报告，Node 24.12.0，**exit 0**，**27 files changed**，影子副本现已不存在，§0.2.6），**主工作树的 `node scripts/sync-web-assets.mjs` 与 `git diff --exit-code -- primer3/web_assets` 依然没有跑过**。本轮只读核对进一步确认两侧**确实不一致**（24 + 24 个 chunk 单边存在、`index.html` 同名而内容不同；`GenomeWorkspace` **+111 B**、`PrimerDesignPage` **+51 B**，与报告字节数一致）。**结论：资源门禁未通过、也未取得通过证据。**
- **Python 3.15 正式版兼容性：未验证，且不得声称。** 本轮拿到的是 **rc2 的标准 GIL 构建**（非 free-threaded）；`requirements` 钉版 `pandas==2.3.3` 在 cp315 上**无 wheel、安装失败**，改用替代 `pandas 3.0.6` 后全量为 **1 failed / 1571 passed / 5 skipped / 34 deselected**。**三项各自独立地否定了「正式版兼容」这个说法**：rc2 不是正式版、依赖集与钉版不一致、结果里仍有 1 failed 且**其失败项与成因未随报告归因**（§0.2.4）。
- **native explicit lazy：blocked / needs-verification，尚未实施。** 本轮**无代码、无测量**。阻塞来源：3.15 的 rc2 标准 GIL 构建不能承载 free-threading 侧验证（§0.2.4 末条，**本稿标注为推论，非报告证据**），叠加 rc2 / 依赖不一致 / 仍有 failed，**当前无可用验证靶场**。**不得**写成进行中或已验证（§13.2）。
- **§0.2 全部数字未被本轮文档同步者复跑。** 该节每一行都是转录自其他代理的报告，本稿未执行、未复算、未核对原文输出。
- 「是否还有未登记的、依赖**无 `seqid`** 全量 repeat/te 计数的行为」的排查——**未完成**（§11.2）。已确认的只有：前端所有 repeat/TE 调用都带 `seqid`（§4.3），因此 UI 不受影响。
- **Python 3.15 隔离环境已不存在，需重建**：§13.1 记载的探查环境 `/tmp/primer315-20261010T142717Z-614744` **已于本轮核对时确认不再存在**（`ls` 报 `No such file or directory`）。因此 3.15 上的一切结论——包括任何已记录的兼容性观察——**当前不可复核**，若要继续 3.15 升级**必须重建该环境**。在重建并复跑之前，**不得**声称 3.15 兼容性有任何进展或已被否定；§13.1「探查 underway」的表述在环境重建前不成立。
  - **与 §0.2.4 的区分（不可混记）**：§0.2.4 是本轮**另一个** 3.15 环境（rc2 标准 GIL、替代 `pandas 3.0.6`）的报告结果，其**环境标识未随报告提供给本稿**。它是**新证据**，不是对已消失环境的复核；上述「不可复核」的结论**继续有效**，不因 §0.2.4 而撤销。
- `node scripts/sync-web-assets.mjs` 同步与 `git diff --exit-code -- primer3/web_assets`——**在主工作树仍未执行**。**本条原句「前端有产品代码改动但未跑 build」已过期**：build 已 exit 0（§0.2.3），缺的正是同步与对账两步。现有证据只有 `/tmp` 影子副本上的一次运行（exit 0、27 files changed，§0.2.6），**不构成主工作树对账**。待补，且须在 A/B 独立质量审查与前端全量门禁**之后**进行（§0.2.6 结论第 4 条）。
- 公开 GitHub Release 的当前状态——**本轮零网络查询**，保持未验证（§5.2）。
- `plan.md` 所记 PR #1 / #14 的真实合并状态——未查询远端。
- 工作项 D 的文档改动本身——**本稿不含其改动**。
- §0.1 / §10.1 的全部测试数字——**本轮文档同步者未复跑**，转录自独立实施报告。
- **2026-10-11 文档同步轮本身的验证边界**：该轮**只改本文件文字**，实际执行的命令仅 `git status --porcelain=v1`、`git log --oneline`、`git rev-parse HEAD`、`git diff --stat`、`git diff -- <路径>`、`git show HEAD:<路径>`、与 `grep -n` 行号核对，**均 exit 0**；**未运行任何测试、lint、ruff 或 build，未安装依赖，未提交，未执行 checkout/reset/stash**。该轮新增的行号口径（§2.1、§2.2、§2.4、§3.1、§3.2、§3.3、§4.1、§4.3、§4.4、§8.1）**全部来自静态 diff 与行号核对，不是运行时验证**；若工作树后续变动，这些行号会再次失效，须重核。
- **2026-10-11 第二次同步轮的验证边界**：与上一轮同口径——**只改本文件文字**；实际执行的命令为 `git rev-parse HEAD`、`git status --porcelain=v1`、`git status --porcelain`、`git log --oneline -3`、`git diff --stat`、`git diff -U3 -- primer3/web/services/genome_service.py`、`git show HEAD:<路径>`、`grep -n` 与 `sed -n` 行号核对，**均 exit 0**。**未运行任何测试、未执行 lint/ruff/build、未安装依赖、未提交、未执行 checkout/reset/stash、未派发子任务、未改动任何产品代码或测试文件**。该轮的三处行号订正同样来自静态核对，**不是运行时验证**；它也**不构成对 C 的任何验证**——C 的运行时门禁仍按上一条未完成处理。
- **2026-10-11 第三次同步轮（本轮）的验证边界**：本轮**只改这一个设计文件**，写入内容为 §0.2 的证据转录及其在 §4.4 / §4.5 / §8.2 / §10.1 / §11.2 / §11.3 / §12 / §13.1 / §13.2 的口径同步。实际执行的命令为 `git status --porcelain=v1`、`git rev-parse --abbrev-ref HEAD`、`git rev-parse --short HEAD`（均 exit 0）、`ls -lt /tmp`（无产物）、`ls -l docs/optimization/`（确认无新证据文件），**未运行任何测试、未执行 lint/ruff/build、未安装依赖、未提交、未执行 checkout/reset/stash、未派发子任务、未改动任何产品代码或测试文件、未改动任何科学判据**。因此：**§0.2 的每一个数字都不是本轮跑出来的**——它们由其他代理执行并报告，本轮只做转录与加边界。**本轮没有、也不可能因此关闭任何一条未验证项**：新增证据进入「已取得」一栏的同时，仍未验的部分原地保留在本节上（未验证范围只增不减）。

**2026-10-11 第四次同步轮（前端资源一致性取证）新增/修订的未验证条目**（同样只增不减；本节此前全部条目一律保留）：

- **前端资源门禁未通过，且不得声称通过。** 已有：build exit 0；影子副本上 sync exit 0（27 files changed）；主工作树两侧**确实不一致**（§0.2.6）。**仍缺**：主工作树的 `node scripts/sync-web-assets.mjs` 与 `git diff --exit-code -- primer3/web_assets` 的**退出码**。**在 A/B 独立质量审查与前端全量门禁完成前不应补这一步**——补了就等于把在途产物写进跟踪目录。
- **差异的逐文件归因未完成。** 本稿只读核对只到「差异条目数 + 三处字节数 + index 入口行」这一层；**24 个仅在 dist 的 chunk 与 24 个仅在 `web_assets` 的 chunk 之间是否全部可由 A/B 的两处改动解释，未验证**。因此「差异来自未提交 A/B 构建」这一成因，本稿**只按时间戳（dist 20:56 晚于源文件 22:20–22:24）与字节口径（+111 B / +51 B 与报告一致）登记，不作为逐文件归因的结论**。
- **报告「27 files changed」的计数基准未随附。** 本稿只读核对得 49 条差异条目（24 + 24 + 1），两者口径不同且报告未说明其基准；**本稿不合并这两个数字，也不判定其中任何一个有误**。§0.2.6 的「+111 B / +51 B / index 入口」三项可互相佐证，**「27」不在可佐证之列**。
- **影子副本已消失，其原始输出不可复读。** `ls -lt /tmp` 为空输出（exit 0），该次同步的 stdout、退出码原文与差异清单**均已无法取得**，只能按报告原文登记。
- **2026-10-11 第四次同步轮（本轮）的验证边界**：本轮**只改这一个设计文件**，写入内容为 §0.2.6 的新增证据及其在页首、§10.1、§11.3 的口径同步。实际执行的命令为 `git status --porcelain=v1`、`git status --porcelain -- primer3/web_assets`（**空输出**，exit 0）、`git rev-parse HEAD`、`git ls-files primer3/web_assets | wc -l`（37）、`find frontend/dist -type f | wc -l` 与 `find primer3/web_assets -type f | wc -l`（各 37）、`diff -rq frontend/dist primer3/web_assets`（49 条差异）、`stat -c '%s %n'`（三个 chunk 与两棵树的目录计数）、对同名文件逐个 `cmp -s`（仅 `index.html` 不同）、`ls -lt`（A/B 源文件与 dist 的 mtime）、`git check-ignore -v frontend/dist/index.html`（命中 `.gitignore:42`，exit 0）、`ls -lt /tmp`（空）、`sed -n` 读 `.gitignore` 与 `scripts/sync-web-assets.mjs`、`grep -n` / `sed -n` 定位本文件行号，**均 exit 0**。**未运行任何测试、未执行 lint/ruff/build、未安装依赖、未提交、未执行 checkout/reset/stash、未派发子任务、未改动任何产品代码或测试文件、未改动任何科学判据、未在主工作树执行同步脚本、未改动 `primer3/web_assets`（§8 写范围禁改项）**。因此：**本轮对两棵资源树的比对全部是只读的**（`diff -rq` / `cmp -s` / `stat` / `ls`），**不构成资源门禁**——门禁要求在主工作树完成 sync 与 `git diff --exit-code`；**§0.2.6 的「27 files changed」与该次 exit 0 仍为转录，非本轮跑出**。

**2026-10-11 第五次同步轮（门禁执行轮）新增/修订的未验证条目**（同样只增不减；本节此前全部条目一律保留，被新证据部分取代的条目已在其原处标注「取代部分」与「仍未闭合部分」）：

- **前端全量门禁仍不通过，本轮复跑确认同一处失败。** Node 24.12.0：**564 passed / 1 failed / exit 1**，失败用例 `frontend/src/shared/components/layout/HeaderCompressed.review.test.jsx:330`（多成员 plain gzip 场景，`const alert = await screen.findByRole("alert")`，用例自 `:322` 起）。**这是 §0 记录的同一处 Node 24 `DecompressionStream` 引擎差异失败，不是新失败**。**不得写成「前端门禁通过」或「全绿」。** 前端 lint 与 build 本轮均 **exit 0**，**但二者都不代表测试通过**。
- **前端这 1 项失败的「基线同样失败」对照：仍需在独立 worktree 上复核，本轮该子任务未执行。** 已核对的静态事实只有：失败所在文件**不在本轮 8 个改动文件之列**（`git status --porcelain -- <该路径>` 为**空输出**，mtime **2026-09-27 17:27**，早于 A/B 的 2026-10-10 22:21–22:24）。**这只能证明它是 HEAD 已存在、本轮未改动的测试文件**，**不能证明它在 HEAD 基线上跑出同样的失败**。要做该对照，必须**另建独立 worktree 检出 `0d7c117` 再跑前端全量**；**在主工作树做基线对照需要 stash / checkout / reset，会覆盖 8 个未提交改动，本轮未做、也不得做**。在该对照完成前，「该失败为既有失败」的定性**只到「文件未被本轮改动」这一层为止**；§0.2.3 那份「HEAD 基线同一失败」的报告是**另一来源的口径，不与本轮互相替代**。
- **`primer3/web_assets` 同步：仍未验证，且本轮该子任务未执行。** 主工作树的 `node scripts/sync-web-assets.mjs` 与 `git diff --exit-code -- primer3/web_assets` **本轮都没有运行**；build 虽已 exit 0，**缺的正是这两步**。`primer3/web_assets` 本轮**保持干净**（`git status --porcelain -- primer3/web_assets` 空输出，exit 0；37 个被跟踪文件）。**不执行的理由不变**：脚本先 `rmSync` 整个跟踪目录再重写，在 A/B 未提交、前端全量 **exit 1** 的当下执行等于把在途产物写进跟踪目录。**build exit 0 不是提前执行的理由。** 前置条件见 §0.2.6 结论第 4 条与 §0.3.3。
- **后端三条 exit 0 已落定，但整轮不构成验收。** 合并定向 **35 passed + 1 warning / exit 0**、全量 **1576 passed / 1 skipped / 34 deselected / 1 warning / exit 0**、默认 ruff **exit 0**（§0.3.1、§10.1）。**仍未闭合**：① 1 条 **warning 原文未取**、性质未判定（与 §0.2.1 的同一缺口，**未新解决也未恶化**）；② §0.2.1 **首轮 2 failed 的成因仍未归因**，单次 exit 0 **不解释**其是否复现；③ **默认 ruff 的负载依赖风险未验证**（同机曾 exit 101）；④ **1576 与 1571 的 +5 差额只做了算术核对，未逐项归因**。
- **A / B / C 的独立质量审查：仍未开始。** 后端三项 exit 0 **不替代**审查；前端全量 exit 1 更不替代。§8.1 / §8.2 的「实施完成 ≠ 已验收」口径**不变**。
- **工作项 C 的未登记调用方排查：仍未完成。** 后端全量 exit 0 **不覆盖**该项——全量验证的是既有契约下的行为，替代不了契约面盘点（§11.2）。
- **HEAD 基线与未提交修改保护（本轮实际遵守）**：HEAD 记录时仍为 **`0d7c117fa9952b169eb7941de79fa89668fddc0e`**（`git rev-parse HEAD`，exit 0），`git status --porcelain=v1` 为**同一组 8 个 `M` + 本文件 `??`**——**本轮未新增、未删除、未提交任何一项**，也**未执行 checkout / reset / stash**。因此 §10.4「提交边界」的结论**不变**：**本轮仍不具备提交条件**（前端全量 exit 1、独立审查未开始）。
- **lazy 仍 blocked，口径原样不变。** §13.2 与 §12 O6 的「blocked / needs-verification、尚未实施」**不因本轮后端 exit 0 而变化**——后端在 **3.14** 上的通过**不构成 3.15 靶场**，本轮**没有任何** 3.15 侧的测量。**不得**把 lazy 写成 underway / 已实现 / 已验证。
- **未验证平台与外部状态：全部维持。** Python 3.15（rc2 标准 GIL、钉版 `pandas==2.3.3` 在 cp315 无 wheel、替代环境仍有 1 failed 且成因未归因）、3.15 隔离环境已不存在需重建、`primer3-py` / vendored Primer3 的编译与 ABI、公开 GitHub Release 状态（**本轮零网络查询**）、`plan.md` 所记 PR #1 / #14 的真实合并状态——**一条都没有新证据，一条都不改口径**。
- **科学标准：未改，本轮也无从改。** Tm 模型、3′ 规则、评分常数、默认参数**一律未动**（§1 非目标、§7 硬约束）。本轮的门禁执行与文档写入**都不涉及任何科学判据的判定**；§4.4 插入的区域谓词是既有 1-based 闭区间语义的**逐字复制**，其口径**未被本轮改变**。
- **§0.3 数字的来源分层（必须与 §0.1 / §0.2 分开读）**：§0.3 的门禁数字来自**本轮门禁执行**（带退出码）；§0.1 来自 2026-10-10 实施报告；§0.2 来自其他代理报告。**三者不得相加、不得互相替代。**
- **本轮文档写入子任务的验证边界**：该子任务**只改这一个设计文件**，实际执行的命令仅 `git rev-parse HEAD`、`git status --porcelain=v1`、`git status --porcelain -- primer3/web_assets`（空输出）、`git log --oneline -3`、`git ls-files primer3/web_assets | wc -l`（37）、`git status --porcelain -- frontend/src/shared/components/layout/HeaderCompressed.review.test.jsx`（空输出）、`/usr/local/bin/node --version`（v24.12.0）、`.venv/bin/python -V`（Python 3.14.8）、`grep -n` / `sed -n` 行号核对（skip 用例 `:370`/`:378`、`pyproject.toml:83`/`:85`、失败用例 `:322`/`:330`、A/B 文件与失败文件的 mtime），**均 exit 0**。**未运行任何测试、未执行 lint/ruff/build、未安装依赖、未执行 `sync-web-assets.mjs`、未提交、未执行 checkout/reset/stash、未派发子任务、未改动任何产品代码或测试文件、未改动任何科学判据、未改动 `primer3/web_assets`（§8 写范围禁改项）**。
- **本轮的改动段落（供审阅者定位）**：页首新增第五次同步轮条目与写入子任务边界段；新增 §0.3（§0.3.1 后端 / §0.3.2 前端 / §0.3.3 资源同步）；§10.1 新增「本轮实际执行」命令块与结果表，并订正「默认 ruff 无通过证据」与 skip/deselected 归因两句；§11.2 的 C 门槛表两行与表后结论段；§11.3 的 C 门禁条目、后端全量条目、默认 ruff 条目三处「取代部分 / 仍未闭合部分」标注，以及本节这一整块新增条目。**未改动任何产品代码、测试文件或其它文档。**
- **回滚单元（本轮的唯一改动）**：`docs/optimization/2026-10-10-evidence-driven-small-optimizations-design.md` **单文件**——它是本轮全部改动的载体，删除或还原该文件即可完全回滚本轮，**不牵动任何产品代码、测试或门禁结果**。§10.3 的 U1–U4 是**产品改动**的回滚单元，与本轮的文档回滚**互不影响**：回滚本文件**不会**回滚 A/B/C 的代码，也**不会**使任何已记录的退出码失效。

### 11.4 文档位置说明

本文件按 AGENTS.md「优化工作放 `docs/optimization/`，头部写明 `日期 / 状态 / 基线提交`」落位，遵循仓库既有文档位置优先，**未**创建任何额外 process 目录（无 `docs/aegis/`、无 `process/`）。索引登记交由后续文档 owner（§5.4）。

---

## 12. 开放点（含已关闭项）

| # | 开放点 | 状态 |
|---|---|---|
| O1 | 工作项 C 是否批准 | **已关闭——已批准，且已实施。** 代码在当前工作树内（`genome_service.py` +7、两个测试文件 +104/+63），**未提交**。批准这一问已终结；**遗留的是验证与审查**，已转入 §11.3：**后端定向 / 全量 / 默认 ruff 复跑已于 2026-10-11 门禁执行轮取得退出码（35 passed+1 warning / 1576 passed+1 skipped+34 deselected+1 warning / exit 0，§0.3.1）**，**剩余的未完成项是：独立质量审查、1 条 warning 的性质、§0.2.1 首轮 2 failed 的成因、未登记调用方的排查**。不得因 O1 关闭或后端三项 exit 0 而称 C 已验收 |
| O2 | `plan.md` §16 缺失如何处理 | **仍开放。** 推荐：补齐缺失节而非重编号既有节（重排会打断既有外部引用） |
| O3 | §8.1 的范围增补（`PrimerDesignPage.test.jsx`） | **已关闭——不需要增补。** 真实 owner 守卫改为落在 `GenomeContextPanel.test.jsx` 内渲染真 `PrimerDesignPage` + 真 `QueryClient` + `apiClient.get` 运输接缝（§2.6），写范围未扩大 |
| O4 | 工作项 A 的「目录首次加载释放一次」是否可接受 | **仍开放，但降级为边界条件。** 该行为未实测可达（§2.1.2），当前无证据支持为它付出 revision 就绪门的复杂度；本稿按可接受登记 |
| O5 | repeat / TE 注释重发布不释放 | **新登记为已知非目标**（§2.1.2）。是否单独立项由所有者决定 |
| O6 | native explicit lazy 的实施前置（§13.2） | **blocked / needs-verification，尚未实施。** 本轮无代码、无测量。阻塞来源：可用的 3.15 环境是 **rc2 标准 GIL 构建**，承载不了 free-threading 侧验证，且 `requirements` 钉版 `pandas==2.3.3` 在 cp315 上无 wheel（§0.2.4）。**在具备可验证靶场之前不得开工**——若在无靶场状态下实施，任何结果都无法归因 |

---

## 13. 关联工作流（用户新需求，非本轮范围）

以下两项由所有者在批准 A/B/C 之外**新增提出**，与本稿的实现无因果关系，**本轮既未设计也未实施**。单列于此，避免与 A/B/C（**已实施于工作树、尚未验收**：门禁未复跑、独立审查未完成）混为一谈。

### 13.1 Python 3.15 升级

**状态：新需求，未启动。** 迁移原则（依用户明示的四条约束）：

1. **兼容先行**——先在 3.15 上把既有测试跑通，不在同一次改动里改行为。
2. **默认切换在通过验证之后**——不得先改默认解释器再补验证。
3. **保留 3.14 回归**——3.14 的完整基线（1571 passed / 1 skipped / 34 deselected，exit 0；ruff exit 0）是迁移前对照，迁移后必须仍可复现该数字，否则视为回归。
4. **依赖与扩展兼容性**需单独核实（`primer3-py` 2.3.0 / vendored Primer3 2.6.1 的编译与 ABI），不得假定随解释器升级自动成立。

**当前状态：隔离环境探查 underway（in progress），尚无结论。** **不声明任何「3.15 运行时兼容已通过」**——探查未完成即无该结论。

**2026-10-11 新增探查结果（转录自其他代理报告，见 §0.2.4）：**

| 观察 | 内容 | 性质 |
|---|---|---|
| 解释器形态 | **rc2，标准 GIL 构建**（非 free-threaded） | 报告事实 |
| `requirements` 钉版 `pandas==2.3.3` | **cp315 无 wheel，安装失败**（钉版见 `requirements.txt:9`） | 报告事实 |
| 实际运行环境 | 改用**替代 `pandas 3.0.6`**——**与 requirements 钉版不一致** | 报告事实 |
| 全量结果 | **1 failed / 1571 passed / 5 skipped / 34 deselected**（退出码未随附） | 报告事实 |

**三条硬边界，本稿逐条守住**：

1. **不得称 3.15 正式版兼容。** rc2 不是正式版；依赖集与钉版不一致，跑的是另一套依赖；结果里**仍有 1 failed**，其失败项与成因**未随报告归因**。三者任一即足以否定该说法。
2. **不得把它当作 §0.1/§10.1 的 `1571 passed` 的复现或反驳。** 两处 1571 来自不同解释器、不同依赖集、不同跳过/取消选择，**不得相加、不得互相替代**；且迁移前对照是 **3.14** 上的数字，不是 3.15 上的。
3. **依赖兼容性这条原则（本文档第 4 条）在本轮被实证了一次**：解释器升级**不自动**带来依赖可用性——`pandas 2.3.3` 在 cp315 上直接装不上。这条观察**支持**保留原则 4，不支持放宽它。

`primer3-py` 2.3.0 / vendored Primer3 2.6.1 的编译与 ABI 兼容性——**本轮未验证**，报告未涉及。

### 13.2 native explicit lazy

**状态：新需求，明确排在下一阶段，本轮不启动。**

排期理由（用户明示）：把它与 3.15 升级混在同一次改动里，会把**全局状态**、**frozendict**、**sentinel**、**JIT** 等多个互相独立、风险等级不同的变更搅在一起——任一项出问题都无法归因，回滚粒度也会从「整组」退化成「说不清退了什么」。因此 lazy 单独立项。

**当前状态：未开始，无任何实现、无任何测量。**

**2026-10-11 更新：状态明确为 blocked / needs-verification（§0.2.5、§12 O6）。** 本轮**未写任何 lazy import 代码，未产出任何测量**，因此本节没有可登记的验证记录。阻塞原因如实登记：

- **验证靶场不具备**：本轮可用的 3.15 环境是 **rc2 标准 GIL 构建**。它**不是** free-threaded 构建，因而**承载不了**只在 free-threading 侧成立的验证。（此条本稿标注为**推论**，非报告原文；报告给出的事实是「rc2 + 标准 GIL」。）
- **叠加 §0.2.4 的三项未清项**：rc2 非正式版、`pandas` 钉版在 cp315 装不上（实际用的是替代 3.0.6）、替代环境下**仍有 1 failed** 且成因未归因。
- 因此**原排期理由不仅成立、而且被加强**：本项不仅要与 3.15 升级分开立项，**在具备可验证靶场之前连开工都不成立**——否则任一失败都无法归因，回滚粒度会退化。

**不得**把 lazy import 写成 underway、已实现或已验证。**解除阻塞的前置条件**：一个**正式版**的 3.15 环境，且其构建形态与目标能力匹配、依赖集与 `requirements` 钉版一致、有可归因的失败处理口径。

### 13.3 与本稿的边界

- 13.1/13.2 的任何进展**不得**写进 §0.1 的门禁表，也**不得**用来解释 Node 或 Python 的任何门禁数字。
- §0.1 的 1571 passed 是在 **C 实施之前**的工作树上跑出的，因此它同时充当 **3.14 迁移前基线**，正是 13.1 第 3 条所要求保留的那个对照。**口径更正（2026-10-11）**：写出这一点的原句是「本轮后端未改动」，该句**已过期**——C 现已实施于当前工作树（`genome_service.py` +7、两个测试文件 +104/+63，均为 `M`）。该数字因此**仍可作为 3.14 的历史对照保留**，但它**只覆盖后端改动之前的状态**；在 C 的定向/全量/ruff 复跑并记录退出码之前，**不得**称它证明了当前后端的任何性质。
- **第三次同步轮的补充（2026-10-11）**：§0.2 新增的 3.14 全量两次 `1576 passed` **不能替代这个迁移前基线**——它是 **C 实施之后**的工作树，且带首轮 2 failed 未归因、skipped/deselected 未随附（§0.2.1）。**两个数字服务于不同问题**：`1571 / 1 skipped / 34 deselected` 是「C 实施前的后端原样」，`1576` 是「C 实施后的当前工作树（部分可归因性存疑）」。§0.2.4 的 3.15 数字更与二者无关（不同解释器、不同依赖集，§13.1 第 2 条）。**三者不得相加、不得互相替代。**
