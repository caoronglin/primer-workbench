# 让三种失败状态真正到达用户

> 日期：2026-10-05
> 状态：**已完成**。后端引入的 `synthesis_infeasible` / `synthesis_timeout` / `cancelled` 三种状态此前到达不了界面，现已贯通 job 契约到 UI，并顺带修掉一个让既有测试失去保护力的 fixture 缺陷。
> 基线提交：`c880f73`
> 上游：[P5 取消/超时/无解](synthesis-cancel-timeout-infeasible-2026-10-05.md)

## 起点：后端做了，用户看不到

上一轮给合成加了 `SynthesisInfeasibleError`（422）与 `SynthesisTimeoutError`（504）。核对前端发现两处断裂：

**一、`error` 是字符串，前端按对象读。** `SynthesisPage.jsx:272` 写的是 `job.data.error?.message`，而执行器里 `job.error = str(error)`。字符串没有 `.message`，取到 `undefined`，于是回落成笼统的「优化任务失败」。**我上一轮花在措辞上的力气没有一句到达界面。**

**二、没有 `error_code`。** `Job.to_dict()`（`executor.py:389`）只序列化 `error` 字符串。即便文本里写着「infeasible」，前端也没有可靠依据分支——按文本匹配是脆弱的。

## 改动

**后端：job 契约带上错误码。** 这不是合成专属改动，任何 `AppError` 都能受益。

- `Job` 新增 `error_code: str | None`
- `_finish_failure` 只在 `isinstance(error, AppError)` 时取 `error.error_code`——**未预期异常不许借一个码**，否则崩溃会以「整齐的业务结果」的样子到达客户端
- `to_dict()` 与落盘/恢复路径同步带上
- `JobResponse` schema 新增 `error_code: str | None = None`

**前端：新增 `JobFailure` 组件按 code 分流。**

| `error_code` | 文案 | 语义 |
|---|---|---|
| `synthesis_infeasible` | 约束无法同时满足，没有序列能同时满足这些条件 | 请求需要修改 |
| `synthesis_timeout` | 超过时限仍未完成，已停止；没有产生序列 | 限制需要放宽 |
| 无 | 优化任务失败 | 意外，保留原始文本 |

**「无解」和「超时」是两种答案**：前者是用户可以改的请求，后者是用户可以调的限值。合成页现在把二者渲染成不同的句子。

无论哪一种，下方都附原始 `error` 文本。`JobFailure` 的注释记录了为什么 `error.message` 读不到——那是字符串字段，形状不匹配时静默降级成通用文案，是这条链路上最容易再次退化的地方。

i18n 补 `synthesis.jobInfeasible` / `synthesis.jobTimeout`，中英各一份。

## 既有测试的 fixture 是错的

`synthesis-cancel-timeout-infeasible-2026-10-05.md` 里说 `SynthesisPage.test.jsx` 覆盖了失败路径，读了之后发现：它 mock 的是

```js
{ status: "failed", error: { message: "no solution under these constraints" } }
```

**对象**。真实 `Job.error` 是字符串。这个测试一直在保护一个不存在的 payload 形状，`.message` 读得通、断言也过，但对真实响应**零保护力**。已改为字符串形态并补 `error_code`。

这是本次会话第二次出现「测试替身与真实对象不一致」（第一次是 `Job.cancellation_token` 是 property 而替身写成了方法）。两次都是替身定义了比真实对象更方便的形状，测试因此绿灯而生产代码是错的。**替身应当照抄真实契约，而不是照抄自己希望它是什么。**

## 门禁

| 命令 | 结果 |
|---|---|
| `.venv/bin/python -m pytest tests/ -q` | **1476 passed, 1 skipped, 34 deselected**（281.07 s，exit 0） |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed!（exit 0） |
| `npm run lint` | exit 0 |
| `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **67 files / 503 tests passed**（26.64 s，exit 0） |
| `npm run build` | exit 0 |
| `node scripts/sync-web-assets.mjs` | Synced 35 assets |
| `node scripts/check-frontend-budget.mjs` | Bundle budget OK（baseline 266,433 B，limit 15,360 B） |

改动文件：`primer3/web/workers/executor.py`、`primer3/web/schemas/jobs.py`、`frontend/src/features/synthesis/SynthesisPage.jsx`、`SynthesisPage.test.jsx`、`frontend/src/shared/lib/i18n.jsx`，加构建产物 `primer3/web_assets/`。

回滚单元：单个提交 revert。新增字段均为可选（默认 `None`），旧 job 记录读取时不受影响。

## 实施中被工具抓住的一个错误

用 Python 批量给三处 dict 插入 `"error_code": self.error_code` 时，嵌套缩进的 dict 也匹配到了同一模式，结果每处插入两次且缩进错位。`ruff` 报 `F601 Dictionary key literal "error_code" repeated` 立即抓到。**注意：这是 ruff 检出的，不是测试检出的**——如果只跑 pytest，重复键在 Python 里完全合法，只是后者静默覆盖前者，功能测试会全绿。

## 未验证

- **三态在真实浏览器里未验收**。本轮全部验证是 jsdom + TestClient，界面上的实际呈现（文案换行、StatusMessage 变体配色、窄屏下的换行）没看过。合成页的浏览器验收仍挂着。
- **`error_code` 只在合成路径上被验证**。`Job.to_dict()` 的改动影响所有 job 类型（基因组上传、参考库安装、引物设计、批量），但只跑了合成这一条的端到端。其余任务类型的 payload 变化未逐一确认。
- **`interrupted` 状态未涉及**。它在 `TERMINAL` 集合里但不属于这三种失败，页面仍走旧路径。
- **落盘恢复路径的 `error_code` 未测**。代码已改（`executor.py:739`），但没有构造「服务重启后读到带 error_code 的旧 job」这一场景的测试。
- **`_solve()` 捕获范围仍偏宽**、**派生模板落盘**、**非 standard 密码表** 均未做，承自上一份记录。
