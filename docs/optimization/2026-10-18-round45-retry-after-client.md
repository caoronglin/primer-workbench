# 2026-10-18（第 45 轮）前端 ApiError 暴露 Retry-After

> 日期：2026-10-18（第 45 轮，前端契约）
> 状态：**已实施并通过前端门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线

## 1. 变更

第 44 轮服务端已给队列满 429 加 `Retry-After: 1`。本轮在前端 API 层暴露该值：

- `ApiError.retryAfter`（秒；缺失/非有限值为 `null`）；
- fetch/JSON 错误路径与 blob 错误路径都解析；XHR 上传路径复用同一响应处理；
- 不改 UI 文案/重试策略。

## 2. 测试

`frontend/src/shared/api/client.test.js` 新增 2 项（429 带 `Retry-After: 2` → 2；缺失/`soon` → null），
该文件 **5 passed**。

## 3. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| 前端全量 `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **627 tests passed（87 files）** | 0 |
| `npm run lint` / `npm run build` / 资源同步 / 预算 | lint/build/资源同步/预算（gzip +9,440 B，上限 15,360 B）通过；构建首次因宿主线程耗尽崩溃，清理 7 个残留后台服务后重试成功 | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（已重新构建同步） | 0 |
| 后端全量（本轮后端未改） | 沿用第 44 轮 **1927 passed / 1 skipped / 34 deselected, exit 0** | 0 |

## 4. 回滚单元

- 前端：`client.js` 的 `retryAfter`/`parseRetryAfterSeconds` 与 `client.test.js` 新增 2 项，重新 build/sync；回滚后 ApiError 无该字段。
- 文档：本文件、Retry-After 客户端证据、`plan.md` §67、`docs/README.md` 可独立回滚。

## 5. 未验证 / 仍开放

- 未在任务提交 UI 中消费 `retryAfter`（只暴露字段）；未解析 HTTP-date 形式。
- 浏览器类型筛选交互复测仍受宿主线程耗尽阻塞（非产品回归）。
- gene CDS 峰值 RSS 硬预算、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计仍开放；
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §67；新证据目录 `2026-10-18-retry-after-client/`。
