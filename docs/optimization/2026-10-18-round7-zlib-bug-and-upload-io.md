# 2026-10-18（第 7 轮）gzip 中段损坏的 500 缺陷修复 + 上传 IO 内核证据

> 日期：2026-10-18（第 7 轮）
> 状态：**已修复并通过定向/全量门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改变上传校验语义、错误码体系（仅把漏网异常归入既有 422 `validation_error`）或存储格式

## 1. 缺陷：gzip 中段损坏泄漏为 HTTP 500

**现象**：gzip 的头部合法、deflate 数据体中段损坏时，`zlib.error: Error -3 while decompressing data: invalid distance too far back`
会从解压路径逃逸。`_expand_gzip_stream`（`save_stream` / 分块完成）与 `_validate_claimed_stream`（`/api/v1/uploads` 直传校验）
的 `except` 只列了 `gzip.BadGzipFile, EOFError, OSError`，因此直传接口返回 **500**，而不是既有的 422 校验错误。
这是此前审计记录的残留项「zlib.error mid-stream unwrapped」。

**复现**（修复前，两路径均为 `zlib.error` 逃逸）：对 `gzip.compress(...)` 结果翻转 deflate 体中 20/40/60 字节，分别走
`save_stream`、分块 `complete_upload`、`validate_stream`。

**修复**：`primer3/web/storage/uploads.py` 引入 `zlib`，在 `_expand_gzip_stream` 与 `_validate_claimed_stream` 的
`except` 中加入 `zlib.error`，映射到与损坏 gzip 完全相同的既有错误：
`ValidationError("Invalid gzip biological upload: the compressed stream is unreadable.")`（HTTP 422，`error.code = validation_error`），
并保持「解压失败清理展开文件/上传暂存目录」的原有行为。分块上传的压缩哈希优先级（哈希错误先于解压错误）不变。

## 2. 回归测试

- `tests/test_upload_io_passes.py` 新增 3 项：
  `save_stream` 与分块完成的中段 `zlib.error` 都映射为同一 ValidationError 且无残留；
  `validate_stream`（直传校验路径）同样映射。
- `tests/test_upload_chunk_api.py` 新增 API 级回归：`POST /api/v1/uploads`（multipart gzip，deflate 体中段损坏）返回 **422**
  且 `error.code = validation_error`（修复前是 500）。
- 定向：`test_upload_io_passes.py` **58 passed**；`test_upload_chunk_api.py` **5 passed**；
  上传六件套定向回归见下方门禁记录。

## 3. 第 6 轮上传单遍优化的内核级 IO 证据（同日补充）

用 `/proc/self/io` 只统计完成阶段（不含写 chunk），每场景 3 样本中位数：

| 场景 | 旧 wchar | 新 wchar | 旧 rchar | 新 rchar |
|---|---:|---:|---:|---:|
| 带客户端压缩哈希 | 185,766,926 | **137,521,320（−48,245,606）** | 97,015,945 | 96,753,801 |
| 不带压缩哈希 | 185,766,926 | **137,521,320（−48,245,606）** | 97,015,945 | **48,508,194（−48,507,751）** |

结论：写侧固定少写 48,245,606 B（等于被删除的 `final` 暂存文件大小）；读侧不带哈希时少读 48.5 MB。
这是不依赖页缓存时序的确定性证据，补强第 6 轮「墙钟在噪声内」的限制说明。
证据：[上传单遍 IO](../optimization/evidence/2026-10-18-upload-single-pass/README.md#内核级-io-计数确定性补充证据同日第-7-轮)。

## 4. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1849 passed, 1 skipped, 34 deselected, 1 warning, 461.63 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 4/5 轮 84 files / 609 tests、lint/build/预算通过 | 0 |

## 5. 回滚单元

- 代码：`primer3/web/storage/uploads.py` 的两处 `except (... zlib.error)` + `import zlib`，与两个测试文件的新增用例一起回滚；
  回滚后中段损坏重新变成 500（缺陷复现），其余行为不变。
- 文档：本文件、第 6 轮证据 README 的 IO 小节、`plan.md` §29、`docs/README.md` 可独立回滚。

## 6. 未验证 / 仍开放

- 未穷举所有 zlib 损坏形态（CRC 错、字典缺失、多 member 交错）；已覆盖「中段 invalid distance」这一典型泄漏形态。
- 未对 BGZF 校验路径做同类 fuzz（BGZF 走独立 `bgzf.py`，其解压异常已捕获 `zlib.error`）。
- 未在真实浏览器重放损坏上传（API 级 422 已覆盖）。
- 第 6 轮遗留的冷盘/慢盘/fsync 对照、并发上传压测仍开放；列表冷首调 2–2.9 s、TTL 2 s 磁盘编辑滞后取舍仍开放。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放。

## 7. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §29；第 6 轮证据 README 增加内核 IO 小节。
