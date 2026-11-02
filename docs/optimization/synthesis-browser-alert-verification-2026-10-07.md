# 合成页面：真实保存与三态呈现，警报参数修复

> 日期：2026-10-07
> 状态：保存成功/错误重试/待处理/键盘提交与真实三态呈现已验；修复警报参数误用，前端 514 项通过。375 的截图存在导航遮罩，真实 200% 缩放及全面键盘验收仍开放，不宣称总目标完成。
> 基线提交：`0d07637`，开始时工作树干净。

## 浏览器发现的真实缺陷

真实保存失败已显示 Request validation failed，但等待 role=alert 超时。读取实际 DOM 后发现消息是普通 status；核对组件契约，StatusMessage 读取 type，合成页却传 variant。无解、超时、提交/保存错误与取消均回落到 info。此前文本断言通过，没有验证错误语义与颜色。

先增加两项 error_code 的 alert/红色断言和一项取消 warning 断言，运行定向测试：**3 failed / 14 passed**，exit 1。再仅修改 `frontend/src/features/synthesis/SynthesisPage.jsx` 的 4 处参数：variant="error"/"warning" → type="error"/"warning"，未改共享组件或错误码契约，没有新增回退分支。

构建并同步真实 Web 资产后，在原浏览器刷新、用真实后端重新提交，错误变为 role=alert + bg-destructive/10，取消为 role=status + bg-warning/10；不是从源码推测浏览器会生效。

## 隔离与方法

使用 `scripts/verify-synthesis-browser-server.py` 显式启动独立回环服务，数据目录 `/tmp/primer-browser-acceptance-254kHO`，端口 8768。一套真实 FastAPI/JobExecutor/DnaChisel/构建后 React。唯一 browser 默认会话；结束后已关闭，隔离服务已停止，8768 无监听。现有用户库与已有服务未改动。

验收脚本只有显式运行时添加 `POST /__verification/mode/{mode}`，生产 create_app 不导入它。normal 保持原求解，timeout 仅在隔离进程设置 1e-6 s 期限，pause 在真实 _solve(resolve=True) 前等待 Event，release 放行。没有伪造 report/error_code/status。原型 GET state 被应用静态兜底截获，返回 HTML；已删除这个无用探针，后续只用实际 jobs 与 POST 控制回执证明屏障状态。

API 查询/取消全部由同一浏览器 fetch，自动带原 HttpOnly owner cookie。取消测试通过真实 API发起，合成页保持挂载以观察轮询；不是点合成页取消按钮——该页目前没有这个按钮，任务历史另有取消入口。未声称任务历史跳转后报告状态能恢复。

## 保存闭环与产物

固定 33 aa 蛋白 `MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ`，seed=7，正常报告完成。

- 空名称保存按钮 disabled。
- 填入“浏览器验收派生模板”，焦点在名称框，Enter 真实提交。
- 临时包装 window.fetch，仅在真实 save-template 响应返回后暂缓交给客户端：后端实际 status=200，页面按钮 disabled 且出现 spinner，尚无 success。释放 Promise 后恢复原 fetch，显示“已保存为模板 浏览器验收派生模板”。没有伪造保存响应。
- 切换“模板库”，未手动刷新即看到真实条目 `a15a1427164b2fc7e93f19d50c5ade6fe01e1105de41a1268841d83e81f7249f`。这是保存后首次进入库的闭环；未证明“已有预热缓存的库列表”失效刷新，应下一轮单独测。
- 返回合成页新报告：名称为空、按钮禁用、旧保存成功状态不存在。
- 201 字符名称发送真实 422，修复后以 alert 呈现且不报保存成功；改为有效名称“错误恢复验收模板”后 Enter 重试成功，旧 error 消失。
- 名称框 Tab 后实际焦点为可见保存 BUTTON，Enter 提交与错误恢复已执行，不是 jsdom 的键盘模拟。

落盘独立复核：FASTA 两条记录，各 102 bp；各 seqid 为自身 DNA SHA-256 前 16 位；optimized 的 derived_from 等于 baseline 完整 hash `950408460b9f5930bdc9268999d769399fe370357eafe1f3f6cd892c622ea889`；两条 Biopython 复译相同。未宣称这个新条目已索引或可做特异性筛查，实际 specificity_indexes 为空。

## 三态与真实结果关联

| 场景 | 后端真实证据 | 实际页面 |
|---|---|---|
| 无解 | M 起始样本 + avoid_patterns=ATG；job b5dbd363-cc09-4a96-9f77-3c2e0886dd42，failed/NoSolutionError，无结果 | “约束无法同时满足，没有序列能同时满足这些条件”，红色 alert，无保存按钮 |
| 超时 | job 4e1007e5-6530-4c89-a15d-34a25c1ee1d7，failed/synthesis_timeout，result=null | “超过时限仍未完成，已停止；没有产生序列”，alert，无保存按钮 |
| 运行中取消 | 已核实回避片段为空；job 43605a4a-6e43-4b69-9ebf-7b8a1980d80d，running/Resolving constraints → 同 cookie cancel=true → release 回执 solver_entered=true → cancelled、result=null、error_code=null | “优化任务已取消”，warning status，无保存按钮；切 English 后为 The optimisation job was cancelled |

取消仍是阶段协作式检查，不是求解器硬中断。暗色主题实测 rootClass=dark，警示文字 rgb(251,191,36)，没有 error alert；未做 WCAG 全站对比度审计。

工具本轮踩坑：offscreen click/fill 返回 Done 不代表输入或提交已生效；初次按钮点击未创建 job，必须 scrollintoview。fill 空字符串未清掉旧 ATG；后来用 focus → Control+a → Backspace 并读取 value 确认，最终取消用例重新跑了有效输入。先前保留 ATG 的中间取消样本不是本表主证据。Eval 顶层 await 不被接受，改用 async IIFE。所有失败等待均按实际 DOM/HTTP 定位，未归咎后端。

## 布局与键盘的已覆盖/未覆盖

已填充报告下的真实盒模型：

| 视口 | document/body scrollWidth | main clientWidth / scrollWidth | 结论 |
|---|---:|---:|---|
| 375×900 | 375 / 375 | 367 / 367 | 横向尺寸没有扩大，但截图有导航遮罩，**不算完整窄屏通过** |
| 768×900 | 768 / 768 | 704 / 704 | 当前合成报告无横向溢出，按钮/序列/保存表单可见 |
| 1280×900 | 1280 | main 从 x=56 到 1280，宽 1224 | 合成表单与报告保存行宽 1174（x=77…1251），右侧剩余 29 px；输入框固定 224 px 的行内留白不是一个空结果列 |

截图：[375 导航遮罩原始证据](evidence/synthesis-browser-2026-10-07/report-375.png)、[768 已填充报告](evidence/synthesis-browser-2026-10-07/report-768.png)。375 需下一轮先关闭导航/核对响应式状态，再检查遮挡与键盘返回，不能用 scrollWidth 数字代替视觉可用性。

键盘仅证明保存输入/按钮、Tab 与 Enter 工作；全站导航、Select、对话框 Escape/焦点返回仍未完成。原生 Control+= 发送后 innerWidth=outerWidth=1280、DPR=1、visualViewport.scale=1、body.style.zoom 空，说明自动化快捷键**没有实现浏览器缩放**。未用 CSS zoom 冒充，真正 200% 缩放继续开放。

## 精确命令与门禁

```text
.venv/bin/python scripts/verify-synthesis-browser-server.py --data-dir /tmp/primer-browser-acceptance-254kHO --port 8768
agent-browser open http://127.0.0.1:8768/#/synthesis --args '--no-sandbox'
agent-browser scrollintoview '[data-testid=synthesis-run]'
agent-browser click '[data-testid=synthesis-run]'
agent-browser focus '#synthesis-template-name'
agent-browser press Enter
agent-browser set viewport 375 900
agent-browser set viewport 768 900
agent-browser set viewport 1280 900
agent-browser close
npm run test:run -- src/features/synthesis/SynthesisPage.test.jsx --pool=threads --poolOptions.threads.singleThread=true
修复前：3 failed, 14 passed，exit 1
npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true
修复后：69 files / 514 tests，26.32 s，exit 0
npm run lint
exit 0
npm run build
exit 0，2.74 s
node scripts/sync-web-assets.mjs
35 assets，exit 0
diff -rq frontend/dist primer3/web_assets
无输出，exit 0
node scripts/check-frontend-budget.mjs
272158 B gzip；相对 266433 B 基线 +5725 B，限 15360 B，exit 0
.venv/bin/python -m ruff check primer3 tests scripts/verify-synthesis-browser-server.py
All checks passed，exit 0
git diff --check
无输出，exit 0
提交前重新定向回归：17 passed，1.27 s，exit 0
ss -ltn '( sport = :8768 )'
无监听，exit 0
```

运行环境：Node v24.19.0，Vite 5.4.21，Vitest 2.1.9，Python 3.14.6；UI source/backend payload 均来自本轮 checkout，后端默认表锁指纹仍 5086d4fdfd4ec441d9e0ce0cb08e313a8d0396b6c767c6af97ebd62a0f373e86。无后端生产代码变更，本轮没有重跑 1503 项后端门禁；该数字是上一轮历史证据，不算本轮通过。

回滚单元：合成页 4 个 type 参数 + 3 条语义回归 + 重建 Web 资产 + 显式隔离验收脚本与证据一个提交。科学判据、默认值、评分与坐标规则未变。总目标继续开放：375 导航遮罩状态、预热库缓存刷新、全面键盘导航与真正 200% 缩放。
