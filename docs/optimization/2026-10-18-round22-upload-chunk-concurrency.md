# 2026-10-18（第 22 轮）前端大文件分片上传有界并发（G4）

> 日期：2026-10-18（第 22 轮，性能优化）
> 状态：**已实施并通过前端门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改分片大小/内容/哈希协议，不改服务端顺序无关的分片语义

## 1. 问题（设计稿 G4）

`uploadGenomeInChunks` 是 `while` + `await uploadChunkWithRetry` 的严格串行循环：4 GiB / 4 MiB = **1024 个分片刻等往返**，
吞吐受 RTT 限制（远程/反代场景尤甚）。服务端分片按 `chunk_index` 存储、最终按序拼接，天然支持乱序到达。

## 2. 变更（`frontend/src/shared/api/hooks.js`）

- 新增 `GENOME_UPLOAD_CONCURRENCY = 4` 与 `GENOME_UPLOAD_CONCURRENCY_MIN_CHUNKS = 9`；
- 分块数 > 8 时启动 **4 个 worker** 从共享队列领取下一个 chunk 并行上传；≤8 块仍串行（保持既有顺序语义与重试测试行为）；
- 错误处理：任一 worker 失败后不再领取新块，等待已发出的请求落定，再抛首个错误；用户 abort 仍走既有 DELETE 清理；
  瞬时失败仍保留暂存分片（既有契约不变）；
- 进度：按已完成字节累计百分比（乱序完成也单调递增），完成阶段事件不变。

## 3. 测试

新增 `frontend/src/shared/api/uploadConcurrency.test.jsx`（2 项）：

- 15 块上传：所有 `chunk_index` 恰好各一次，最大在飞请求数 **>1 且 ≤4**，`/complete` 只调一次，最终进度 `loaded=total/100%/finalizing`；
- 2 块小文件：最大在飞请求数 **=1**（保持串行）。

既有上传重试/取消/分片语义测试（`hooks.test.jsx`、`uploadRetry.review.test.jsx`，共 38 passed）继续通过。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| 前端全量 `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | **87 files / 624 tests passed** | 0 |
| 前端 `npm run lint` / `npm run build` / 资源同步 / 预算 | lint（首次 2 个测试 mock 未用参数错误，已修复）/build/资源同步/预算（gzip +10,564 B，上限 15,360 B）通过 | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（已重新构建同步） | 0 |
| `RAYON_NUM_THREADS=1 .venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| 后端全量（本轮产品后端未改） | 沿用第 20 轮 **1901 passed / 1 skipped / 34 deselected, exit 0**（477.06 s） | 0 |

## 5. 回滚单元

- 前端：`hooks.js` 的并发常量与 worker 循环 + `uploadConcurrency.test.jsx`，重新 build/sync；回滚后恢复严格串行。
- 文档：本文件、设计稿 G4 状态修正、`plan.md` §44、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- **未做真实网络/远程 RTT 的端到端吞吐测量**：本机 loopback RTT 极小，墙钟收益不显著；收益在 RTT 较大的远程/反代场景。
- 服务端并发分片写入已有第 14 轮压力测试覆盖；本轮未在真实 4 GiB 上传上测内存/断线恢复。
- abort 时若多个在飞请求同时失败，仍按首个错误处理；未做更细粒度的逐块取消。
- 正式 INP、慢盘/冷盘、远程 gzip 墙钟、真实 10k 行库统计仍开放；G4 之外设计稿的上传/注释浏览器交互仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §44；设计稿 G4 与 `docs/README.md` 状态已修正。
