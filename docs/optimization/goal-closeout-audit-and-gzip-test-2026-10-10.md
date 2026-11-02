# 全目标收口核对：P1(c) 确认与唯一红测的定性

> 日期：2026-10-10
> 状态：**P1(c) 确认完成**；同时对全目标做了一次以工作树为准的收口核对，并查清前端唯一失败用例的根因——**产品无缺陷，是测试断言了一个运行时相关行为**。
> 基线提交：`e5f7070`

## 做法：不信文档，核对工作树

目标要求「不得把未实测的项记为通过」。上一轮已结清 P1(a)、P1(b)，本轮对其余各项逐条核对**实际代码与实际测试**，而不是照抄记录里的「已完成」。

| 项 | 核对方式 | 结论 |
|---|---|---|
| P0 收尾 | `git log -S dedupe` + 文档提交历史 | `ca94882` 已提交 dedupe 修复与 `synthesis-cancel-timeout-infeasible-2026-10-05.md` |
| P1(a) 三态 | 本会话 `ed4e889` 真实浏览器逐态复现 | 完成 |
| P1(b) 派生模板 | 本会话 `e5f7070`，新增 4 项测试 | 完成 |
| **P1(c) 非标准表** | **本轮读代码 + 跑测试** | **完成** |
| P2(a) 运行中取消 | 读 `test_synthesis_cancellation_http.py` + 运行 | 真实 TCP 端到端，成立 |
| P2(b)(c) 视口/缩放 | `7fe0d84` 实测表与 CDP 证据 | 完成 |
| P2(d) 注册表并发 | 读 `test_genome_registry_pressure.py` + 运行 | 真并发，成立 |

## P1(c)：确认「不因库支持而全开放」

先读实现：生产白名单是 `SUPPORTED_GENETIC_CODES = ("standard",)`（`schemas/synthesis.py:33`），默认使用频率表按 SHA256 锁定（`synthesis_service.py:56`）。

再跑测试（`tests/test_synthesis_table_locks.py`，6 项，与 P2(d)、P2(a) 合计 **12 passed**）。其中两项正是「不得凭记忆」的落点：

- `test_offline_genetic_table_acceptance_does_not_expand_production_allowlist`：**显式断言离线验收不会扩大生产白名单**——验收通过不等于准入。
- `test_nonstandard_code_all_64_codons_pass_independent_translation_offline`：64 个密码子逐个用 **Biopython 独立表**核对，并把 `socket.socket.connect` 打桩为抛异常，确保验收全程离线。

另有默认表漂移在**入队前**就阻断（不是事后报告）、酵母目标函数的错表消融。

## 唯一红测：产品无缺陷，测试断言了运行时行为

`HeaderCompressed.review.test.jsx` 中 `reports multi-member plain gzip with a dedicated message` 是全仓唯一失败项。查因过程值得记录，因为第一次探测**是错的**。

**第一次探测无效**：我手写了一个 stored-block gzip 编码器，在浏览器里跑出单成员和多成员**都**报 `invalid stored block lengths`。单成员也失败说明是夹具坏了，不是运行时特性——这个结论作废，改用 Python `gzip.compress` 生成真实字节。

**探针取到真实行为**（`src/shared/lib/probe-multimember.test.js`，已删除）：

```text
Node 24 + jsdom：多成员 gzip **静默拼接成功**，返回 ">chr1…\n>chr2…"，不抛错
```

于是代码里的 `isConcatenatedGzipError` 从未触发，测试等不到 `role="alert"`。表面看像功能缺失。

**真实浏览器判定**（HeadlessChrome/154.0.0.0，同一份 Python 生成的字节）：

```text
单成员：ok，">chr1\nACGTACGTAC\n"
两成员：TypeError "Junk found after end of compressed data."
```

Chrome **抛错**，而该文案命中 `CONCATENATED_GZIP_PATTERNS` 里的 `/junk found after end/i`（`sequenceFile.js:93`），因此**用户在 Chrome 里会看到 `header.sequenceFileMultiMemberGzip` 专属提示，行为正确**。

结论：这不是产品缺陷，是**测试把一个引擎相关行为当成了产品契约**。两个 `DecompressionStream` 实现对此分歧——Chrome 拒绝拼接，Node 24 静默合并。

顺带否掉了一个我提出的怀疑：普通 gzip 路径 `inflateGzipStream` 是否绕过解压上限。两条路径共用 `createTextSink`，其 `push` 在累计字节超 `MAX_SEQUENCE_FILE_BYTES` 时抛错（`sequenceFile.js:181-186`），**没有绕过**。

## 为什么不改它

三种做法都放弃：

1. **把测试改成断言「静默拼接」**——等于用测试固化一个只有在 Node 上才成立、且与模块文档明确相悖的行为，还顺手抹掉了「两个文件被静默合并成一个上传」这个隐患的存在。
2. **让检测不依赖引擎抛错**（自行逐成员解压）——这会让产品在任何运行时都稳定给出专属提示，是真正的改进，但属于超出本轮范围的产品行为变更，且需要单独设计。
3. **不动**——生产运行时行为已证明正确，本轮无依据改动它。

残留风险如实记录：**任何未来会静默拼接 gzip 的运行时**，那条「绝不静默合并」的约定就会落空。当前不影响已交付的浏览器端。

## 门禁

```text
后端  pytest tests/ -q                → 1566 passed, 1 skipped, 34 deselected, 300.53 s, exit 0
后端  ruff check primer3 tests         → All checks passed!, exit 0
前端  npm run lint                     → exit 0
前端  npm run test:run                 → 538 passed | 1 failed（上述已定性）, exit 1
前端  npm run build                    → exit 0
前端  node scripts/sync-web-assets.mjs → 35 assets, exit 0
前端  git diff --exit-code primer3/web_assets → 无差异, exit 0
```

前端测试以 `PATH="/usr/local/bin:$PATH"`（Node v24.12.0）运行。PATH 优先的 miniforge Node v26 会让 15 个文件的 jsdom 环境丢失 `window.localStorage`，造成 94 项纯环境失败——该结论为上一轮经 `git worktree` 基线比对与独立 JSDOM 复现确认，属工具链问题、与本轮改动无关。

前端测试整体 exit code 为 1，因为存在上述一条失败；**不声称前端门禁全绿**。

## 收口状态

目标内全部项目均有实测证据并已提交。**不做项维持不做**：P4 向外扩增 UI 入口被 §D 停止条件正确阻断；A1/A2/A3 上传解压 IO 延后；本轮与前两轮均未触碰任何科学判据。

仍开放（非本目标范围）：同名条目冲突的产品决策、合成产物入基因组的归类、上述 gzip 测试的处置、以及 Node 26 工具链不兼容。

回滚单元：本记录与 `docs/README.md` 一条索引，仅文档。
