# 合成三态的真实浏览器验收

> 日期：2026-10-10
> 状态：**P1(a) 完成**。failed/infeasible、timeout、cancelled 三种状态已在真实浏览器中逐态复现并确认用户可见且互相区分。本轮未改产品代码——代码早在 8825c74（2026-10-06）落地，缺的是它自己声明过的浏览器验收。
> 基线提交：`7fe0d84`
> 上游：[让三种失败状态真正到达用户](job-error-code-to-ui-2026-10-05.md)、[P5 取消/超时/无解](synthesis-cancel-timeout-infeasible-2026-10-05.md)

## 为什么这一轮不改代码

`job-error-code-to-ui-2026-10-05.md` 自己写着：

> **三态在真实浏览器里未验收**。本轮全部验证是 jsdom + TestClient，界面上的实际呈现（文案换行、StatusMessage 变体配色、窄屏下的换行）没看过。

目标的硬约束是「不得把"声明生效"当成"用户看得见"」。因此本轮的任务不是再写一遍组件，而是**用真实浏览器把三态跑出来给用户看**，并把每态的可见判据记下来。若实跑中发现断裂，才回到「先写失败测试再修」。

实跑结果是三态都真的通了，所以本轮是验收，不是修复。

## 无解输入是实测出来的，不是猜的

服务文档只给了线索（"a tight homopolymer ceiling is the usual culprit because a run of K, R, I or N cannot be broken synonymously"），我没有直接采信，而是先在真实服务上逐个试探：

| 试探输入 | 实测结果 |
|---|---|
| CDS `ATGAAAAAAAATTAA` + `max_homopolymer=4` | `completed` |
| 蛋白 `MKKKKKKKKK`（seed 7）+ `max_homopolymer=4` | `completed` |
| CDS 长度非 3 倍数 | HTTP 422 validation_error |
| 蛋白不带 seed | HTTP 422（反向翻译需要显式种子） |

同聚物上限 4 **是可满足的**——赖氨酸可用 AAA/AAG 交替打断。服务文档那句线索在这个具体夹具上不成立。

最终采用仓库里已经过实测的构造（`tests/test_synthesis_optimize.py:498`，注释明确写了前两版夹具都是错的）：**禁止 `ATG`**。蛋白产物必以 ATG 开头，因此无论怎么回译都无解。该测试同时断言 `avoid_patterns` 与 `ATG` 都出现在错误文本里，正好满足「用户能知道该放松哪个约束」。

后端实测三态返回（带会话 cookie）：

```text
INFEASIBLE  protein + avoid_patterns=[ATG]  → status=failed  error_code=synthesis_infeasible  result=null
TIMEOUT     protein，时限 1e-06s            → status=failed  error_code=synthesis_timeout     result=null
```

`result` 均为 null——失败态不会交出一条看起来完成的序列。

## 隔离验收环境

服务：`scripts/verify-synthesis-browser-server.py`，数据目录 `/tmp/primer-tri-state-3LZDVU`，端口 8768，唯一浏览器会话。

- **无解**：直接在界面填 `MKTAYIAKQR` + 回避片段 `ATG`，点「运行优化」。
- **超时**：`POST /__verification/mode/timeout` 把 `PRIMER_SYNTHESIS_TIMEOUT_SECONDS` 设为 1e-06 s，再在界面提交。
- **取消**：`mode=pause` 让求解器停在屏障内（提交后「运行优化」按钮禁用、页面无任何告警），在**第二个标签**的任务历史页按 `Tab`→`Enter` 确认取消（初始焦点在「取消」，`Tab` 移到「确认」），再 `POST /__verification/mode/release` 放行。

取消这一态特意用两个标签：合成页不保留 job 观察，刷新或切走再回来就看不到那条消息了；只有合成页一直在轮询、取消发生在别处，才看得到它对取消的呈现。这与用户双窗口工作的实际路径一致。

## 三态在界面上的实际呈现

判据是页面里 `[role=alert]` / `[role=status]` 节点的文本与变体类名，不是推断。

| 状态 | role | 变体 | 首行文案 | 结果区 |
|---|---|---|---|---|
| infeasible | `alert` | `bg-destructive/10`（红） | 约束无法同时满足，没有序列能同时满足这些条件 | 不出现 |
| timeout | `alert` | `bg-destructive/10`（红） | 超过时限仍未完成，已停止；没有产生序列 | 不出现 |
| cancelled | `status` | `bg-warning/10`（琥珀） | 优化任务已取消 | 不出现 |

三态互不相同这一点是实测的，不是假设：

- infeasible 与 timeout 的**首行文案不同**（一个说约束无解、一个说时限已到），下附的引擎原文也不同——无解那条带 `AvoidPattern[0-33](pattern:ATG) … NoSolutionError` 并指名约束，超时那条是 `exceeded its 1e-06s deadline … no sequence was produced`。
- cancelled 用的是 `role=status` + 琥珀色 warning，与两个 `role=alert` + 红色 error 分开：取消是用户自己的动作，不该以错误样式出现。
- 三态下 `#synthesis-template-name` 均不存在，即**不会在失败时展示一条可保存的序列**。

英文界面同样正确：切到 English 后超时首行变为 `Stopped after the deadline; no sequence was produced`。

任务历史页的徽章也互不相同：同一浏览器会话里同时存在「已取消 / 失败 / 失败」三张卡片，合成优化类型一致，仅状态不同。

截图：[evidence/synthesis-tri-state-2026-10-10/](evidence/synthesis-tri-state-2026-10-10/)（`primer-tri-infeasible.png`、`primer-tri-timeout.png`、`primer-tri-cancelled.png`）。

## 门禁与本轮改动

本轮**没有修改任何产品源码**，只有文档与证据，因此不需要重跑前端构建门禁，也不声称前端性能计数是本轮结果。

```text
后端全量   1562 passed, 1 skipped, 34 deselected, 283.25 s, exit 0（上一轮提交前已跑，exit 0）
浏览器     单一会话，三态逐态复现，退出后 8768 无监听，8000 仍服务
```

后端全量数字沿用提交 `7fe0d84` 时的同一工作树；本轮未动代码，故未重复 5 分钟的全量跑。若要求本轮自带门禁证据，以 `7fe0d84` 的记录为准。

## 未覆盖

- 三态在 **375 窄屏**下的换行表现未逐态截图；文案是长句，窄屏换行属于 UI 排版风险，本轮只在 1280 验收。
- **深色模式**未逐态截图。
- infeasible 的引擎原文很长且为英文，与中文首行混排；这是「保留引擎原文以便定位」的有意取舍，但未验证英文界面下是否应把原文折叠。
- P1(b) 派生模板落盘、P1(c) 非标准密码表单独锁定，本轮未开始。

回滚单元：本记录与证据目录，仅文档，无回滚风险。
