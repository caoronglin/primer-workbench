# W8 本机验证记录

日期：2026-08-29（本会话环境）

## 启动方式

```bash
XDG_CACHE_HOME=$PWD/.mamba-cache mamba run -n opencode \
  python -m uvicorn primer3.web.app:create_app --factory --host 0.0.0.0 --port 8000
```

服务监听在 `0.0.0.0:8000`，并且下列接口返回成功：

- `GET /api/v1/health`：`{"status":"ok","service":"primer-web"}`。
- `GET /api/v1/ready`：数据目录、上传目录、任务目录和 Primer3 engine 均为 ready。
- `POST /api/v1/design`：使用 277 bp 合成模板、`num_return: 1`，HTTP 200 且返回一个候选引物对。

## 本机 API 延迟抽样

对同一 277 bp 合成模板的 `POST /api/v1/design` 串行执行 20 次（本机 loopback、无参考基因组特异性扫描）：

| 指标 | 实测 |
| --- | ---: |
| 样本数 | 20 |
| 中位数 | 170.49 ms |
| P95 | 177.99 ms |
| 最小值 | 169.96 ms |
| 最大值 | 181.84 ms |

结果满足发布表 H3.2 的 3 s 上限，**但仅代表上述本机、轻量模板路径，不代表 hg38 全基因组扫描性能**。

## B1 基准回归

2026-08-30 已将 B1 从 fixture 驱动的 `python-fake-bowtie` 改为真实 `BowtieService.check_genome` + `hybridization.binding_risk` 链路。B1 参考 FASTA 已随仓库提交并固定 SHA-256；基线同时冻结每一个 case 的产品 `will_amplify` 结果，避免聚合指标掩盖单例回归。GitHub Actions 通过受配置路径约束的 **Bowtie 1.3.1** 运行必需门禁，并校验版本、来源、DG 判据和 fixture 哈希；依赖不可用时 CI 失败而非跳过。本机可选执行仍允许以 `engine=unavailable` skip。B1 的 19 个可判定 case 实测为 TP=7、FP=6、TN=6、FN=0（precision 0.5385、recall 1.0、F1 0.7）；3 个 indel case 因 Bowtie 1 不支持 gap 被作为显式能力覆盖记录为 `not_screened`，没有被伪造为阴性。该结果不替代 B73 或 hg38 的真实全基因组资源测量。

## H3.4 前端 bundle 增量

2026-08-30 在包含当前未提交 searchable-select 改动的工作树中，使用 `git archive v3.4.9` 在隔离目录内、复用当前 `node_modules` 与 Vite 5.4.21 重新构建基线；再比较 gzip 压缩后的全部 JS、CSS 和 `index.html`（字体文件未计入，因为两侧文件相同）。基线为 **211,266 B / 206.314 KiB**，当前为 **226,497 B / 221.188 KiB**，增量 **15,231 B / 14.874 KiB**，低于 H3.4 的 15 KiB（15,360 B）上限 **129 B**。因此该 exact-working-tree 测量通过，但余量很窄；任何后续前端修改都必须重测，且当前尚未有 CI 自动门禁。

## 3.6.0 包构建

重新执行 `python -m build --outdir dist` 后，wheel 和 sdist 均构建成功。`verify-wheel.py` 确认 wheel 含 **27 个前端资源和 2 个原生扩展**；`verify-sdist.py` 确认 sdist 含 **27 个前端资源**。另直接读取两种归档中的 `primer3/web/services/bowtie_service.py` 与 `primer3/web/settings.py`，分别确认含有 `_INDEX_DIRECTORY_LOCK`、`bowtie_build_timeout_seconds` 与 `bowtie_build_threads`，说明最终工件包含并发索引恢复、B73 timeout 恢复及已串行化 builder 的内部线程配置。

最终工件 SHA-256：`primer_web-3.6.0.tar.gz` 为 `b566b213330c87c8bc3f9bc7356219a2a46f05e041f22bf65bdb56f98954f1f0`；`primer_web-3.6.0-cp314-cp314-linux_x86_64.whl` 为 `0b1c7d39836cfa2e8a08e20b209d8a8fa76ee4e48aa0a3bdef55d48478294b5c`。

## 浏览器 smoke

使用浏览器访问 `http://127.0.0.1:8000`，已验证：

- SPA 资源、`/api/v1/engine`、Bowtie/BLAST status 与 genomes 请求均为 HTTP 200。
- 在浏览器中提交相同模板后显示“找到 3 对引物”。
- 中英文切换正常；结果排序控件可切换到 Primer3 penalty 排序。
- 首次页面加载的 Core Web Vitals：TTFB 1.8 ms、FCP 64 ms、LCP 140 ms、CLS 0。

重新构建 `frontend/dist` 后，已通过 `scripts/sync-web-assets.mjs` 同步至 `primer3/web_assets`，刷新该 URL 后新 PrimerDesignPage bundle 的请求返回 HTTP 200。

## B73 全基因组验收状态

已使用已登记的 `Zm-B73-REFERENCE-NAM-5.0.fa`（约 2.182 Gb）提交 Bowtie `-v 3` 的全基因组验证。此前八个没有 manifest 的 `bowtie-index-*` 临时目录均经 `ps` 确认不存在运行中的 `bowtie-build` 后于 2026-08-30 清理，回收约 6.6 GiB；原始 FASTA、FAI、GFF 和任何已提交 job JSON 均未删除。

首次重新提交的设计 job 为 `158d23d7-06eb-4796-8011-06ffd5b1cfb0`，后台特异性 job 为 `c1031b58-b4ae-4ba5-8845-cc8d7baf8627`。该 job 的 BLAST 部分完成，但 Bowtie 首次建索引在旧的 3,600 秒上限后超时；临时目录按 `finally` 清理，未发布 `manifest.json` 或 partial sidecar，因此不能把该 job 当作 Bowtie 搜索验收。

已将可复用 Bowtie 索引构建的有限超时改为 `PRIMER_BOWTIE_BUILD_TIMEOUT_SECONDS`（默认 14,400 秒），仅影响 `_build_index`，不放宽已建索引后的搜索上限；配置、线程参数、timeout 后清理与可重试性回归共 **28 passed**。中间两次 retry（`075a4213-3c3c-445a-9838-d6e3e6b04652` 和 `6cb06318-c0fa-4907-82a8-274aca4e2e0d`）在 Host 进程会话结束时均被安全标为 `interrupted`，未发布 partial index。

最终 Bowtie-only retry `09f9801b-005e-45f6-8b53-b0d15fd43d62` 使用真实设计引物对与 Bowtie `-v 3` 完成：从 `2026-08-29T19:59:14Z` 到 `21:14:43Z` 共约 **4,528.8 秒（1 小时 15 分 29 秒）**。运行超过旧的 3,600 秒上限后仍继续，最终发布了 6 个 `genome*.ebwt` sidecar。该运行同时采用目录级 OS 进程锁和 Linux PID start-time identity：参与的 worker 会串行完成 ready-check、清理、构建和发布；新的异常构建只会在 owner 确认退出或 PID identity 不匹配时回收，历史无 marker 目录仍需人工确认。

最终 B73 Bowtie 报告为 1 对引物、95 个命中（left 38、right 57；均含 1 个 2-mismatch best hit），无截断；没有形成合格方向/距离的成对 amplicon，因此该对为 `warning` / `unclassified`，不是假阳性 `pass`。

### B73 搜索峰值 RSS（与首次索引构建分离）

在已发布的 B73 index 上，用服务相同的 `-f -a --best -v 3 -p 4 -S` 参数对同一对引物直接运行 Bowtie：2 条 query、95 个 alignment、wall time **1.42 秒**、无 swap，`/usr/bin/time -v` 的 Maximum resident set size 为 **1,757,224 KiB（约 1.676 GiB）**。该值低于 2 GiB，且是搜索子进程而不是 `bowtie-build` 的 3.8–4.0 GiB 建索引 RSS。它完成了本次用户指定的 B73、无 Docker 搜索验收；不能把 B73 结果改写为 hg38 的正式 H3.1 结论。

### 首次索引提速说明

B73 的上述 75 分钟首次构建使用了旧的单线程调用。已验证本机 Bowtie 1.3.1 支持 `bowtie-build --threads`，现在由 `PRIMER_BOWTIE_BUILD_THREADS` 控制单个已串行化 builder 的内部并行度，默认 **4**、取值范围 1–16，并会被主机 CPU 数限制。它不会同时启动多个针对同一基因组的 builder，也不会改变搜索参数或 index 发布锁；已发布 index 会直接复用，只有新的或明确重建的 index 才使用该设置。小型 FASTA 已以 `--threads 1` 与 `--threads 4` 构建：6 个 sidecar 均逐字节一致，去除 SAM 的命令行 `@PG` header 后搜索记录也一致；同一 fixture 经 `BowtieService._build_index`（线程数 4）也成功发布了 manifest 与完整 6 sidecar。这验证了本地 Bowtie 1.3.1 的基础等价性和服务调用路径。尚未把 B73 多线程耗时宣传为实测倍数。内存受限的 Host 应设置为 `1`。

## 尚未能验收的外部门禁

以下项不得以本记录替代：

1. H3.1 的正式阈值以 hg38 为对象；已完成的 B73 搜索事实不能替代 hg38 的门禁。

Docker 已按当前验收范围明确排除。
