# 2026-10-18（第 48 轮）浏览器验证双跑复现、证据合并与 runbook

> 日期：2026-10-18（第 48 轮，验证/文档）
> 状态：**验证完成，无产品代码变更**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示：配额恢复后继续 dispatch subagent；Docker/跨平台项不做

## 1. 两个 subagent 的独立浏览器运行

同一任务被两个 subagent 并发执行，端口分别为 8822、8823：

| 项 | 8822 首跑 | 8823 复跑 |
|---|---|---|
| 注释类型筛选控件 | 存在（自定义 combobox） | 存在（同） |
| 选项 | 8 项，exon (68,813) 等 | 8 项，一致 |
| 选择 exon 后 `[data-feature-id]` | **6 → 5** | **6 → 5** |
| chip | 「仅显示 exon」 | 「仅显示 exon」 |
| API | median 20.5 / p95 42.1 ms，>200 ms 0 | median 15.9 / max 46.3 ms，>200 ms 0 |
| 长任务 ≥50 ms | 0 | 0 |
| INP | 条目 `isTrusted=false`，不能作 INP | 筛选交互为 **trusted click**，代理值 **32 ms**（n=1） |
| 提取区域点击 | 合成点击 | 合成点击（trusted 会崩 renderer） |

两次结论一致，互为复现；**正式 INP 仍未取得**（n=1，`durationThreshold=16` 漏报/量化，提取步骤非 trusted，不能当基线）。

## 2. 证据合并（不覆盖并发写者）

8823 复跑开始时发现证据目录已被 8822 首跑占用；按 AGENTS.md 不覆盖未提交文件，复跑另存为
`README-8823.md` / `result-8823.json` / 两张截图 / `browser-session.log`。Lead 在首跑 README 追加 §9
「独立复现」交叉链接，保留两份原始证据；主 README 仍以 8822 为首跑正本。
证据：[浏览器证据目录](evidence/2026-10-18-browser-annotation-filter/)（README §9 + README-8823）。

## 3. 浏览器 runbook（已写入运维文档）

subagent 复现并定位了宿主线程/进程创建争用（`pthread_create EAGAIN`、`GLib-GIO task_pool != NULL`、
crashpad `fork EAGAIN`），排除了内存/磁盘/rlimit；可靠绕开方式已写入
[docs/operations/development.md](../operations/development.md)：

- 整个流程放在**单次 Bash 调用**内（每次调用独立 PID namespace，daemon 不跨调用存活）；
- 少次长 eval、长超时（`AGENT_BROWSER_DEFAULT_TIMEOUT=600000`），结束 `close --all`；
- `ab.sh --args` 只接受一个 token，多 flag 会触发 headless `Multiple targets` 退出 13；
- 并发会话用 `--session` 隔离；证据目录被占用时不覆盖、另存并交叉链接；
- 共享 `Select` 是自定义 combobox（`[role=combobox]` + `[role=option]`），`select[aria-label]` 不存在；
  触发器嵌在 label 内，合成点击会开合菜单，需要可信点击；
- 页面步骤 POST 到本地采集器落盘，renderer 被杀也不丢证据；运行完 kill 采集器与服务。

## 4. 门禁

本轮无产品/测试代码变更；门禁沿用：
- 前端第 45 轮 **627 tests / 87 files**（lint/build/资源同步/预算通过）；
- 后端第 44 轮 **1927 passed / 1 skipped / 34 deselected, exit 0**；
- 文档链接/Ruff/版本同步/资源对账在归档时复核。

## 5. 回滚单元

- 无代码变更；回滚 = 删除本文件、浏览器证据目录中 8823 复跑文件与 README §9、`docs/operations/development.md` 的 runbook 小节。

## 6. 未验证 / 仍开放

- 正式 INP（可信输入、多轮采样、P50/P95）；当前只有 n=1 代理值 32 ms，且 `durationThreshold=16` 有漏报/量化。
- 注释密集位点复测（当前 chr1:100000±5kb 只有 1 条参考注释，6→5 差异绝对值小）。
- repeat 轨道筛选、多次切换、键盘可访问性、分页/每页条数交互未覆盖。
- gene CDS 峰值 RSS 硬预算、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §70；
  [浏览器证据目录](evidence/2026-10-18-browser-annotation-filter/) 已合并两次运行；
  [运维文档](../operations/development.md) 已补 runbook。
