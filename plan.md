# Primer3 Workbench 审计与修复计划（第二轮：安全 / 正确性 / 部署运行）

> 日期：2026-09-16（2026-09-26 状态复核）
> 状态：**实施完成，开放项集中在环境验收与 CI 计费**。Batch A/B/C/D 已实施并有验证记录；§10 复核已执行；§11 的完整发布门禁已随 3.8.5 通过（`scripts/release-gate.sh` exit 0：后端 628 passed、前端 201 tests、wheel/sdist verified）。未闭环项见 §7：Docker 运行时、真实浏览器、并发压测、长驻进程，以及 GitHub Actions 自 2026-09-25T16:20Z 起被账户计费拦截（v3.8.4/v3.8.5 便携包与 GitHub Release 未产出，最新已发布 release 为 v3.8.3）。记录见 [Batch A](docs/optimization/2026-09-17-batch-a-verification.md)、[Batch B](docs/optimization/2026-09-17-batch-b-verification.md)、[Batch C](docs/optimization/2026-09-17-batch-c-verification.md)、[Batch D](docs/optimization/2026-09-17-batch-d-gapped-verification.md)。
> 审计基线：`auto/audit-hardening-2026` @ `e5e0123`，工作树干净（审计过程未修改受版本控制的文件）
> 上一轮：[plan 第一轮](docs/optimization/2026-09-15-audit-execution.md)（Batch -1 → 3 已实施）；该文档保留为历史证据，其结论不再作为本轮施工依据。
> 证据口径见 §1.2；本轮**未新增**任何科学判据、Tm 模型、3′ 规则或评分常数的改动。
> 2026-09-25 复核：第二轮批次的历史结论保留；当前工作区的补验证与文档处理方案见 §10。§2 的数字只代表 2026-09-16 基线，不代表当前门禁结果。

---

## 0. 执行摘要

本轮从「安全边界 / 正确性 / 部署运行」三个方向审计，未确认 P0。现有走查与测试不构成“没有科学错误、数据损坏路径或安全漏洞”的证明。下列清单保留审计时的问题编号；实施状态以各批次记录为准。

已确认的主要问题：

| 级别 | 数量 | 主题 |
|---|---|---|
| P1 | 3 | `PRIMER_CORS_ORIGINS=*` 反射任意 Origin 且允许凭据；`.env` 中的 `PRIMER_CORS_ORIGINS` 被静默忽略；`PRIMER_LOCAL_DATA_ROOT=` 空值把数据根解析为进程 CWD |
| P2 | 5 | 413 响应缺 CORS 头；导出 CSV/XLSX 公式注入；dict 体端点无长度上限；Bowtie 窗口缓存与残留上传无回收路径；数据目录权限依赖 umask |
| P3 | 5 | Cookie `secure=False`；同步端点并发不受 `PRIMER_MAX_WORKERS` 约束；thermo 全局锁限制并行度；无周期性清理/限流/日志级别配置 |

P1 三项都**藏在看起来合理的配置写法后面**：默认配置（回环监听 + Compose `127.0.0.1:8000:8000`）下不会自动触发，但只要按文档复制 `.env.example`、或为反向代理把 CORS 打开，就会踩中。

推荐顺序：

```text
Batch A  安全与配置契约止血（P1，最高优先）
    ↓
Batch B  输入/输出边界（P2-1/2/3）
    ↓
Batch C  运维与部署加固（P2-4/5、P3、Compose/Dockerfile）
    ↓
Batch D  科学证据闭环（沿用第一轮 Batch 4，需所有者决策）
```

第一轮的 Batch 4/5 与浏览器验收事项继续在本文件 §7 登记，不重复施工。

---

## 1. 审计范围、方法与证据口径

### 1.1 范围

- 后端：`primer3/web`（app/settings/中间件/API/服务/执行器/存储）、vendored `primer3` 绑定。
- 部署面：`Dockerfile`、`docker-compose.yml`、`.env.example`、README 配置表、`scripts/release-gate.sh`、CI。
- 数据面：上传/索引/任务持久化、导出、缓存目录增长、数据目录权限。
- 不含：科学判据本身的正确性（Tm/3′/评分），它们只在 §7 作为证据债登记。

### 1.2 证据等级

| 等级 | 含义 |
|---|---|
| **已复现** | 本轮实际运行命令/TestClient 得到输出，附命令与输出 |
| **源码确认** | 由源码、配置可直接确定，附 `文件:行号` |
| **框架语义** | 依赖第三方库（FastAPI/Starlette/anyio）行为，附库内证据 |
| **未验证** | 需要外部工具、浏览器或大数据集，本轮不具备条件 |

任何「优化收益」类结论本轮一律不写；只写缺陷与可验证的验收方式。

### 1.3 本轮环境

- Python 3.14.6（仓库 `.venv`），原生扩展已编译；Node v26.8.1 / npm 11.19.0，`frontend/node_modules` 已安装。
- 未安装 Bowtie / samtools（B1 基准与 samtools 索引用例因此 skip）。
- 无浏览器与 DevTools MCP，未做 a11y / LCP / INP 实测。

---

## 2. 本轮实跑基线（原始结果）

```text
.venv/bin/python -m pytest tests/ -q             -> 509 passed, 3 skipped, 1 warning (46.7s)
.venv/bin/python -m pytest tests/ -q -rs         -> skip 原因：
    tests/benchmark/test_b1_offtarget.py:31      engine=unavailable: 需要 Bowtie/bowtie-build
    tests/benchmark/test_b1_offtarget.py:103     engine=unavailable: 需要 Bowtie/bowtie-build
    tests/test_fasta_indexer.py:82               samtools is optional
.venv/bin/python -m ruff check primer3 tests     -> All checks passed (exit 0)
.venv/bin/python scripts/check-version-sync.py   -> Version sources are in sync (exit 0)
cd frontend && npm run lint                      -> exit 0
npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true
                                                 -> 26 files / 161 tests passed (exit 0)
npm run build                                    -> exit 0 (1.82s)
node scripts/check-frontend-budget.mjs --report  -> 243630 B gzip, +0 B vs baseline
frontend/dist vs primer3/web_assets              -> 32/32 文件 SHA-256 全一致（逐文件比对脚本）
git status --porcelain                           -> 空（审计只读；dist 为 gitignore 产物）
```

已确认**正确**的安全实现（本轮复核，无需改动）：

- genome 路径经 `^[0-9a-f]{64}$` 校验：`primer3/web/repositories/upload_repository.py:12`、`primer3/web/storage/uploads.py:1051,1085`。
- tar 解包有 zip-slip 校验且分派到临时目录：`primer3/web/services/blast_service.py:303-309`。
- gzip 上传解压有上限：`primer3/web/storage/uploads.py:668`。
- 任务按 owner 能力隔离：`primer3/web/job_owner.py`、`primer3/web/workers/executor.py:1173-1186`。
- 未检测/截断/失败状态不会被归一成 `pass`：`primer3/web/workers/executor.py:29-45`。
- 全仓库无 `eval/exec/pickle/yaml.load/shell=True`，无硬编码密钥（本轮 grep 实测）。

---

## 3. 问题清单

### 3.1 P1

#### P1-1 `PRIMER_CORS_ORIGINS=*` 时反射任意 Origin 且允许携带凭据

- **位置**：`primer3/web/app.py:155-168`（`os.getenv` 在 :157，`allow_credentials=True` 在 :166）。
- **证据等级**：已复现。

```bash
PRIMER_CORS_ORIGINS='*' PRIMER_DATA_DIR=/tmp/primer-audit python - <<'EOF'
from fastapi.testclient import TestClient
from primer3.web.app import create_app
r = TestClient(create_app()).get("/api/v1/health", headers={"Origin": "https://evil.example"})
print(r.headers.get("access-control-allow-origin"), r.headers.get("access-control-allow-credentials"))
EOF
# 实际输出: https://evil.example true
```

- **根因**：Starlette 在 `allow_all_origins and allow_credentials` 分支把请求 Origin 原样回写（`starlette/middleware/cors.py` 的 `send()` / `allow_explicit_origin()`）。
- **影响**：通配符误配置会放宽 CORS 响应头边界。TestClient 结果不证明真实浏览器可读取全部数据：网络可达性、浏览器私网访问策略、SameSite cookie 与任务 owner 校验仍独立生效。不得将 CORS 当成身份认证。
- **修复方案**（建议 1+2 同时做，3 作为纵深）：
  1. 把 `cors_origins` 收进 `Settings`；值含 `*` 时直接 `raise ValueError`（fail-fast，不静默降级）。
  2. `allow_credentials` 仅在「显式名单且不含 `*`」时为 True。
  3. 非回环绑定时强制要求显式 origins（与 `SECURITY.md` 部署模型一致）。
- **验收**：新增测试断言 `PRIMER_CORS_ORIGINS='*'` 启动失败；`Origin: https://evil.example` 请求不带 `access-control-allow-origin`。

#### P1-2 `.env` 中的 `PRIMER_CORS_ORIGINS` 被静默忽略

- **位置**：`primer3/web/app.py:157` 直读 `os.getenv`；`Settings` 的 `env_file=".env"` 不会写回 `os.environ`。
- **证据等级**：已复现。

```bash
mkdir -p /tmp/cors-env && printf 'PRIMER_CORS_ORIGINS=http://example.test\nPRIMER_DATA_DIR=./data-from-dotenv\n' > /tmp/cors-env/.env
cd /tmp/cors-env && PYTHONPATH=/home/rlcao/Documents/primer python - <<'EOF'
from fastapi.testclient import TestClient
from primer3.web import create_app
print("ACAO:", TestClient(create_app()).get("/api/v1/health",
      headers={"Origin": "http://example.test"}).headers.get("access-control-allow-origin"))
EOF
# 实际输出: ACAO: None   （而 PRIMER_DATA_DIR 从同一 .env 正常生效）
```

- **影响**：README「Copy `.env.example` to `.env` to get started」与 `.env.example:8` 都把该变量当普通设置项，实际只有进程环境变量生效。用户按文档配置得不到预期行为，且与 P1-1 叠加时无法察觉自己改的是哪一份。
- **修复方案**：收进 `Settings`（同步删除 `tests/test_config_contract.py:21-27` 的 whitelist 条目），或在应用构建前显式 `load_dotenv()`。
- **验收**：`.env` 场景回归测试（本轮 512 个测试不会发现该问题）。

#### P1-3 `PRIMER_LOCAL_DATA_ROOT=`（空值）把数据根解析为进程 CWD

- **位置**：`primer3/web/settings.py:34`（`Path | None`，未开 `env_ignore_empty`）；`.env.example:14` 就是空值写法。
- **证据等级**：已复现。

```python
os.environ['PRIMER_LOCAL_DATA_ROOT'] = ''
Settings(_env_file=None).local_data_dir   # -> PosixPath('.')
```

- **影响**：按文档复制 `.env.example` 后，`POST /api/v1/local-data/catalog`（`primer3/web/api/v1/local_data.py:11` → `primer3/web/services/local_data_service.py:31,48-67`）会以启动目录为根，最多枚举 5000 个文件名/大小/修改时间。不泄漏文件内容，但泄漏主机目录结构，且「未设置」与「空字符串」被静默合并。
- **修复方案**：`SettingsConfigDict(env_ignore_empty=True)`，或对 `local_data_root` 加 `mode="before"` validator 把 `""` 归一为 `None`。
- **验收**：`PRIMER_LOCAL_DATA_ROOT=` 时 `local_data_dir == data_dir/"local-data"`；新增 `.env.example` 场景测试。

### 3.2 P2

#### P2-1 超过体积上限的 413 响应缺少 CORS 头

**状态：已修复（2026-09-17）** — CORS 中间件改为最后注册（最外层），413 现在携带 `access-control-allow-origin`、`access-control-allow-credentials` 与 `x-request-id`；未授权 Origin 仍不回写。详见 [Batch B 验证](docs/optimization/2026-09-17-batch-b-verification.md)。

- **位置**：`primer3/web/logging.py:11-60`（`RequestBodyLimitMiddleware` 直接 `send` 裸响应）；注册顺序 `primer3/web/app.py:170` → `primer3/web/logging.py:86-91`。
- **证据等级**：已复现（1 MiB 上限 POST 2 MiB，带 `Origin: http://localhost:5173`）。

```text
status: 413
响应头: content-type / content-length / x-request-id / x-response-time —— 无 access-control-allow-origin
同一实例的小请求: access-control-allow-origin: http://localhost:5173
```

- **根因**：Starlette `add_middleware` 头插，`RequestBodyLimitMiddleware` 位于 `CORSMiddleware` **外侧**，拒绝响应不经过 CORS。
- **影响**：跨源客户端（如从 3080 或其他端口提供静态包）拿不到 413 JSON，只看到不透明的 CORS/网络错误。Vite `/api` 代理开发路径（`frontend/vite.config.js:21-26`）不受影响。
- **修复方案**：让 CORS 成为最外层（后注册），或在 `_reject()` 中带上与允许 Origin 一致的 CORS 头。
- **验收**：跨源超大请求返回 413 且带 `access-control-allow-origin`。

#### P2-2 导出 CSV/TSV/XLSX 公式注入

**状态：已修复（2026-09-17）** — 导出前对以 `= + - @ \t \r` 开头的文本单元格加 `'` 前缀；数值列、Boulder-IO 与 JSON 导出不变。真实 Excel/LibreOffice 行为仍未验证。

- **位置**：`primer3/web/services/export_service.py:194-199`（`to_csv`/`to_tsv` 不做前缀转义）、`:52`/`:68`（`name`、`template_name` 原样写入）、`:200-230`（XLSX）。
- **数据来源**：批量输入文件的用户列（`primer3/web/api/v1/batch.py:91-99`）与设计请求的 `sequence_name`。
- **证据等级**：已复现。

```python
ExportService().pairs_to_dataframe(pairs, name='@SUM(1+1)*cmd').to_csv(index=False)
# 仅证明公式样式字符串未转义；没有验证 Excel 或 DDE 执行。
```

- **影响**：外部表格内容可能被电子表格软件解释为公式；CSV 引号并非公式转义。XLSX 单元格类型与具体软件行为尚需安全、无外部效果的验证，不能据此声称已发生命令执行。
- **修复方案**：导出前对字符串列做 `= + - @ \t \r` 前缀加 `'`，或让 openpyxl 以 `data_type="s"` 写入。
- **验收**：以 `=1+1`、`@SUM(1)` 为 `name` 的导出断言带转义前缀。

#### P2-3 dict 体端点没有长度上限

**状态：已修复（2026-09-17）** — 新增 `MAX_REQUEST_SEQUENCE_LENGTH = 1_000_000`（与 `MAX_DESIGN_SEQUENCE_LENGTH` 同源）与 `enforce_text_length()`；序列端点、`/primer3/run`、`/quality/analyze`、`/api/thermo`（schema）及 legacy 路由均已限长。`/sequence/filter` 与 `/sequence/analyze` 的“上报/剔除杂字符”语义刻意保留，未加碱基集硬校验。

- **位置**：`primer3/web/api/v1/sequence.py:13,23,33,54`；`primer3/web/api/v1/primer3.py:97,143-151`（`clean_arg_sequence` 只 strip+upper，无长度与字母表校验）；`primer3/web/api/v1/thermo.py:19` 同类。
- **证据等级**：源码确认。
- **影响**：唯一上限是全局 `PRIMER_MAX_UPLOAD_SIZE`（默认 4 GiB）。这些端点是同步 `def`，整段字符串驻留内存；`MAX_DESIGN_SEQUENCE_LENGTH=1e6` 只约束 `/design`。
- **修复方案**：给这些端点加 `max_length`（建议 ≤1 MiB，或与 `MAX_DESIGN_SEQUENCE_LENGTH` 对齐）并做碱基集校验。
- **验收**：超长/非法字符请求返回 422 且不进入服务层。

#### P2-4 两处磁盘缓存无回收路径

**状态：已修复（2026-09-17）** — 新增 `primer3/web/maintenance.py`：启动时清理一次，之后按 `PRIMER_CLEANUP_INTERVAL_SECONDS`（默认 3600）周期清理；`bowtie_windows` 按 `PRIMER_BOWTIE_WINDOW_CACHE_LIMIT`（默认 64/基因组）保留最新条目，并在写入后即时剪枝。长期行为未在长驻进程中观察。

- **位置**：
  1. 10 KB 窗口索引 `primer3/web/services/bowtie_service.py:914`（每个 `genome/seqid/start/end/source-state` 组合一个目录，保留到基因组被删除）；
  2. 残留分片上传 `primer3/web/storage/uploads.py:1105-1114` 的 `cleanup_old` **只在 `primer3/web/app.py:101`（lifespan 启动）** 被调用一次。
- **证据等级**：源码确认。
- **影响**：`restart: unless-stopped` 的容器可能数月不重启，`tmp/<uuid>` 与 `bowtie_windows/*` 持续累积；中断的大文件分片上传可长期占盘。
- **修复方案**：加入后台周期任务（如每 1 h）调用 `cleanup_old`；对 `bowtie_windows` 加 LRU/上限或在清理中按 mtime 淘汰。
- **验收**：长驻进程测试（或注入时钟）证明超期目录被删除；`bowtie_windows` 不超过配置上限。

#### P2-5 数据目录权限依赖 umask

**状态：已修复（2026-09-17）** — `ensure_dirs()` 新建目录使用 0700 并显式 chmod；已存在目录保持运维设置的权限（有回归测试）。文件权限仍沿用 umask，目录 0700 已阻断其他账号遍历。

- **位置**：`primer3/web/settings.py:160-164` 的 `ensure_dirs()` 使用默认 `mkdir` 模式。
- **证据等级**：源码确认。
- **影响**：多用户主机上同机其他账号可能读取 `primer-data` 下的基因组与任务结果。Docker 路径已 `chown -R primer:primer`（`Dockerfile`），无此问题。
- **修复方案**：目录 `0o700`、文件 `0o600`；或在 README 明确要求私有/加密卷。
- **验收**：新建数据目录权限断言 `0o700`。

### 3.3 P3

| 编号 | 位置 | 问题 | 建议 |
|---|---|---|---|
| P3-1 | `primer3/web/app.py` | job owner cookie `secure=False`；HTTPS 反代下不带 Secure | **已修复（2026-09-17）**：按 `request.url.scheme == "https"` 决定；HTTP 本地仍可用。`samesite` 保持 `lax`（未收紧为 `strict`，避免影响现有入口） |
| P3-2 | `primer3/web/app.py:159` | CORS 默认名单含 README 未说明的 3080 | 删除或在 README 补说明 |
| P3-3 | 框架语义（本轮实测 anyio 默认 `total_tokens=40`） | `/design`、`/sequence/*`、`/thermo`、`/batch/analysis` 均为同步 `def`，最多 40 并发，**不受 `PRIMER_MAX_WORKERS`（默认 4）约束** | **已文档化（2026-09-17）**：见 [容量文档](docs/operations/capacity-and-runtime.md)；未加应用级信号量 |
| P3-4 | `primer3/bindings.py:56-62`、`70-549` | 进程级 `_THERMO_LOCK` 串行化全部二聚体/发夹/Tm 调用（`design_primers` 在 :558 未加锁，可并行） | **已文档化（2026-09-17）**：容量文档说明并行上限，不盲目调大 `PRIMER_MAX_WORKERS` |
| P3-5 | `primer3/web/logging.py:setup_logging` | 日志级别硬编码 INFO，无环境变量 | **已修复（2026-09-17）**：新增 `PRIMER_LOG_LEVEL` 并纳入契约测试 |

---

## 4. 部署与运行方式优化

### 4.1 两条铁律

1. **不要给 uvicorn 加 `--workers N`**。`JobExecutor`、`_active_dedupe`、job owner 能力、持久化任务目录都在单进程内存（`primer3/web/workers/executor.py`）。多进程会导致任务在 A 进程排队、轮询打到 B 进程 404、去重失效、`cleanup_expired` 互删记录。并发用 `PRIMER_MAX_WORKERS`（CPU 密集取 `nproc`，留 1 核给 I/O 与 UI）。
2. **Docker 内固定 `0.0.0.0:8000`**，只通过 Compose 端口映射改宿主机端口（`Dockerfile` CMD；`PRIMER_WEB_PORT` 与容器监听无关）。

### 4.2 Compose 加固（建议项，随 Batch C 落地）

```yaml
services:
  primer-web:
    init: true
    read_only: true
    tmpfs: [/tmp]
    security_opt: ["no-new-privileges:true"]
    cap_drop: ["ALL"]
    pids_limit: 512
    stop_grace_period: 30s          # 让 lifespan 把排队任务标为 interrupted
    deploy:
      resources:
        limits: {cpus: "4", memory: 8g}
    environment:
      - PRIMER_MAX_UPLOAD_SIZE=524288000   # 与 nginx client_max_body_size 一致
      - PRIMER_MAX_WORKERS=4               # ≈ CPU 核数
      - PRIMER_JOB_IO_WORKERS=2
      - PRIMER_JOB_EXTERNAL_WORKERS=1      # Bowtie/BLAST 内存大户
      - PRIMER_BOWTIE_BUILD_THREADS=2      # 建索引吃内存，别默认 4
```

注意 `.env.example` 默认 4 GiB 与 Compose 的 500 MB 不一致：**上传上限必须在应用 / Compose / 反向代理三层对齐**，否则表现为「进度到 100% 却报 413」或「反代先拒」。

### 4.3 反向代理（nginx）要点

```nginx
location / {
  proxy_pass http://127.0.0.1:8000;
  client_max_body_size 500m;                    # ≥ PRIMER_MAX_UPLOAD_SIZE
  proxy_read_timeout 3600s;                     # /genomes 校验大文件、/complete 同步路径
  proxy_buffering off;                          # SSE: /api/v1/jobs/{id}/events
  proxy_set_header X-Forwarded-Proto $scheme;
  limit_req zone=primer burst=20 nodelay;       # SECURITY.md 要求的限流
}
```

uvicorn CMD 建议补 `--proxy-headers --forwarded-allow-ips=127.0.0.1`（当前没有）与 `--limit-concurrency 64`。

### 4.4 运维清单

- **备份**：`/data/primer-data` 是唯一状态；`jobs/*.json` 为原子替换写入（`executor.py:_persist`），单文件级备份安全。
- **清理**：Batch C 落地周期清理后，把 `PRIMER_UPLOAD_TTL_HOURS` / `PRIMER_JOB_TTL_HOURS` 写进值班文档（当前不重启就永不清理）。
- **可观测**：`/api/v1/health`、`/api/v1/ready`、`/api/v1/jobs/queue` 已够本地使用；缺可配置日志级别（P3-5）。
- **非回环部署**至少同时做三件事：显式且非 `*` 的 `PRIMER_CORS_ORIGINS`、反代限流、关闭 `/docs` 与 `/openapi.json`。
- **容量经验值**：4 核 / 8 GB → `max_workers=4`、`job_io_workers=2`、`job_external_workers=1`、`bowtie_build_threads=2`；thermo 受全局锁限制，继续加 worker 收益递减。

---

## 5. 执行批次

### Batch A：安全与配置契约止血（P1-1 / P1-2 / P1-3）

**状态：已实施（2026-09-17），自动化验证通过，真实浏览器未验证。**

实际实现使用字段级 `NoDecode` + before validator 解析逗号字符串；仅归一 `local_data_root` 空白，不启用全局 `env_ignore_empty`。空 CORS 名单禁用跨源；3080 从默认移除但仍可显式配置（同时完成 P3-2）。新增 18 项测试，全量 527 passed / 3 skipped；详见 [验证记录](docs/optimization/2026-09-17-batch-a-verification.md)。以下为原施工范围，实际决策以上述记录为准。

改动文件：

- `primer3/web/settings.py`：新增 `cors_origins` 字段（含 `*` 拒绝）、`env_ignore_empty=True` 或 `local_data_root` 空值归一。
- `primer3/web/app.py`：从 settings 读 CORS；`allow_credentials` 条件化。
- `.env.example`、`README.md`：变量说明与空值语义。
- `tests/test_config_contract.py`：删除 whitelist 中的 `PRIMER_CORS_ORIGINS`；新增 `.env` 场景与空值场景测试。

验收：

- `PRIMER_CORS_ORIGINS='*'` 启动报错；`Origin: https://evil.example` 无 ACAO 回写。
- `PRIMER_LOCAL_DATA_ROOT=` 时 `local_data_dir == data_dir/"local-data"`。
- `.env` 中的 `PRIMER_CORS_ORIGINS` 生效。
- `python -m pytest tests/test_config_contract.py tests/test_settings.py -q` 通过。

回滚单位：单次提交，按文件 revert。

### Batch B：输入/输出边界（P2-1 / P2-2 / P2-3）

**状态：已实施（2026-09-17），自动化验证通过；真实浏览器与电子表格软件未验证。**

全量后端 554 passed / 3 skipped；前端 lint+161 tests+build 通过；资源同步无差异。详见 [Batch B 验证](docs/optimization/2026-09-17-batch-b-verification.md)。以下为原施工范围。

改动文件：

- `primer3/web/logging.py`：413 响应带 CORS；或调整 `primer3/web/app.py` 中间件顺序。
- `primer3/web/services/export_service.py`：公式前缀转义。
- `primer3/web/api/v1/sequence.py`、`primer3/web/api/v1/primer3.py`、`primer3/web/api/v1/thermo.py`：长度与碱基集上限。

验收：

- 跨源超大请求 413 且带 CORS 头。
- `=1+1` / `@SUM(1)` 导出被转义。
- 超长或非法字符请求 422。

回滚单位：按文件 revert（导出与中间件分开提交更好定位）。

### Batch C：运维与部署加固（P2-4 / P2-5 / P3）

**状态：已实施（2026-09-17），自动化验证通过；容器与真实代理未验证。**

清理间隔 3600s、窗口缓存上限 64/基因组（均可配置，0 关闭）；数据目录 0700；cookie 按 scheme 决定 Secure；新增 `PRIMER_LOG_LEVEL`；Compose 加固与 Dockerfile 代理参数已落地；新增容量文档。全量后端 576 passed / 3 skipped；前端 161 tests + build 通过。详见 [Batch C 验证](docs/optimization/2026-09-17-batch-c-verification.md)。

改动文件：

- `primer3/web/app.py` + `primer3/web/storage/uploads.py` + `primer3/web/workers/executor.py`：后台周期清理任务。
- `primer3/web/services/bowtie_service.py`：窗口缓存上限/淘汰。
- `primer3/web/settings.py`：目录权限、`PRIMER_LOG_LEVEL`。
- `primer3/web/app.py`：cookie Secure 策略。
- `docker-compose.yml`、`Dockerfile`：§4.2/§4.3 加固项。

验收：

- 超期 tmp 目录与超限窗口缓存被回收的测试（注入时钟或直接调用清理函数）。
- 数据目录权限断言 `0o700`。
- `docker compose config` 通过；容器 smoke 验证 8000 与宿主映射。

回滚单位：代码与部署配置分开提交；Compose/Dockerfile 可独立 revert。

### Batch D：科学证据闭环（沿用第一轮 Batch 4，需所有者决策）

**状态：已实施（2026-09-17）。** 所有者决策：indel/gapped 补 BLAST/gapped 判据；**以 BLAST 为准**；B2 公开数据集**不允许**；hg38 内存门禁**不做**。

已实施：BLAST 命中/配对/结果级 gapped 证据字段（`gapped`、`gap_openings`、`binding_basis`、`gapped_hit_count`、`criterion` 块），解析层基准 `tests/test_gapped_evidence.py`（3 passed），真实引擎基准 `tests/benchmark/test_b1_gapped_blast.py`（本机无 BLAST+ → skip，`PRIMER_REQUIRE_BLAST_ENGINE=1` 时转为硬门禁）。

**引擎裁决（以 BLAST 为准）**：后端 `_run_combined_specificity` 输出 `authoritative_engine` / `engine_authority`；前端 `recomputeCombinedValidation` 在 BLAST 已筛查时取其分数（不再取两引擎最小值），Bowtie 分数与 `specificity_conflict` 保留为证据；报告缺失或引擎失败仍为 `not_screened`（新增 `missing` 标记）。未改任何评分常数、3′ 规则、`cases.yaml` 或 `baselines.json`。

未完成/未验证：湿实验或独立数据集真值（不在本轮范围）；未新增 UI 徽标。真实引擎已复测：Bowtie 1.3.1（4 passed，metrics 与基线一致）与 BLAST+ 2.17.0+（1 passed，三个 indel 均 `will_amplify=true`）。详见 [Batch D 验证](docs/optimization/2026-09-17-batch-d-gapped-verification.md)。

- indel/gapped：补 BLAST/gapped 判据，或正式声明不支持。
- B2 公开数据集：建立带许可与版本的 `tests/benchmark/test_b2_public.py`。
- hg38（或等价规模）内存门禁：固定硬件与数据版本后测 RSS/耗时。

验收：每个样例有独立 ground truth；`not_screened` 语义保留；不改评分常数迎合基准。

---

## 6. 验收命令

```bash
# 后端
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m ruff check primer3 tests
.venv/bin/python scripts/check-version-sync.py

# 原生扩展（本机已编译，重建时执行）
make -C primer3/src/libprimer3 clean all
.venv/bin/python setup.py build_ext --inplace
.venv/bin/python -c "import primer3.p3helpers, primer3.thermoanalysis"

# 前端
cd frontend
npm ci
npm run lint
npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true
npm run build
cd ..
node scripts/check-frontend-budget.mjs
node scripts/sync-web-assets.mjs
git diff --exit-code -- primer3/web_assets

# 全量发布路径
bash scripts/release-gate.sh
```

Batch A/B 完成后各跑一次后端门禁；批次内新增测试必须先失败再修复（先写回归测试）。

---

## 7. 未验证事项与证据债

| 项 | 当前状态（2026-09-26 复核） |
|---|---|
| B1 真实 Bowtie 基准 | **已闭环**：Bowtie 1.3.1 位于 `./bin/bowtie`，默认门禁 `tests/benchmark` 15 passed、全量 0 skip（历史结论“复测 4 passed”保留） |
| B1 gapped 真实 BLAST 基准 | **已闭环**：`scripts/prepare_tools.py` 准备的 BLAST+ 下 gapped 用例随默认门禁通过，0 skip |
| 三个 indel case 的 B1 期望值 | **已闭环**：按“以 BLAST 为准”更新为 `will_amplify` 并由真实 BLAST+ 验证；湿实验真值仍需独立项目 |
| B2 公开数据集 | **按所有者决定关闭**：不允许引入外部数据集；不建立、发布说明不得声称已覆盖 |
| hg38 内存门禁 | **按所有者决定关闭**：不测量、不得声称已完成 |
| samtools 索引路径 | **已闭环**：samtools 已在 PATH，`tests/test_fasta_indexer.py` 6 passed、0 skip（2026-09-26 复测） |
| 浏览器 a11y / 键盘 / 缩放 | **部分收窄**：3.8.5 新增下拉键盘 jsdom 用例（前端 201 tests）；真实浏览器 / AT、200% 缩放、390×844 窄屏仍未验证 |
| LCP/INP/长任务 | 保持 **未验证**；不引用历史数字当结论 |
| hg38 内存（与上表重复行） | 同“hg38 内存门禁”：所有者决定不做 |
| 并发压力（429/413/SSE 慢消费者） | 仍未压测；保持 **未验证** |
| Docker 容器 smoke（`docker compose config`、`read_only`+`tmpfs`、`--limit-concurrency`） | 本环境无 `docker`；文件级契约见 `tests/test_deployment_hardening.py`，运行验收未做 |
| CORS 跨源真实浏览器行为 | 仅 TestClient 复现；真实浏览器未验证 |
| GitHub Actions / 便携包 / GitHub Release | **被账户计费拦截**（2026-09-25T16:20Z 起，job 0 步即失败）：v3.8.4/v3.8.5 便携包未产出，最新已发布 release 为 v3.8.3；恢复 Billing 后重跑 `gh run rerun 36210295600`（tag）与 `gh run rerun 36210292807`（main） |

---

## 8. 待项目所有者确认的决策

1. 已按批准方案执行：`PRIMER_CORS_ORIGINS` 收进 Settings，拒绝 `*`；空名单禁用跨源。
2. 已按批准方案执行：Batch C 包含 Compose/Docker 加固（回环端口映射不变，新增只读根文件系统、能力裁剪、资源上限与代理参数）。
3. 已按批准方案执行：清理间隔 3600s、`bowtie_windows` 上限 64/基因组，均可配置且 0 表示关闭。
4. 已按批准方案执行：indel/gapped 补 BLAST/gapped 判据（复用现有 BLAST 路径，不新增引擎、不改评分常数），并确定 **以 BLAST 为准**（引擎裁决见 Batch D 记录 §5）；B2 公开数据集不允许；hg38 不验证。

除以上四项外，Batch A/B 的施工路径已明确，不再增加开放式设计问题。

---

## 9. 文档联动

- 本文件已在 [docs/README.md](docs/README.md) 登记；Batch A/B 验证记录见 `docs/optimization/2026-09-17-batch-a-verification.md` 与 `2026-09-17-batch-b-verification.md`；后续批次完成后需继续追加记录（含 `日期 / 状态 / 基线提交`），并把本文件状态更新为实际进度。
- 完成项需写回状态；被替代的历史证据保留，不删除（见 `AGENTS.md` 文档规则）。

---

## 10. 2026-09-25 工作区复核与后续方案

> 日期：2026-09-25
> 状态：**已执行**（隔离检出全量门禁、真实引擎基准、浏览器验收、进程内边界检查均完成；Docker/真实跨源浏览器/429 实压/长驻进程仍未验证）。执行结果与证据：[2026-09-25 工作区复核与补验证记录](docs/optimization/2026-09-25-workspace-revalidation.md)。
> 复核期间修复 1 项产品缺陷（设计区域序列化导致「排除区域」输入使设计结果为空），未改任何科学判据、Tm 模型、3′ 规则或评分常数。
> 基线提交：`main` @ `c48cca0`；本节针对当前未提交工作区，不改写前述批次的历史验证结果。

### 10.1 已知事实与边界

- 6-luna 子代理完成只读排查，**未确认新的运行时缺陷**。未跟踪的 `crates/primer-tauri/` 只有弃用占位 crate；若将其纳入项目，`docs/project-architecture.md` 的“Rust 代码无残留”需要更新。`CHANGELOG.md` 对过去删除旧 Rust 层的记录仍是历史事实。
- `tests/test_design_api_specificity.py`、`tests/test_design_p0_validation.py` 有真实内容改动，方向与 BLAST-only 契约一致，但本轮没有通过运行验证。
- 用户确认：**真实引物特异性评分只使用全基因组 BLAST 报告**。Bowtie 可作为独立参考证据，但它的可用性、命中和分数均不能影响特异性分数、验证状态或候选资格；BLAST 缺失、失败、不完整或截断时维持 `not_screened`。
- 12 个脚本及 `AppRun` 的差异仅为 `100755 → 100644`，文件内容差异为 0；当前 SMB 挂载上相关文件实测模式为 664。先按环境/文件模式问题处理，不据此判定产品代码回归，也不顺手覆盖这些既有改动。
- 子代理执行 `python -m pytest tests/test_design_api_specificity.py tests/test_design_p0_validation.py -q`：**exit 2，收集阶段缺 FastAPI**；当前 `.venv/bin/python` 不存在。此结果既不是测试通过，也不是业务逻辑失败。计划写入前 `git diff --check`：**exit 0**。
- §7 中浏览器、Docker、跨源 SSE、长驻进程和并发压力等项目仍按**未验证**管理。不得把历史局部通过数当作当前发布门禁。

### 10.2 执行顺序

| 顺序 | 工作 | 完成标准 |
|---|---|---|
| 1. 固定输入 | 记录 `git status`、当前 HEAD、两份测试的补丁及未跟踪 crate 内容；在 `/tmp` 等本地文件系统准备隔离检出，并带入本次要验证的测试改动。保留原工作区及其文件模式差异。 | 隔离检出与原工作区的目标源码/测试内容一致；所有既有未提交文件可回溯。 |
| 2. 恢复可运行测试环境 | 按 `AGENTS.md` 安装 Python 3.14 开发依赖、构建原生扩展，并在隔离检出恢复 `primer3_core`、`ntthal`、`oligotm` 等二进制执行权限；记录工具版本。 | FastAPI、Primer3 扩展可导入；执行权限问题不再阻止测试收集。 |
| 3. 验证特异性改动 | 先运行上述两份定向测试，再运行 `tests/` 全量、Ruff、前端 lint/单线程 Vitest/build、版本与静态资源一致性检查；使用真实 BLAST+ 和已索引基因组运行全基因组及 gapped 用例，逐项记录 exit code、通过/跳过数和原因。Bowtie 专项测试只验证独立证据链，不作为特异性评分验收前置条件。 | 当前工作区的目标测试通过；有 BLAST 报告时评分只由 BLAST 决定，BLAST 不可用或证据不完整时维持 `not_screened`，Bowtie 成败不会改变这两种结果。 |
| 4. 用户流程验收 | 在真实浏览器检查排除区域输入到 API `excluded_regions`、Primer3 `SEQUENCE_EXCLUDED_REGION` 及结果展示；检查已索引基因组的 BLAST 特异性任务、结果合并和页面刷新。覆盖无基因组、BLAST 不可用、排队、失败、截断和完成状态，确保缺失证据保持 `not_screened`。即使 Bowtie 单独成功，也不能让 BLAST 未筛查结果显示通过。 | 每种状态有可观察的页面与 API 记录；页面评分与后端 BLAST 结果一致，排除区域有坐标明确的端到端样例。 |
| 5. 部署与压力验收 | 在具备 Docker 与浏览器的环境运行 Compose smoke、跨源 CORS/SSE、429/413、慢消费者及长驻清理检查。不能执行的项目保留为 `未验证`，说明环境限制。 | 有命令、退出码、环境和结果记录；未完成项目不写成发布通过。 |
| 6. 文档收口 | 确定占位 crate 的用途：若准备纳入版本控制，更新现行架构说明并明确它没有科学计算调用者；若只是临时文件，不纳入发布输入。保留 `CHANGELOG.md` 的历史删除记录。 | 当前架构描述与最终纳入版本控制的文件一致；新增验证记录后同步本计划与 `docs/README.md` 状态。 |

### 10.3 若出现真实失败

先用最小输入复现并给出 UI/API/服务或环境层的归因，再增加能失败的回归测试，随后只修对应路径。任何 Tm 模型、3′ 规则、评分常数或默认值变更必须另立科学设计与验证，不混入本次补验证。每个修复单独记录文件/符号、命令及退出码、测量结果或 `未验证`，并以该修复的文件集合为回滚单元。

本节完成条件是上述证据和状态全部写实；只有完整发布门禁及适用的浏览器/容器验收通过后，才能声称该版本可发布。

---

## 11. 2026-09-25 上传、索引与可读性优化

> 日期：2026-09-25
> 状态：**已实施；完整发布门禁已随 3.8.5 通过**（`scripts/release-gate.sh` exit 0：后端 628 passed、前端 201 tests、wheel/sdist verified、资源 32/32 一致）。GitHub Actions 侧因账户计费被拦截（见 §7），便携包与 GitHub Release 未产出。
> 基线提交：`main` @ `c48cca0`

上传分片默认 4 MiB，服务端持续记录已收字节，浏览器取消或传输失败时清理临时块；FASTA 索引后预备 BLAST 数据库，Bowtie 索引留给独立检查。设计页和 API 默认自动验证只请求 BLAST；正文与小字的字号及行高已提高。变更文件、定向测试、真实 BLAST 烟测、浏览器预览范围与尚未验证项目详见 [验证记录](docs/optimization/2026-09-25-upload-index-readability.md)。§10 的完整门禁已随 3.8.5 通过（exit 0）；端到端科学验证与 §7 的环境验收（Docker / 真实浏览器 / 并发压测 / 长驻进程）仍按开放项管理。


---

## 12. 2026-10-09 核心流程审计增量（独立分支，待验收）

- 基线：`main@4d18630826d5bbb459fb9fd1399e879276e2caeb`。
- 状态：**BLAST-only 预期目标坐标、Bowtie-only 权威引擎回退及本地目录扫描已提交修复；未完成运行时验证，未合并/发布。**
- 修复范围：`primer3/web/services/design_specificity_workflow.py`、`primer3/web/services/local_data_service.py`，配套坐标、特异性与 CI/发布回归；不修改任何科学阈值。
- 待验收：后端定向/全量 pytest、ruff、真实 BLAST 预期目标测试、仅 Bowtie 可用的 `not_screened` 证据链、大目录 RSS / P50 / P95。
- 后续专题：`PRIMER_FIRST_BASE_INDEX` 对候选基因组坐标的影响及 `screen_specificity` 字段行为的明确化；不得在未验证的情况下修改坐标或特异性判定语义。
- 详情：[2026-10-09 核心流程审计记录](docs/optimization/2026-10-09-core-flow-audit.md)。


## 13. 2026-10-09 前端证据一致性及多并发优化（独立 PR）

- 分支：`fix/core-specificity-integrity-20261009`，PR #1，**未合并/发布**。
- 已提交：BLAST 权威证据摘要（Bowtie 辅助 / 仅本地 / 未完成 / 失败 / 截断单独描述）；筛查排队时继续展示候选，但只显示未经验证的推荐状态；稳定错峰轮询与有界退避、batch Query AbortSignal、取消任务刷新队列，以及页面内设计请求同步防重入。
- 调度回归：16 个同时提交同 owner / 同去重键的任务，断言只有一条任务获准执行并占据队列槽位。
- 前端回归：独立摘要逻辑、展示投影、轮询以及实际结果面板 pending 状态。
- 本次 CI 记录见 GitHub Actions 最新 SHA；完整跨浏览器、100+ 用户并发及多实例部署**仍未验证**，不可把当前单进程回归当作集群扩容证据。
- 实施细节：[前端与并发证据记录](docs/optimization/2026-10-09-ui-concurrency-evidence.md)。


## 14. 2026-10-09 使用帮助重写与可用性收口（PR #14）

- 基线：`main@973858f9390a4e31778384da7bb1a9b60378eff3`；工作分支：`docs/interactive-user-guide-20261009`。
- 范围：`#/usage` 改为中英文四步上手、带真实路由的任务卡片、功能/故障关键词搜索、三层科研证据、0-based/1-based/BED 转换示例、可展开常见问题；侧边栏加入可发现的“使用帮助”入口。
- 准确性：经 `PrimerDesignPage`、`GenomeWorkspace`、`SpecificityPage`、`BatchPage`、`ResultsPanel`、`JobHistoryPage` 核对，纠正旧指南中“选择已索引参考即自动全基因组筛查”的错误描述；真实默认是 `screen_specificity=false`。BLAST 为全基因组特异性权威计算证据；Bowtie 和模板扫描仅辅助，未完成/截断不等于通过。
- 回归：新增 `UsagePage.test.jsx`，覆盖中文/英文、实际导航、Unicode 搜索、故障详情及无障碍扫描；首轮前端 CI 226 passed，后续以本 PR 最新 HEAD 的完整质量门禁为准。
- 构建资产：仓库内普通 PR 的静态资源在只读构建后由隔离 write-token job 自动同步；fork/Dependabot PR 不获得写权限；合并前要求源代码、资源和测试门禁一致。
- 详见 `docs/optimization/2026-10-09-usage-help-refresh.md`；不在本阶段新增算法功能或修改科学阈值。


## 15. v3.9.0 发行门禁（2026-10-09）

- 明确发布请求：原 main 版本 3.8.5，公开 Release 最新 3.8.3；本轮功能级改进归为 `3.9.0`，仅通过新 PR 更新各版本源与受审查的 `.github/release-intent.json`。
- 标签/构件：main 的 Portable workflow 在检查代码、前端资产、真实 Bowtie 基准、Docker 后才允许注释 tag；各平台原生包及校验和上传到 draft GitHub Release，全部成功才发布。
- 失败/回滚：若 PR/主线门禁、标签保护、平台构建或资产校验失败，保持原已发布最新版；绝不假称发行成功。发布结果以 Release API 资产清单和 draft 标志为准。
- 证据见 `docs/optimization/2026-10-09-release-v3.9.0.md`。

## 16. 2026-10-09 简约优先的功能路线图与 CI 证据增量

- 日期：2026-10-09；基线 `main@d68bf24558dc74781a713f87217354d68ef6c331`；状态：**方案与 PR 施工中，尚未实施新增科研功能**。
- 首要原则：**小而完整、少而正确**；不增加不必要框架、服务、数据库、页面、依赖和配置项。一个 Phase 一个受验收 PR，保持现有 FastAPI/React/Primer3/BLAST/Bowtie/JobExecutor 主体架构。
- 代码审查确认：`screen_specificity=false` 当前未在后端设计端点约束自动排队；前端错配初始 0、API 默认 2；旧测试固化了自动排队行为，另有真实 BLAST 方向/截断基准、单进程并发与文档漂移缺口。**这里只记录，不偷改科研算法**。
- 本 PR 仅增最小 API smoke / BLAST 与 Bowtie 消融测试、Docker 真正 SPA 首页探测及质量/Release 工作流接入，待最新 CI 通过后更新状态；消融 mock 不能代替真实引擎。
- 后续按 S0 契约修复 → S1 BLAST 科学真值 → S2 报告/引导 → S3 RT-qPCR → S4 VCF/标记 → S5 原有引物复核 → S6–S8 按需求扩展，**不得一次实现所有功能**。
- 执行详见 [精简设计](docs/roadmap/2026-10-09-platform-design.md)、[PLAN](docs/roadmap/2026-10-09-PLAN.md)、[审计/门禁](docs/optimization/2026-10-09-code-audit-ci-gates.md)、[Agent 系统提示词](docs/agents/primer-workbench-system-prompt.md)。
