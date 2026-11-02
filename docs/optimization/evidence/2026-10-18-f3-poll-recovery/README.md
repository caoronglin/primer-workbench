# 2026-10-18 F3 任务状态轮询失败的浏览器复核

> 目标：验证前端修复 F3 —— 任务状态轮询失败时两个异步页面不再永久锁死，用户能看到「无法获取状态」并可重试，且不会伪造完成/失败结果。
> 环境：真实 Chromium（agent-browser 0.27.0，HeadlessChrome 154），后端 `http://127.0.0.1:8791`（隔离数据目录，服务的是本轮构建产物）；视口 1280×577，中文界面。
> 本轮前端源码自 round 1 修复后未再改动（`git diff` 无新增前端修改），因此本复核针对的正是当前工作树。

## 方法

轮询失败在真实网络中难以稳定复现（需要任务记录消失或 owner cookie 变化），因此用**页面内 fetch 拦截**精确制造：仅把发往 `GET /api/v1/jobs/*` 的请求替换为 404 JSON 响应，其他请求（含提交任务的 POST）照常走真实后端。这样触发的是产品真实的 `useJob` 错误路径，而不是 mock 组件。

```bash
EVID=/mnt/data02/T25ronglin/code/primer/docs/optimization/evidence/2026-10-18-f3-poll-recovery
# 1) 打开环状扩增页，安装仅拦截 GET /api/v1/jobs/* 的 fetch 包装
.tool-tmp/ab.sh open "http://127.0.0.1:8791/#/outward"
.tool-tmp/ab.sh eval "(() => { window.__origFetch = window.fetch; window.fetch = (input, init) => { const url = typeof input === 'string' ? input : input.url; const method = (init?.method || (typeof input !== 'string' ? input.method : 'GET') || 'GET').toUpperCase(); if (method === 'GET' && url.includes('/api/v1/jobs/')) return Promise.resolve(new Response(JSON.stringify({error:{code:'not_found',message:'Job not found'}}), {status:404, headers:{'Content-Type':'application/json'}})); return window.__origFetch(input, init); }; return 'patched'; })()"
# 2) 填 720 bp 环状序列、start=500、end=720、确认环状、提交
# 3) 观察到轮询错误态后截图，再恢复原生 fetch 并点击「重试获取状态」
.tool-tmp/ab.sh screenshot --full "$EVID/01-poll-failure-form-unlocked.png"
.tool-tmp/ab.sh eval "(() => { window.fetch = window.__origFetch; delete window.__origFetch; return 'restored'; })()"
.tool-tmp/ab.sh eval "(() => { const b=[...document.querySelectorAll('button')].find(x=>/重试获取状态/.test(x.textContent)); b.click(); return 'clicked'; })()"
.tool-tmp/ab.sh screenshot --full "$EVID/02-retry-recovers-status.png"
```

## 结果（DOM 实测，与截图同时记录）

| 阶段 | 观察 | 判定 |
|---|---|---|
| 轮询失败时 | 页面出现「无法获取任务状态，任务可能仍在运行。请重试获取状态。」；「重试获取状态」按钮存在；`fieldset.disabled === false`（表单可继续操作）；页面不出现任何「完成/失败」结果 | PASS |
| 点击重试（恢复真实 fetch 后） | 错误提示消失；真实任务结果出现：`保留骨架: 500 bp · 0-based-half-open`、`未找到符合条件的引物对`（该 720 bp ACGT 重复模板的真实引擎结果）；表单仍可用 | PASS |
| 伪造状态 | 失败窗口内没有把任务显示为 failed/completed；重试后才拿到真实状态 | PASS |

## 未验证 / 边界

- 未通过清除 HttpOnly owner cookie 或等待服务端清理任务记录来复现持久 404；本轮用 fetch 拦截触发同一前端错误路径，后端响应仍是真实 404 形态的 JSON。
- 另一新页面「按 Gene ID 提取 CDS」使用同一共享错误路径与同一条 `job.pollFailed` 文案；其两个 jsdom 用例覆盖（`GeneCdsExtractor.test.jsx`），本轮未在浏览器中单独重放。
- 重试成功后任务结果来自真实后端；本复核不涉及科学正确性。
