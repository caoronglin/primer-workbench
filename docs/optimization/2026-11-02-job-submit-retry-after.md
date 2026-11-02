# 批处理与外向引物任务提交消费 Retry-After

- 日期：2026-11-02
- 状态：已实施；Node26.13.0远端88files/663tests、lint/build/预算及资源对账通过；真实浏览器未验收
- 基线提交：以本轮工作树 HEAD 为准（与 lead 的 Node/远端验证改动并行，不提交或推送）

## 选择依据与交付边界

有界核对 AGENTS.md、plan.md 末尾、§67/§74 和 docs/README.md 当前状态后，确认 Home/End 与分页焦点已实施，不重复处理。前端 `retryAfter` 原来仅在 API client 内暴露，没有任务页面使用。

本轮覆盖 `BatchPage` 与 `OutwardDesignPage` 两个真实异步任务入口：429 且 `retryAfter` 为有限正数时，显示中英双语剩余秒数、暂时禁用提交；处理函数同时按绝对截止时间阻断提交，防止 Enter 提交绕过按钮。编辑输入、清除 mutation 错误不清除等待期限。等待结束恢复手动提交，使用最新输入，不自动重放 POST。其它状态、缺失/无效/零等待时间保持原错误处理。

共享 `useRetryAfter` 定时刷新显示，通过绝对截止时间处理后台标签页的定时器延迟；卸载清理定时器。等待状态仅属于当前挂载的页面，离开再进入或刷新会重置，不承诺跨页面/跨标签页全局限流。其它任务入口尚未接入，不宣称全任务统一退避。科学参数、坐标、筛查判据与后端行为未改动。HTTP-date 解析由 lead 独立修改 client。

## 文件与测试

- `frontend/src/shared/hooks/useRetryAfter.js`：截止时间、倒计时、提交阻断查询。
- `frontend/src/shared/hooks/useRetryAfter.test.jsx`：即时阻断、向上取整、到期、非法值、不缩短已有期限、重渲染、后台恢复、卸载清理。
- `frontend/src/features/batch/BatchPage.jsx` 与 `.test.jsx`：批处理等待、可编辑、按最新输入手动重试。
- `frontend/src/features/outward/OutwardDesignPage.jsx` 与 `.test.jsx`：同上，并覆盖直接提交 form 的处理器防线。
- `frontend/src/shared/lib/i18n.jsx`：中英提示 `jobs.retryAfter`。

## 本地验证证据

1. `node --check frontend/src/shared/hooks/useRetryAfter.js`：exit 0。
2. 使用 `frontend/node_modules/@babel/parser`，对以上 7 个 JS/JSX 文件逐一 `parse(source, {sourceType: 'module', plugins: ['jsx']})`：exit 0，`JS/JSX syntax parsed: 7 files`。
3. `git diff --check`：exit 0。
4. 在 frontend 下：`node node_modules/vitest/vitest.mjs run src/shared/hooks/useRetryAfter.test.jsx src/features/outward/OutwardDesignPage.test.jsx --pool=threads --maxWorkers=1`：exit 1，worker 启动报 `Cannot find package 'jsdom'`，**0 tests 执行**，非测试通过。随后补写批处理定向用例，均待远端运行。
5. `node frontend/node_modules/eslint/bin/eslint.js --config frontend/eslint.config.js` 后接上述 7 个文件：配置加载报 `Cannot find package '@eslint/js'`，未进入 lint；所在 shell 后续执行 diff 检查返回 0，不能将此 shell exit 0 解读为 lint 通过。

不安装/修复本地依赖，不运行本地全量回归或构建。没有运行时性能或真实浏览器验收结果。远端须执行 hook、batch、outward 定向测试与前端完整 lint/test/build，并由 lead 更新实际证据和同步构建资源。

## 回滚单位

上述共享 hook、两页接入与定向测试、单条 i18n 文案和本文作为一个功能单元回滚。不要回滚 lead 并行修改的 client、CI、Node、文档索引或构建资源。


2026-11-02 第二轮远端：提交3cc9a9d，Quality run [41412693608](https://github.com/caoronglin/primer-workbench/actions/runs/41412693608) 的backend/wheel/docker通过；Node26.13.0前端88files/663tests、lint/build/预算通过，仅编译资源对账失败。远端新产物已下载并逐文件对齐同步，本次资源提交后重跑最终门禁。真实浏览器视觉与其它任务入口退避仍未验收。
