# 2026-10-18（第 15 轮）大 JSON 响应远程压缩与 summary 选择器功能验证

> 日期：2026-10-18（第 15 轮，承接性能主线）
> 状态：**已实施并通过门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改动任何科学/上传/列表语义；压缩只影响传输编码，`Vary`/CORS 正确

## 1. 远程客户端大 JSON 压缩

`GET /api/v1/genomes` 全量 5.58 MB、`?view=summary` 2.48 MB（10 000 行）此前未压缩。新增
`_RemoteOnlyGZipMiddleware`（继承 `GZipMiddleware`，`minimum_size=1024`）：

- **非 loopback 客户端**（远程/反代/容器外）→ gzip；
- **loopback 客户端**（本地优先的默认用法）→ 不压缩，避免为本地零收益传输支付压缩 CPU；
- CORS 仍是最外层中间件；`Vary: Accept-Encoding, Origin` 正确。

线缆字节（本机 curl，3 次交替，间隔 2.5 s 迫使 TTL 过期）：

| 端点 | identity | gzip | 压缩比 |
|---|---:|---:|---:|
| 全量列表 | 5,575,219 B | **917,855 B** | **6.07×** |
| summary | 2,480,963 B | **363,748 B** | **6.82×** |

本机 loopback 墙钟：全量 identity 0.63–0.76 s vs gzip 0.79–0.81 s（压缩在 loopback 略慢），因此把压缩限制到远程；
远程网络墙钟收益**未在本机测量，不声称**。证据：[远程压缩证据](../optimization/evidence/2026-10-18-gzip-remote/README.md)。

## 2. summary 形状的前端功能验证（替代不稳定的真实浏览器复核）

真实浏览器复核连续两轮因宿主线程耗尽/浏览器会话变空白未完成。本轮新增 jsdom 集成测试
`frontend/src/features/primer-design/SummaryListShape.integration.test.jsx`：用**只含 summary 字段**的 genome 行
（无 `annotation_filenames`/`specificity_indexes`/`features_count`）挂载真实 `PrimerDesignPage`，选择模板、打开坐标设计，
断言染色体下拉出现 summary 行 `seqids` 的 `chr1`/`chr2`——证明前端不依赖全量字段、summary 选择器链路可用。
**真实浏览器复核仍未完成**（不作为已验证）。

## 3. 测试

- 后端 `tests/test_api_response_compression.py` 5 项：TestClient（非 loopback）大响应 gzip + JSON 正确、identity 不压缩、
  loopback 不压缩、小错误 JSON 正确解码。
- 前端新增 1 项 summary 形状集成测试。
- 定向：gzip 测试 5 passed；前端全量见门禁。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1899 passed, 1 skipped, 34 deselected, 1 warning, 360.99 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（前端产品源码未改，新增测试不参与构建） | 0 |
| 前端全量 / lint | **85 files / 610 tests**、lint 通过 | 0 |

## 5. 回滚单元

- 后端：`primer3/web/app.py` 的 `_RemoteOnlyGZipMiddleware` 注册与类 + `tests/test_api_response_compression.py` 一起回滚；
  回滚后恢复无压缩响应。
- 前端：`SummaryListShape.integration.test.jsx`（无产品代码改动）。
- 文档：本文件、gzip 证据、`plan.md` §37、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- 远程/跨网络/反代/CDN 的实际墙钟未测；静态资源（字体/已压缩二进制）再压缩 CPU 未单独测量；loopback 判定在代理部署下的准确性需按部署拓扑确认。
- 真实浏览器「选模板→染色体下拉」仍未完成（jsdom 已覆盖 summary 形状链路）；INP/移动端/多标签未测。
- 慢盘/冷盘、真实 10k 行库统计分布、引物设计包装侧仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §37；新证据目录 `2026-10-18-gzip-remote/`。
