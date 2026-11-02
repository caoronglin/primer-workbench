# 2026-10-18（第 6 轮）分块上传完成阶段单遍流式

> 日期：2026-10-18（第 6 轮，承接性能主线）
> 状态：**已实施并通过上传回归与全量门禁**；工作树未提交、未推送、未发布
> 基线提交：`0d7c117fa9952b169eb7941de79fa89668fddc0e`，保留全部继承的未提交修改
> 用户指示（延续）：Docker/容器与跨平台项不做；subagent 使用 mm 提供商模型；性能优化为主线
> 科学边界：不改变上传大小/压缩比预算、内容寻址（展开内容 SHA-256）、格式校验语义、错误码、BGZF 原地存储与存储布局

## 1. 交付

分块上传完成阶段（`UploadStorage._complete_upload_locked`）对 **非 BGZF gzip** 文件不再生成 `final` 压缩暂存副本：

- 新增 `_ConcatenatedChunkStream`（前向只读、1 MiB 缓冲）把 chunk 文件按序喂给 `gzip.GzipFile`；
- 抽出 `_expand_gzip_stream()` 共用核心，保证解压/展开哈希/格式校验/展开预算/清理与旧路径完全一致；
- 先按 chunk 文件 `stat` 大小校验总大小（保留「大小错误先于解压」）；
- 有客户端 `expected_sha256` 时先流式校验压缩哈希（保留「哈希错误先于解压错误」），再单遍解压；
- 普通文件与真 BGZF 仍走原暂存路径（payload 本身即原始字节，需要原地保存）；`bgzf` 探测与结果字段不变。

**效果**（随机 60 列 FASTA，未压缩 131.1 MiB / gzip level1 46.0 MiB / 4 MiB 分块）：

| 指标 | 旧 | 新 |
|---|---:|---:|
| `final` 暂存写 + 回读 | **48,245,607 B + 48,245,637 B** | **0 + 0** |
| CPU P50（fresh process，2 轮×5 样本） | 952.2 ms | **901.3 ms（−5.6%）** |
| 墙钟 P50 | 1,484.8 ms | 1,635.3 ms（噪声内，不主张墙钟加速） |
| 峰值 RSS | ~689 MiB | ~689 MiB |

本机 warm page cache 下墙钟差异不显著（进程内交替 n=7 曾测得 1.084×/0.836× 两个方向），确定收益是**每次 gzip 上传少一次 46.0 MiB 写与读**（磁盘空间、写放大/SSD 磨损、慢盘实际 IO）与 CPU 下降；证据与限制见
[上传单遍证据](evidence/2026-10-18-upload-single-pass/README.md)。

## 2. 测试

- `tests/test_upload_io_passes.py` 新增 5 项（参数化共 7 用例）：非 BGZF gzip 完成期间不创建/不读取 `final`（带/不带 expected hash）；
  普通/BGZF 仍用暂存；压缩哈希不匹配先于解压错误且无残留；大写哈希仍接受且展开内容正确。
- 定向回归（上传 IO/分块 API/批量持久化/异步完成/BGZF/注释前置）：**161 passed**。
- 既有 55 项上传 IO 测试（融合哈希/校验、损坏、截断、预算、plain/BGZF 身份路径）继续通过。

## 3. 门禁（实际执行）

| 命令 | 结果 | 退出码 |
|---|---|---|
| `timeout 4200 .venv/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120`（清代理变量） | **1845 passed, 1 skipped, 34 deselected, 1 warning, 278.38 s** | 0 |
| `.venv/bin/python -m ruff check primer3 tests` | All checks passed! | 0 |
| `.venv/bin/python scripts/check-version-sync.py` | Version sources are in sync | 0 |
| `diff -rq frontend/dist primer3/web_assets` | 无差异（本轮前端源码未改） | 0 |
| 前端全量（Node 24.12.0） | 沿用第 4/5 轮 84 files / 609 tests、lint/build/预算通过 | 0 |

## 4. 回滚单元

- 代码：`primer3/web/storage/uploads.py` 的 chunk 流/`_expand_gzip_stream`/`_materialize_from_chunks` 与 `_complete_upload_locked` 单遍分支，
  + `tests/test_upload_io_passes.py` 新增 5 项一起回滚；回滚后恢复「拼接写 final → 从 final 解压」原路径，存储格式/哈希不变。
- 文档：本文件、上传单遍证据、`plan.md` §28、`docs/README.md` 可独立回滚。

## 5. 未验证 / 仍开放

- 本机 warm page cache；未在冷盘/慢盘/网络盘测，未做 fsync 强制落盘对照；墙钟收益不显著，仅主张 IO 消除与 CPU −5.6%。
- 多 gzip member、尾随垃圾字节、BGZF 超大真实文件未专项压测；未做并发多上传竞争测量（既有并发/锁测试仍过）。
- 上传 UI 的真实浏览器大文件上传未在本轮重复回归（API/存储层测试覆盖）。
- Docker/跨平台/湿实验/真实 AT/多日运行按既定决定不做或仍开放；真实数据索引测量已在第 5 轮完成。
- mm 提供商 subagent 在本轮未再用于实现任务（前几轮连续失败）；本轮实现与测量由 Lead 完成。

## 6. 文档联动

- 本文件登记到 [docs/README.md](../README.md)；`plan.md` 追加 §28；证据目录 `2026-10-18-upload-single-pass/`。
