# 模板库 P1-a：常驻选择、搜索与分页验证

> 日期：接续 2026-10-02 设计；目标轮次 2
> 状态：源码与前端回归已完成；目标轮次 3 补验产物一致性并完成真实页面基本控件检查，完整交互验收仍未完成；浏览器会话已清理
> 基线提交：`4d18630`；工作树有大量既有修改，未提交、未覆盖其他修改
> 父方案：[扩展设计 v2](genome-extension-ablation-2026-10-02.md)

## 本批次边界

仅实施 P1 的库选择小批次：常驻已安装模板列表、搜索名称/genome_id/resource_id、上传/参考来源筛选、每页 50 条、当前选择标记，以及 indexed 详情存在时的参考资源入口。

不新增删除入口、服务端分页、virtualization 依赖、参考安装恢复机制或拓扑能力。删除并发保护、安装刷新恢复及库管理完整生命周期仍在 P1 后续；浏览器 P2、生产酶切 P3、向外扩增 P4 和合成优化 P5 未完成。上传解压 IO A1/A2/A3 仍按所有者决定延后。

## 改动必要性与消融

实际先运行原 GenomeWorkspace 的渲染测试，两组均使用六个独立 genome_id：

| 条件 | 旧实际组件 | 本批次实际组件 |
|---|---|---|
| 尚未选模板 | 可见 5 项，第 6 项不可达 | 6 项均可达；第 6 项可选择 |
| 已选 indexed 模板 | 第 6 项不可达；参考资源入口隐藏 | 第 6 项可选择；参考资源入口仍可达 |

基线命令：

```bash
npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true src/features/genome/GenomeLibrary.integration.test.jsx
```

第一次运行 exit 0，输出 `LIBRARY_BASELINE_EMPTY { sixthReachable: false, listed: 5 }` 与 `LIBRARY_BASELINE_SELECTED { sixthReachable: false, resourceReachable: false }`。当时测试只观测基线；之后同文件改为新行为的正式断言，不保留无断言探针。

修复后同 fixture 在真实 Workspace 调用 seam 验证选择：useGenome 接收到 g5、localStorage 保存 g5、按钮 aria-pressed 为 true。参考资源按钮可见且可操作；上传运行时选择和安装按钮禁用，防止中途丢掉上传跟踪。

这是可达性与约束完整性的增量，不宣称提速。101 项数据验证分页末项、搜索重置、来源过滤、服务刷新缩表和按 ID 保持选择。1000/10000 项、API 延迟、内存、实际浏览器分页耗时尚未测量；本批次没有 P50/P95 性能结论。

## 代码归属与复杂度

- [GenomeLibraryPanel.jsx](../../frontend/src/features/genome/GenomeLibraryPanel.jsx)：独立列表 UI owner；只接收现有 query 数据，只有搜索/来源/page 本地状态，不新增第二份服务器缓存。
- [GenomeWorkspace.jsx](../../frontend/src/features/genome/GenomeWorkspace.jsx)：接线新组件，删除旧 Recent/前五项块；选择新资源清理仅属于旧资源的注释/FAI暂存输入，同资源重复点击不清理；不清除活动 job id 冒充已停止。
- [hooks.js](../../frontend/src/shared/api/hooks.js)：useGenomes/useReferenceResources/useGenome 传播 TanStack Query AbortSignal；参数、query key、API 响应契约不变。
- [i18n.jsx](../../frontend/src/shared/lib/i18n.jsx)：15 个中英列表文案，使用既有深浅主题语义变量。
- [GenomeLibraryPanel.test.jsx](../../frontend/src/features/genome/GenomeLibraryPanel.test.jsx)：11 项筛选、分页、空/失败/loading/选择和 axe 测试。
- [GenomeLibrary.integration.test.jsx](../../frontend/src/features/genome/GenomeLibrary.integration.test.jsx)：4 项 Workspace 交互断言，包括 indexed 时的第六项与资源入口。
- [hooks.test.jsx](../../frontend/src/shared/api/hooks.test.jsx)：新增 3 项真实 query observer 取消测试，验证卸载与切换 ID 时旧 signal aborted。

TDD route 为 off/skipped：先运行诊断基线，再实施及回归，未切换严格 TDD。组件分离避免向大 Workspace 追加列表业务；不新建插件层、后台服务、算法或依赖。旧 Recent owner 已移除，不留兼容 fallback；旧 API 字段和功能继续保留。

## 验证与已处理失败

- 定向 3 个文件：21 passed / exit 0，包含已有异步 finalize 回归。
- 完整前端：`npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true`，53 files / 419 tests，exit 0。
- `npm run lint`，exit 0；`npm run build`，exit 0。
- `node scripts/sync-web-assets.mjs`，exit 0：33 assets 已同步。
- 新 Workspace lazy chunk：32.58 kB / gzip 8.53 kB；此前构建为 29.27 kB / gzip 7.64 kB。这是构建体积增加，不包装成性能改善。
- 后端未修改，本批次未重新运行 backend pytest；上一批 1314 passed 只是历史范围，不当作本批次新验证。

首次新集成测试出现 selected=true 时 g5 又被还原为 g0。追踪到测试替身 useGenome 无论请求 ID 都返回同一 g0详情，而 Workspace 原有 canonical-ID effect 正确将返回 ID 写回。修正替身按请求 ID返回对应详情后通过；未更改生产 canonical-ID语义来迎合假数据。

旧前端 evidence-review 测试仍输出既有已知缺陷；完整 suite 通过不代表这些缺陷已经修复。jsdom 导出导航提示也仍存在，本批次未修改相关路径。

## 实际运行检查及环境中断

`curl -fsS --max-time 4 http://127.0.0.1:8000/api/v1/health`，exit 0：`{"status":"ok","service":"primer-web"}`。既有服务被保留，没有启动替代服务器。

已安装 agent-browser 0.27.0 / Chromium 151.0.7922.34。隔离会话 `primer-library-r2` 初次 Chrome 启动遇到 Linux user-namespace sandbox 错误，doctor offline quick exit 0；后续 open 返回工作台标题及现有 URL。随后 snapshot 命令报 `spawn bash EAGAIN` / `subprocess scope exited before its bootstrap consumed the launch request`，未得到 DOM、控件或截图。不能据 open 成功宣称真实库交互已验收。

关闭会话命令挂起为 job `bash-1214`；进程诊断挂起为 `bash-1217`；两者最终状态均已读取为 killed / SIGTERM。取消后最小命令 true 仍未启动（job bash-1218，也已取消并读回 killed），说明命令执行通道尚未恢复。下一轮需确认本轮 Chrome 会话已退出并恢复执行通道。doctor 当时记录守护进程 PID 2080534，仅是历史观察；清理前应核对当前命令行及会话归属，禁止依据旧 PID 盲杀。

运行环境随后未执行新 shell 命令，静态资源目录 diff 与最终补丁空白检查尚未运行，不能记为通过。下一步先恢复执行环境/回收本轮浏览器，再在现有 8000 页面刷新验证新资源、选择第六项、来源筛选、窄屏/主题/键盘和控制台；不操作真实删除或重新安装。

## 回滚与停止点

回滚单元仅为新 LibraryPanel及测试、Workspace 本批次接线/Recent块替换、3 个 GET signal、对应 i18n/test 和本次构建资源。所有文件原本的未提交修改均保留，禁止按整个文件回滚。无本地提交：工作树预先修改过同文件、没有提交请求。

本批次的代码测试证据为有界增量；真实浏览器、删除/安装恢复、性能压力数据仍开放。整体 goal 保持 active，不将本批次或方案完成当作整体完成。

## 目标轮次 3 补记（接替上面的环境待续事项）

独立子上下文的最小 true 也返回 spawn bash EAGAIN，排除只限主会话的假设。通过只读 /proc 确认旧 session daemon 2080534 及其 Chrome 2083289 的父子关系；该 Chrome 位于自己新建的 app-org.chromium.Chromium-2083289.scope。用户 cgroup 当时 pids.current=958、pids.max=1024；未更改限额、未枚举凭据或终止其他进程。

经当前进程关系复核后，在 /tmp 工作目录执行 `kill -TERM -- 2083289`，exit 0；其 /proc/status 随后消失，true 重新执行 exit 0。`agent-browser --session primer-library-r2 close`，exit 0。旧关闭/诊断/最小探针后台任务最终均为 killed，已收集，无继续挂起的本轮 shell job。

`diff -rq frontend/dist primer3/web_assets` 补跑 exit 0；上一批受控路径的 `git diff --check -- ...` 补跑 exit 0。最初该检查未运行的记录保留为历史，不再是未完成项。

随后以新独立 session primer-library-r3、no-sandbox/disable-gpu/renderer-process-limit=1/disable-extensions 打开现有 `http://127.0.0.1:8000/#genome`，exit 0；snapshot exit 0，真实服务返回的三份已安装模板全部显示，新“已安装模板”“搜索模板名称或 ID”“模板来源”及资源安装入口存在。本次没有 mock 网络，没有创建、删除、上传或安装数据。

点击第一份真实模板，命令 exit 0；后续选中状态 snapshot 挂起为 bash-1227。当时用户 cgroup 已达 1022/1024，该任务已取消并读回 killed；session r3 close exit 0，随后 doctor offline quick exit 0，明确 `No active daemons`。已观察到基本新 UI，但未取得点击后的完整 DOM，不把 click 命令成功当作详情验收通过。

关闭后用户 cgroup 一次采样为806。多次观察与线程/进程额度耗尽一致，未证明 Chrome 是唯一负载来源；浏览器和打包/回归应串行，构建需要记录线程预算。下一步仍是低负载时的真实选中/搜索/分页/主题/窄屏/键盘检查，不需要保留或恢复本轮 Chrome 进程。
