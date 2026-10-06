# P5 补齐：取消、超时、无解状态，以及一个长序列 500

> 日期：2026-10-05
> 状态：**三态已实施；取消是阶段边界协作式检查，非求解器硬中断**。本文保留 2026-10-05 的验收基线，当时运行中取消 HTTP 尚未复现。2026-10-06 已用求解事件屏障通过真实 TCP HTTP 验证，且修复序列摘要遗漏约束与终止选项的去重碰撞，见 [身份与取消补验](synthesis-job-identity-cancellation-verification-2026-10-06.md)。派生模板已实施但完整浏览器闭环仍开放；非 standard 密码表仍开放。
> 基线提交：`4a85732`
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md) §E line 234

## 起点：规格要求与实际状态的差距

§E 写的是「取消、超时、无解返回原样可追踪状态，未完成的序列不覆盖原模板」。核对实现：`SynthesisService.optimize(request, job=None)` 拿了 `job` 参数，但**只用于 `progress.update`**，没有取消检查、没有超时、没有无解处理。

执行器侧其实已经准备好了：`Job.cancellation_token`（property）、`CancellationToken.cancelled`、以及 `_finish_failure` 里那句「若已取消则状态置 `cancelled` 而非 `failed`」。也就是说**执行器认取消，只是没人告诉它**。

## 实施

**取消与超时放在阶段边界检查**，不放在求解循环里。理由是 `problem.optimize()` 是一次阻塞调用，阶段边界是本进程唯一能夺回控制权的地方。在求解循环里检查等于检查不到。

新增两个错误类型（`primer3/web/errors.py`）：

- `SynthesisInfeasibleError`（422，`synthesis_infeasible`）——带 `constraint_id` 与 `engine_error`
- `SynthesisTimeoutError`（504，`synthesis_timeout`）——消息明写「no sequence was produced」

`SynthesisService` 新增 `_solve()` 包装两次求解调用，以及 `_likely_constraint_id()` 给出最可能的责任约束（只是提示，不是诊断）。

新增设置项 `PRIMER_SYNTHESIS_TIMEOUT_SECONDS`，默认 300，**0 表示无期限**，负值直接拒绝——「没有上限」只有一种写法。已登记到 `.env.example`，`tests/test_config_contract.py` 33 项通过。

## 无解：一个比"缺功能"更严重的问题

实测发现 DnaChisel 的无解信号是 `NoSolutionError`，带 `constraint` 和 `location`，信息足够定位到具体模式。

但更重要的是**有些路径根本不抛它**。用「钉住单个必然碱基」构造时，DnaChisel 抛的是：

```
AttributeError: 'NoneType' object has no attribute 'evaluate'
```

这意味着**当前实现会把这句话原样塞给用户**——用户完全无法知道是自己的约束冲突。所以 `_solve()` 把求解器抛出的引擎内部异常统一包装成 infeasible，原文本降级为 detail；本模块自己抛的错原样上抛（`_is_module_error`），否则一个笔误会被当成「你的约束自相矛盾」报给用户。

## 构造无解 fixture 时连错三次

值得记下来，因为三次都是**凭记忆猜密码表**：

| 尝试 | 是否无解 | 原因 |
|---|---|---|
| 12 个连续苏氨酸 + 上限 4 | **否** | 标准表中苏氨酸有四个密码子（`ACA`/`ACC`/`ACG`/`ACT`）；存在满足该上限的同义选择 |
| 5 个连续甲硫氨酸 + 上限 4 | **否** | `ATGATG` 里 A 之间隔着 T 和 G，根本没有同聚物 |
| 本记录的 M 起始 fixture + 禁止 `ATG` | **是** | 该 fixture 首个残基是 M，标准表中 M 仅由 `ATG` 编码；并非所有蛋白都以 M 起始 |

最后一条才用对。查表确认：标准密码表里**只有 `M`（ATG）和 `W`（TGG）是单密码子氨基酸**，而它们都不产生同聚物。

## 附带修掉的真实缺陷：长蛋白提交即 500

实测无解 fixture 时顺手试了长输入，发现 20,000 aa 返回 `internal_error`。二分定位到 3,000 aa 正常、6,000 aa 失败，日志给出真因：

```
ValueError: dedupe_key must not exceed 4096 UTF-8 bytes
```

合成端点的 `dedupe_key` 塞了整个请求体（`body.model_dump_json()`），**而它包含完整序列**。schema 声明上限 30,000 aa，实际上任何超过约 4,000 aa 的蛋白都会提交失败，且报的是 `internal_error`——用户无从判断是自己写错了还是服务坏了。

当时改为序列 SHA-256，解决了 key 长度，但遗漏约束及 include_stop_codon，导致不同请求复用活跃任务。2026-10-06 的接口回归测试已复现四类碰撞并改为完整规范化请求摘要；本文的长度修复不是请求身份正确性的充分证明。

**这个缺陷是测出来的，不是读出来的**：第一版回归测试只检查了「摘要长度小于上限」和「摘要可复现」两个我自己写的假设，**测试直接通过而端点仍然是坏的**。改成直接打端点、要求返回 `job_id` 之后才正确失败。

## 实测结果（HTTP 端到端）

| 场景 | 输入 | 结果 |
|---|---|---|
| 正常 | 33 aa，seed 7 | `completed`，`objective_score_raw = 0.0`，新 note 生效 |
| 无解 | 33 aa + `avoid_patterns:["ATG"]` | `failed`，`No sequence satisfies avoid_patterns together with the other constraints…` |
| 超时 | 33 aa，deadline 1e-06 s | `failed`，`Optimisation exceeded its 1e-06s deadline and was stopped; no sequence was produced.`，**`有序列吗: False`** |
| 长输入 | 6,000 aa | 修复前 500 `internal_error`，修复后正常入队 |

**超时实测还发现一个不是缺陷的事实**：deadline 设 0.5 s 时，33 aa 的任务（12 ms 完成）**没有**超时。这是正确的——deadline 是上界，不是目标。

## 一个我自己的验收方法错误

排查过程中我一度判定「HTTP 进程的 job 查询坏了，执行器与 API registry 不一致」，并记进了上一份文档。**这个结论是错的。**

真因：job 归属靠 HttpOnly cookie `primer_job_owner`（`primer3/web/job_owner.py`），而 `owns_job()` 在 owner 为空时直接返回 `False`。curl 不带 cookie，所以**永远查不到自己提交的任务**——任务文件正常落盘、状态是 `completed`，只是 API 认为不属于这个调用方。浏览器能跑通是因为 `apiClient` 保存了 cookie。

加上 `-c/-b` cookie jar 后一切正常。换启动方式（`--app-dir /tmp`、模块级 `app`、绝对模块路径）都与此无关。

**教训**：owner 过滤让「我提交的东西我查不到」成为一个自洽的现象，没有错误码、没有日志，任何单点观察都像是环境问题。异步接口的验收必须带会话。

## 门禁

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m pytest tests/ -q` | **1474 passed, 1 skipped, 34 deselected**（275.75 s，exit 0） |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed!（exit 0） |
| `tests/test_config_contract.py` | 33 passed |
| `npm run lint` / `test:run` / `build` | 未重跑：**本轮无前端改动** |
| `node scripts/check-frontend-budget.mjs` | 未重跑：无前端改动 |

改动文件：`primer3/web/errors.py`、`primer3/web/services/synthesis_service.py`、`primer3/web/api/v1/synthesis.py`、`primer3/web/settings.py`、`.env.example`、`tests/test_synthesis_optimize.py`。

回滚单元：单个提交 revert 即可，无数据迁移、无 schema 破坏（新增错误类型不影响既有响应结构）。

## 未验证

- **运行中取消的 HTTP 层未验证**。三次尝试（600 / 2,400 / 29,900 aa，最长配 6 酶 + 上限 4 + 4 个 pattern）任务都在取消请求到达前完成，`status` 始终是 `completed`。取消的**服务层**由单元测试保证（stub job 在阶段边界抛 `JobCancelledError`），执行器的状态归类由既有测试保证，但**端到端未复现**。要复现需要一个本机跑不动的任务。
- **派生模板落盘**（§E「保存为新派生模板，保留原始数据及父 hash」）**未做**。
- **非 standard 密码表**未做。§E 明确要求「其他物种表必须单独锁定与离线验收，不因为库支持而全开放」。
- **无解的 `constraint_id` 是推测**，不是诊断。`_likely_constraint_id` 靠「上限 ≤ 6 判为同聚物」这类启发式；DnaChisel 的 `NoSolutionError.constraint` 在实测中没有 `id` 属性，所以没被采用。引擎点名与本代码点名不一致时以引擎为准。
- **`_solve()` 捕获范围偏宽**：任何引擎异常都变成 infeasible。真正的引擎 bug 会被报成「你的约束不可满足」。已用 `_is_module_error` 保护本模块的错误，但引擎侧的 bug 仍会被掩盖。
- **未测 GC window**。§E 说「GC window 待独立无解/可解消融后加入」，而 `SynthesisConstraints` 实际**没有** GC 字段（我第一次写代码时误以为有，被测试打回）。
- **前端未重新验收**。合成页 UI 上如何呈现 `failed` + infeasible/timeout/cancelled 三种状态，未做浏览器验证。
- **服务进程管理仍是手工的**：本轮 uvicorn 被杀重启十几次，`pkill` 有两次把自己的启动命令一起带走（`killed by signal: SIGTERM`）。没有 dev 脚本或进程管理规范。
