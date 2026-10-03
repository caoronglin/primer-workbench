# 容量、并发与运行约束

> 日期：2026-09-17
> 状态：参考（与当前代码一致；测量类结论标为未验证）
> 基线提交：`e5e0123` + 第二轮 Batch A/B/C 未提交改动

本文记录部署与容量相关的硬约束和经验值。它们来自源码与框架语义，不代替压测。

## 1. 单进程约束

`JobExecutor`、去重索引、job owner 能力、`jobs/` 持久化任务都在**单进程内存**中：

- 不要给 uvicorn 加 `--workers N`。多进程会导致任务在 A 进程排队、轮询打到 B 进程 404、去重失效、`cleanup_expired` 互相删记录。
- 并发靠 `PRIMER_MAX_WORKERS`，不是靠进程数。
- 重启会中断未完成任务（标记为 `interrupted`），这是预期行为。

## 2. 三类并发上限（互不相同）

| 上限 | 控制项 | 默认 | 说明 |
|---|---|---|---|
| 持久化任务 | `PRIMER_MAX_WORKERS` + 车道 | 4 / io 2 / external 2 | 批处理、基因组索引、Bowtie/BLAST 任务 |
| 同步 API 请求 | 框架 anyio 线程池 | 40 | `/design`、`/sequence/*`、`/thermo`、`/quality/analyze` 等同步端点；**不受** `PRIMER_MAX_WORKERS` 约束 |
| 连接数 | uvicorn `--limit-concurrency` | 128（容器 CMD） | 含打开的 SSE 流（每个任务详情页 1 条） |

同步端点每个请求最多携带 `MAX_REQUEST_SEQUENCE_LENGTH = 10,000,000` 字符（约 10 MB）。40 个并发同步请求的理论上界约 400 MB 文本，尚未实测。

## 3. 线程安全与并行度

`primer3/bindings.py` 对所有热力学调用（发夹/同源二聚体/异源二聚体/Tm）持有进程级 `RLock`，`design_primers` 不在锁内。

- 设计流程可并行；二聚体/发夹密集的阶段（特异性质检、质量评分）会串行。
- 因此 `PRIMER_MAX_WORKERS` 超过 CPU 核数收益递减，且不会让 thermo 阶段变快。
- 该锁是为进程级全局 scratch 状态而保留的线程安全措施，不要为了“提速”移除。

## 4. 磁盘与内存预算

| 资源 | 控制项 | 默认 | 备注 |
|---|---|---|---|
| 原始上传 | `PRIMER_MAX_UPLOAD_SIZE` | 8 GiB | 必须在应用 / Compose / 反向代理三层对齐 |
| 解析内存 | `PRIMER_MAX_PARSE_SIZE` | 256 MiB | 不得超过上传上限；序列与批处理解析器物化输入 |
| 解压总量 | `PRIMER_MAX_EXPANDED_SIZE` | 8 GiB | 单个压缩上传解压后的总字节上限；不得小于解析上限 |
| 解压比 | `PRIMER_MAX_COMPRESSION_RATIO` | 200 | 单个压缩上传的解压后/压缩后字节比上限 |
| JSON 文本 | `MAX_REQUEST_SEQUENCE_LENGTH` | 10,000,000 字符 | 见第 2 节 |
| 上传暂存 | `PRIMER_UPLOAD_TTL_HOURS` | 72 h | 中断的分片上传目录 |
| 任务历史 | `PRIMER_JOB_TTL_HOURS` / `PRIMER_JOB_HISTORY_MAX_RECORDS` | 168 h / 500 | 超限结果写入 gzip sidecar |
| 窗口索引缓存 | `PRIMER_BOWTIE_WINDOW_CACHE_LIMIT` | 64 / 基因组 | 10 KB 窗口的 Bowtie 索引目录 |
| 清理周期 | `PRIMER_CLEANUP_INTERVAL_SECONDS` | 3600 s | 0 = 只在启动时清理 |

数据目录在**新建时**为 `0700`；已存在的目录保持运维设置的权限。文件权限沿用进程 umask（目录 0700 已阻断其他账号的遍历）。

## 5. 资源经验值

| 主机 | `PRIMER_MAX_WORKERS` | io / external | `PRIMER_BOWTIE_BUILD_THREADS` |
|---|---|---|---|
| 2 核 / 4 GB | 2 | 1 / 1 | 1 |
| 4 核 / 8 GB | 4 | 2 / 1 | 2 |
| 8 核 / 16 GB | 6 | 2 / 2 | 4 |

Bowtie 建索引与 BLAST 建库是内存大户；内存受限时先降 `PRIMER_BOWTIE_BUILD_THREADS` 与 `PRIMER_JOB_EXTERNAL_WORKERS`。

**内存预警（2026-09-27 上限调整后）**：`PRIMER_MAX_PARSE_SIZE` 提到 256 MiB 后，物化型解析路径的峰值内存约为输入大小的 **3 倍**（`read_upload_limited` 的 `parts` + `join` + `decode`，实测线性：64 MiB→192 MiB、128 MiB→384 MiB），即单请求瞬时约 **768 MiB**；256 MiB 级 CSV 批处理还会再叠加 DataFrame 副本（约 0.75–1.5 GiB）。因此 **2 核 / 4 GB 档位不再安全**：请把该档位的 `PRIMER_MAX_PARSE_SIZE` 下调（例如 64 MiB），或把内存提到 8 GB 以上。并发上界同理放大：同步 JSON 文本端点按 anyio 线程池（40）估算，文本驻留理论上界由约 40 MB 升到约 **400 MB**（未压测）。

**容器暂存**：`docker-compose.yml` 把 `TMPDIR` 指向数据卷（`/data/primer-data/tmp`，磁盘），并把 `/tmp` tmpfs 显式限制为 `1g`。Starlette 的 multipart 暂存跟随 `TMPDIR`，因此大文件上传落在磁盘而不是内存；若自行部署时把 `TMPDIR` 指到不存在的位置，`tempfile` 会静默回退到 `/tmp`，加固随之失效。

## 6. 未验证

- 未做并发压测（429/413/SSE 慢消费者）与 RSS/耗时测量。
- 未在真实容器中验证 `read_only` + `tmpfs` 组合（本环境无 Docker）。
- hg38 规模的内存门禁仍未完成（见 `docs/optimization/full-stack-accuracy-plan.md`）。
