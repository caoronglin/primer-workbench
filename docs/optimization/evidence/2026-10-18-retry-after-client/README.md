# 2026-10-18 前端 ApiError 暴露 Retry-After（配合第 44 轮 429 头）

> 状态：已实施并通过前端门禁。
> 环境：Node 24.12.0 / Vitest / React 前端生产构建。

## 变更

- `ApiError` 新增 `retryAfter` 字段（秒，`null` 表示缺失或非有限值）；
- `handleResponse` 与 `requestBlob` 从标准 HTTP `Retry-After` 头解析后传入，XHR 上传路径复用同一 `handleResponse`；
- 未改任何 UI 文案或重试策略——只把服务端退避提示暴露给调用方。

## 测试

`frontend/src/shared/api/client.test.js` 新增 2 项：

- `Retry-After: 2` 的 429 → `error.retryAfter === 2`；
- 缺失/非数字（`soon`）→ `retryAfter === null`。

该文件 **5 passed**。

## 限制

- 只解析秒数形式（HTTP-date 形式返回 null）；未在任务提交 UI 中消费该字段。
