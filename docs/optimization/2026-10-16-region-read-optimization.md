# 长行 FASTA 区间读取与上传幂等性优化

> 日期：2026-10-16
> 状态：区间读取与上传竞态修复已完成；后端全量、API、测量与本地打包通过；平台/长期验收开放
> 基线提交：`0d7c117`；性能基线为上一轮工作树 `fasta_stream.py`（摘要见原始测量）

## 问题与实现

前轮修复了 `stream_sequences` 的长行读取，但 `read_sequence` 的索引读取和无换行信息回退仍使用无限制 `readline()`。即使请求 19 bp，1 MiB 单行模板也会实际读取 1,048,577 字节。

本轮在 `primer3/web/genome/fasta_stream.py` 新增 `_read_sequence_span`，两个读取入口共享有界逻辑：从索引确定的行首开始，每次最多读取 64 KiB，仅保留请求区间，达到区间终点即停；只有物理行首的 `>` 才终止当前记录。保留 0-based 半开坐标、空格/tab/CRLF 处理及 `soft_masked` 语义，不改变科学判据。

这限制了每次读取及区间外缓存；返回完整染色体仍需要与结果大小相当的内存。含空白或缺少行宽元数据时仍需扫描起点前的内容，不宣称任意区间 O(1)。索引构建本身的长行处理仍待单独审计，本轮没有修改索引格式。

> **2026-10-18 更新（索引构建长行审计已闭环）**：`index_fasta` 已改为 1 MiB 分块状态机，未换行染色体不再整行进内存（128 MiB 单行峰值 RSS 增量 257 MiB → 2 MiB），未换行 BGZF 记录也可索引；索引几何语义以差分测试逐字段保持。详见[前端与缺陷收口验证](2026-10-18-frontend-and-defect-closeout-verification.md)与[索引证据](evidence/2026-10-17-index/README.md)。索引 JSON 格式未变；header 行仍整行保留。

## 验证

- `tests/test_fasta_indexer.py` 新增 4 项，覆盖有索引/无行宽信息的长行读取、首/中/尾位置、64 KiB 真实读数上界、软遮蔽、空格/tab/CRLF、边界裁剪。修复前读数上界两项失败（2 failed / 14 passed / 1 skipped，退出 1，9.26 s），见 [失败记录](evidence/2026-10-16-region-read/red.log)。
- 定向：`python3 -m pytest tests/test_fasta_indexer.py tests/test_p1_fasta_stream_spaces.py tests/test_p1_bgzf.py tests/test_gene_cds.py tests/test_outward_design.py -q -rs -o addopts='' -o faulthandler_timeout=90`：100 passed / 3 skipped，3.64 s，退出 0。跳过缺少 samtools（2）和 bgzip（1）。
- `python3 -m ruff check primer3 tests`：All checks passed，退出 0。
- 本地隔离目录复用上一轮锁定依赖与可执行工具，Python 3.14.6；3.15 继续挂起。首次沙箱 TestClient 停滞后主动停止，改用允许本地线程的环境并设置超时，不将其算作通过。

本轮区间读取修改限于上述模块及测试；全量门禁另发现并修复上传竞态，见下节。前端无修改，前轮 589 项结果不冒充本轮重跑。回滚单元为 `_read_sequence_span`、两个调用函数及对应 4 项测试；前轮流式读取、CDS、P4 和图标修改保留。

## 500 MiB 单行参考测量

AMD Ryzen 7 8845HS、Linux x86_64、Python 3.14.6、`/tmp` tmpfs。固定参考 DNA SHA256 `b7eab25431136e88f39eb310c56559a4f23b5fb8426cf0adb175de08c20c7f44`，每组 5 个独立进程，读取 200 bp。计时不含解释器启动/导入，RSS 包含解释器；基线为上一轮有界流式修复后、区间修复前的源码。测试可能并发运行，缓存状态未控制，不能把单次延迟或不同位置的非单调耗时解释为存储性能规律。

| 0-based 起点 | 版本 | P50 / P95 (ms) | 峰值 RSS (KiB) |
| --- | --- | --- | --- |
| 0 | 修复前 | 2539.74 / 2589.90 | 1,147,996 |
| 0 | 修复后 | 0.23 / 0.38 | 122,692 |
| 262,144,000 | 修复前 | 2288.13 / 2452.81 | 1,147,340 |
| 262,144,000 | 修复后 | 120.57 / 121.37 | 122,872 |
| 524,287,800 | 修复前 | 1047.55 / 2313.96 | 1,147,196 |
| 524,287,800 | 修复后 | 87.44 / 129.38 | 123,148 |

命令：`PYTHONPATH=$P/snapshot:$P/deps:$R/.venv/lib/python3.14/site-packages OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 /tmp/primer-region-benchmark.py`，退出 0。`P=/tmp/primer-followup-20261016`，`R` 为仓库绝对路径。全部结果与独立文件 seek/read 相等。[脚本](evidence/2026-10-16-region-read/benchmark.py)、[全部样本/机器/源码摘要](evidence/2026-10-16-region-read/benchmark.json)。测量使用上一轮的本地合成文件，没有读取用户实际基因组。

生产 API 检查：`timeout 150 python3 /tmp/primer-region-http.py`，退出 0；上传 1 MiB 单行混合大小写 DNA，完成实际索引并读取位置 1 / 524288 / 1048576，返回区间与独立切片一致。通过 TestClient 调用生产路由，不等于真实网络浏览器验收。第一次检查仅等待 10 s，索引仍运行而提前结束；显式配置本地 BLAST 工具并延长有界等待后完成。[脚本](evidence/2026-10-16-region-read/http.py)、[结果](evidence/2026-10-16-region-read/http.json)。

打包：在独立 `package-snapshot` 更新本轮模块后，`python3 -m build --no-isolation --outdir /tmp/primer-region-packages` 退出 0；`scripts/verify-wheel.py` 与 `scripts/verify-sdist.py` 均退出 0。模块 + 41 个静态文件在两个包中逐字节相同，[包摘要与对账](evidence/2026-10-16-region-read/package-content.json)。这是 Linux wheel/源码包检查，不代表 macOS/Windows 便携包验收。

原始记录位于 [evidence/2026-10-16-region-read](evidence/2026-10-16-region-read/)。Python 3.15 仍挂起；k-mer 召回、真实浏览器、容器、跨平台和多日运行项继续开放。

复测说明：保留执行时的原始脚本；其中临时 `package-snapshot` 已被后续构建更新。重放时应将脚本 `BASE` 指向本证据目录的 `baseline-fasta-stream.py`，该文件从前轮 wheel 还原，并已校验与测量 JSON 的基线摘要一致；不要直接使用已更新的临时副本作基线。

## 全量发现的上传清理竞态

首次全量结果为 **1 failed / 1619 passed / 4 skipped**（退出 1，380.11 s），失败为 `test_double_complete_reuses_one_job_and_publishes_one_genome`：重复完成请求在后台已删除部分分块、尚未写出发布 manifest 时返回 400 `upload_chunks_missing`。[完整失败记录](evidence/2026-10-16-region-read/full-before-race-fix.log)。这不是通过结果，也没有通过重试掩盖。

新增屏障回归在该清理间隙暂停 worker，修复前稳定失败（退出 1，3.57 s），见 [复现](evidence/2026-10-16-region-read/upload-race-red.log)。修复 `api/v1/genome.py::complete_upload`：先复用活动任务，再检查可能被后台移走的文件。新增 `workers/executor.py::reuse_active`，使用已有所有者、任务类型与摘要去重索引 O(1) 查找；没有所有者、其他所有者、不同任务类型或任务已终止均不复用，保留去重计数与持久化。

验证：`timeout 180 python3 -m pytest tests/test_p1_upload_complete_async.py tests/test_upload_chunk_api.py tests/test_job_executor_scheduler.py -q -rs -o addopts='' -o faulthandler_timeout=90`，**33 passed**，6.62 s，退出 0；[日志](evidence/2026-10-16-region-read/upload-race-focused.log)。Ruff 再检查通过，退出 0。修复前的真实失败与修复后的结果分别记录。

该修复单独回滚：`complete_upload` 的预先复用逻辑、`JobExecutor.reuse_active`、清理屏障与所有者隔离测试，以及上传 API 测试桩中的对应方法。不要回滚前轮上传哈希/拼接优化。全量门禁随后重新执行。

修复上传竞态后再次打包到 `/tmp/primer-region-final-packages`：构建、wheel/sdist 结构检查均退出 0，三处后端模块 + 41 个静态文件在两个包中相同，[最终包摘要](evidence/2026-10-16-region-read/package-content-final.json)。`timeout 60 python3 /tmp/primer-region-wheel-smoke.py` 从最终解包 wheel 导入、执行原生 Tm 并检查健康页/首页，均 200，退出 0；[启动记录](evidence/2026-10-16-region-read/wheel-smoke.log)。此前包仅作为中间产物，不作为最终交付证据。

最终全量命令（本地 snapshot，继承上文 `P`/`R`）：

```bash
env -u ALL_PROXY -u all_proxy -u HTTP_PROXY -u http_proxy -u HTTPS_PROXY -u https_proxy \
  PYTHONPATH="$P/deps:$R/.venv/lib/python3.14/site-packages" \
  PATH="$P/tools/ncbi-blast-2.17.0+/bin:$P/tools/bowtie:$PATH" \
  PRIMER_DATA_DIR="$P/region-full-final-data" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  timeout 900 python3 -m pytest tests/ -q -rs -o faulthandler_timeout=120
```

本轮保留继承的所有工作树修改，没有提交、推送或发布。浏览器、Docker、全平台便携包和多日运行均未在本轮宣称完成。

最终全量 **1622 passed / 4 skipped / 1 warning**，392.58 s，退出 **0**，见 [最终日志](evidence/2026-10-16-region-read/full-final.log)。跳过：samtools 缺失 2 项、bgzip 缺失 1 项、未准备 4.09 GiB 烟草参考 1 项；BLAST 真实工具测试本次在全量中执行。保留现有 Starlette/httpx 弃用警告，未改依赖。

最终源码/测试共七个文件与执行快照及 `environment.json` 摘要一致；`git diff --check` 退出 0。前端源码无本轮改动；前端历史门禁仍以此前记录为准，没有重复构建或声称本轮浏览器验收。
