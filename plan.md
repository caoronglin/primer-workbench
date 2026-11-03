# Primer3 Workbench 审计与修复计划（第二轮：安全 / 正确性 / 部署运行）

> 日期：2026-09-16（2026-10-18 当前状态复核）
> 状态：**第二轮 Batch A/B/C/D 已实施；Gene ID→最长 CDS、模板库收简、P4 独立页面、首次帮助和新图标已实施；上传哈希 IO 已优化；前端修复、真实浏览器验收、独立审计 4 项缺陷与索引构建有界读取已收口（§23）；第 2 轮性能优化（上传哈希/校验融合、未换行读取快路径、XLSX 导出）与 5 项审计缺陷已收口（§24）；第 3 轮性能优化（wrapped 索引块级计数、模板库列表签名缓存 + 分页/过滤 API）已收口（§25）；第 4 轮模板库服务端分页前端接入已收口（§26）；第 5 轮页请求 TTL 与真实数据验证已收口（§27）；第 6 轮分块上传单遍流式已收口（§28）；第 7 轮 gzip 中段损坏 500 修复与上传 IO 内核证据已收口（§29）；第 8 轮模板库冷启动首页懒加载已收口（§30）；第 9 轮 TTL 过期重建按元数据版本复用已收口（§31）；第 10 轮全量 eager 冷加载刷新开销优化已收口（§32）；第 11 轮质量加固（上传 fuzz/并发/响应隔离）与 10k 浏览器首屏验证已收口（§33）；第 12 轮 gzip 多 member/尾随数据测试与设计页 10k 实测已收口（§34）；第 13 轮基因组列表 summary 视图（模板选择器 5.5×）已收口（§35）；第 14 轮分块 finalize/内置资源安装删除互斥修复已收口（§36）；第 15 轮远程 JSON 压缩与 summary 选择器功能验证已收口（§37）；第 16 轮真实浏览器模板选择复核与移动端布局验证已收口（§38）；第 17 轮 10k 行库真实浏览器交互延迟代理测量已收口（§39）；第 18 轮注释/FAI 写入删除互斥修复已收口（§40）；第 19 轮引物设计跳过重复默认约束校验已收口（§41）；第 20 轮批量设计跳过重复默认约束校验已收口（§42）；第 21 轮 protein 注释 kind/属性标签补齐与跨设备原子替换测试已收口（§43）；第 22 轮前端大文件分片上传有界并发（G4）已收口（§44）；第 23 轮 B73 注释上下文浏览器验证与 protein 轨道色调已收口（§45）；第 24 轮 FASTA 索引校验缓存（真实烟草 3.9 s → 0.3 ms）已收口（§46）；第 25 轮索引校验缓存加固（并发首读/新建索引/LRU）已收口（§47）；第 26 轮索引缓存 TTL 可配置已收口（§48）；第 27 轮索引缓存 TTL/内存真实验证与归因更正已收口（§49）；第 28 轮特征分区缓存预算可配置并提高默认值已收口（§50）；第 29 轮 B73 注释特性浏览器验证与 repeat 缓存调优已收口（§51）；第 30 轮特征分区字节偏移窗口索引已收口（§52）；第 31 轮窗口索引浏览器复测与边界测试已收口（§53）；第 32 轮真实数据页面 CWV 与 INP 尝试已记录（§54）；第 33 轮旧注释存储类型目录惰性重建已收口（§55）；第 34 轮类型目录构建失败负缓存已收口（§56）；第 35 轮整轨道类型目录复用部分边车已收口（§57）；第 36 轮分区流式读取替代单体 JSON 已收口（§58）；第 37 轮 gene CDS 提取合并扫描（三次→两次）已收口（§59）；第 38 轮 gene CDS 提取单次扫描已收口（§60）；第 39 轮 gene CDS 列式存储已收口（§61）；第 40 轮 gene CDS HTTP/任务流水线 E2E 验证已记录（§62）；第 41 轮 gene CDS 独立 HTTP/SSE/并发验证已记录（§63）；第 42 轮任务队列饱和（429）与 SSE 断线重连验证已记录（§64）；第 43 轮窗口索引随机对拍审计与边界测试已记录（§65）；第 44 轮队列满 429 增加 Retry-After 已收口（§66）；第 45 轮前端 ApiError 暴露 Retry-After 已收口（§67）；第 46 轮窗口索引全染色体对拍审计已记录（§68）；第 47 轮真实浏览器注释类型筛选验证已收口（§69）；第 48 轮浏览器双跑复现/证据合并/runbook 已记录（§70）；第 49 轮 gene CDS 内存预算/模拟 RTT/远程 gzip/10k 列表/密集注释已记录（§71）；第 50 轮密集注释/键盘/多轮 trusted INP 代理/repeat 轨道已记录（§72）；**第 51–53 轮与最新稳定依赖迁移（§75）已收口，升级后全量门禁与浏览器关键流程通过**；按用户决定 Docker/跨平台项关闭；发布/视觉/长期项仍开放**。远端 API 已核实 PR #1/#14/#17 合并、v3.9.0 正式发布（Linux/macOS/Windows 包及 SHA256，共 6 个资产）。旧 §7 的发布与浏览器结论属历史快照，当前状态以 §22–§75 及最新验证记录为准；不得将历史测试数字当作当前工作树门禁。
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
    tmpfs: ["/tmp:size=1g,mode=1777"]   # 显式上界，避免无界 tmpfs 吃掉半个宿主内存
    security_opt: ["no-new-privileges:true"]
    cap_drop: ["ALL"]
    pids_limit: 512
    stop_grace_period: 30s          # 让 lifespan 把排队任务标为 interrupted
    deploy:
      resources:
        limits: {cpus: "4", memory: 8g}
    environment:
      - PRIMER_MAX_UPLOAD_SIZE=8589934592   # 8 GiB;与 nginx client_max_body_size 一致
      - PRIMER_MAX_WORKERS=4               # ≈ CPU 核数
      - PRIMER_JOB_IO_WORKERS=2
      - PRIMER_JOB_EXTERNAL_WORKERS=1      # Bowtie/BLAST 内存大户
      - PRIMER_BOWTIE_BUILD_THREADS=2      # 建索引吃内存，别默认 4
      - TMPDIR=/data/primer-data/tmp       # multipart 暂存走数据卷磁盘，不占 /tmp 内存
```

上传上限必须在应用 / Compose / 反向代理三层对齐，否则表现为「进度到 100% 却报 413」或「反代先拒」。
2026-09-27 起三者已统一为 **8 GiB**（`PRIMER_MAX_UPLOAD_SIZE=8589934592`；Compose 同步；下面 nginx 示例同步）——改这个值时请三处一起改。

### 4.3 反向代理（nginx）要点

```nginx
location / {
  proxy_pass http://127.0.0.1:8000;
  client_max_body_size 8g;                      # ≥ PRIMER_MAX_UPLOAD_SIZE（当前 8 GiB）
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
pnpm install --frozen-lockfile
pnpm run lint
pnpm run test:run --pool=threads --maxWorkers=1
pnpm run build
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


## 17. 2026-10-09 可自定义主题色（独立 PR，待验收）

- 保持简约：复用已有 ThemeProvider 与 CSS tokens，顶部栏只加一个调色盘弹层；无新依赖、无后端、无数据库。
- 功能：6 个预设、自定义 HEX/原生颜色选择器、默认恢复、本地持久化；明暗模式自动调整对比度，不改科学状态色。
- 验收：独立颜色计算测试、可访问性、主题切换/重载、前端 lint/Vitest/build、真实 Docker、CI 综合门禁；文档 [调色盘方案](docs/optimization/2026-10-09-color-palette.md)。


## 18. 2026-10-15—16 在途收尾与 Gene ID 提取 CDS

- 当前授权：推进全部可执行的收尾工作，并新增 Gene ID 提取 CDS。用户确认默认仅选最长拼接 CDS，等长按 Transcript ID 稳定排序；可指定转录本。
- 实施：复用当前 FASTA 与 GFF3/GTF；异步可取消任务、三遍流式扫描、正负链拼接、显式坐标转换、完整保留 CDS 与 phase、FASTA 复制/下载。无注释/无 CDS/坐标非法/歧义不返回伪造序列。
- 当前在途 A/B/C 与 gzip 测试一并验收，保留继承修改。旧方案所谓「仅 8 个修改文件」已经过期；SMB 的脚本模式差异与内容改动分开记录。
- 已核实：PR #1（涵盖 §12/13）和 #14（§14）于 10 月 9 日合并；调色盘 #17 同日合并。v3.9.0 于 2026-10-09T11:32:29Z 发布。上述 §12/13/17 的「未合并」不再有效，发布仍不代表当前未提交工作树通过门禁。
- 浏览器验收：375/768、真实 200% 缩放和键盘遍历已有 10 月 10 日记录；不能继续笼统写成全部未做。BED 坐标语义也已有直接回归。
- GitHub 最新三次 Quality baseline（2026-10-14）均 failure，最近一次 38510598854 的所有 job steps 为空；只确认未进入测试，不凭空认定代码错误或计费原因。
- 已实施用户确认的模板库与 CDS 收简：常用操作保留，转录本/片段/资源与索引/本地目录/预制资源按需展开。新增两个小组件收拢工作区代码，历史三份计划归档并保留原路径入口。
- CDS 真 HTTP/浏览器最长、指定转录本、复制下载与错误清旧结果已验；后端 1588 passed / 8 skipped、前端 583 passed，lint/ruff/build/预算/资源对账和 wheel/sdist 均通过。允许 Origin 的真实跨源浏览器 CORS/SSE、低容量饱和 429/413、同名删除确认与 repeat/TE HTTP 闭区间已验，原始日志见下方验证文件。
- P4 的历史阻塞归因已纠正：正确四元组可让真实引擎约束窗口；生产服务接入、消融和界面仍未完成。Python 3.15.0rc2 的依赖 dry-run 可解析 39 包，但原生扩展与全量兼容未验，native lazy 未实施。
- 开放：上传/解压 IO 大文件对照、k-mer 召回验证、默认容量大文件压力、慢消费者、长期清理、Docker 与跨平台完整产物验收。湿实验为外部工作；B2/hg38 已决定不做，继续关闭。
- 方案：[收尾与 CDS 设计](docs/optimization/2026-10-15-closeout-and-gene-cds-design.md)。执行证据：[验证记录](docs/optimization/2026-10-16-closeout-and-gene-cds-verification.md)。


## 19. 2026-10-16 品牌、帮助与 P4 接续

详见[实施验证记录](docs/optimization/2026-10-16-brand-help-p4-verification.md)和[已确认设计](docs/optimization/2026-10-16-brand-help-p4-design.md)。此节取代 §18 对 P4、上传第一阶段和 Python 3.15 的旧快照。

- 已实施：P4 四值位置约束、独立导航页面（批量设计下方）、异步任务与取消检查、越界/序列回读不一致时失败；原有科学默认与 BLAST 权威不变。
- 已实施：幼苗/DNA 图标替换网页与桌面图标；坐标说明改首次浮层，关闭后本机记住，问号重看；关键风险和错误保留常驻。新 P4 使用单设计相同双栏宽度。
- 已实施：上传合并拼接与哈希，未变 payload 复用摘要；普通/gzip/BGZF 5 次对照及一致性通过。更大文件/解压 IO 后续优化仍开放。
- 本阶段当时门禁（后端最新见 §20）：后端 1602 passed / 8 skipped；前端 82 文件、589 passed；lint/ruff/build 与资源核对见验证记录。
- 运行验收新增：真实 HTTP 三种 P4 操作及资源；真实 HTTP 合成慢消费者 10,000 次更新，队列峰值 32、断开退订为 0；加速周期清理移除过期目录、保留近期上传。多日运行仍开放。
- Python 3.15：**按用户 2026-10-16 最新指示挂起迁移**，继续使用 3.14，不再作为当前收尾前置条件。此前正式版在隔离目录编译成功，两个原生扩展编译与小范围设计/Tm/explicit lazy 探针通过；标准库构建缺项且 pandas 钉版依赖安装失败，未升级默认解释器，完整兼容和生产 lazy 接入开放。
- k-mer：新增可复现 B1 输入测量脚本，22 对 / 44 条引物，BLAST 左/右 hit 合计 18/22，无截断。尚无含 indel 的过滤召回证明，生产过滤不启用。
- 开放：当前浏览器工具无可用会话，明暗/窄屏真实 UI 验收待补；Docker、Windows/macOS 完整运行、默认容量大文件压力与多日清理观察仍开放。此工作树未发布，不代表远端 v3.9.0 已包含这些修改。


## 20. 2026-10-16 接续：挂起 3.15，完成其它可执行项

用户明确允许先不迁移 Python 3.15；保留已有隔离探针与失败证据，本阶段不再重试安装依赖或修改解释器默认。

本阶段执行：复现并修复旧酶切的多条目模板跳读与保存模板大小边界；检查长行 FASTA 的真实读取内存上界；补真实 HTTP、大文件 IO 和现有界面验收。沿用已确认的图标/帮助/P4 设计，不改变科学判据，也不启用未经召回验证的 k-mer 排除规则。

已完成：酶切多条目跳读及保存模板上限修复，长行 FASTA 实际读取有界；后端 1612 passed / 8 skipped，另补真实 BLAST 14 passed（含此前跳过的 4 项）。500 MiB 实际 HTTP 上传、索引和随机读取通过；5 次长行读取对照将 500 MiB 峰值 RSS 从约 1.58 GiB 降至约 121 MiB。wheel/sdist 结构、43 文件对账和 wheel 本地启动通过。前端未改源码，保留前轮 589 passed，41 个静态文件本轮重新对账一致。浏览器、Docker、全平台、多日和默认容量验收仍开放。验证记录：[接续收尾](docs/optimization/2026-10-16-followup-closeout-verification.md)。


## 21. 2026-10-16 区间读取与上传幂等性优化

已修复 `read_sequence` 两条路径整行读取小区间的问题；统一为 64 KiB 有界读取并只保留结果区间。定向 100 passed / 3 skipped、生产 API 首中尾一致、500 MiB 五次对照完成。全量发现并稳定复现上传清理与重复完成请求竞态，已修复为先复用当前所有者活动任务；上传/调度回归 33 passed；最终后端全量 **1622 passed / 4 skipped**，Ruff、API、最终 wheel/sdist 对账和 wheel 启动通过。[验证记录](docs/optimization/2026-10-16-region-read-optimization.md)。Python 3.15 仍挂起。


## 22. 2026-10-17 恢复 Python 3.15 迁移

用户已授权升级依赖，撤销此前挂起安排。已升级 pandas 3.0.6 / NumPy 2.5.4 / Pydantic 2.14.1 / PyInstaller 6.22.3。正式 3.15.0、重新编译原生扩展与完整依赖已通过验证；3.14/3.15 均 1622 passed / 4 skipped。3 组固定输入设计结果一致，3.15 wheel/sdist、PyInstaller Linux 冻结程序的设计/Excel/最长 CDS 真实 HTTP 验证通过。新增独立 3.15 CI（未推送/远端未验）；保留 3.14 发布目标与原环境，跨平台/容器切换仍开放。[迁移记录](docs/optimization/2026-10-17-python315-dependency-migration.md)。


## 23. 2026-10-17—18 前端修复、真实浏览器验收与审计缺陷收口

用户当日指令「优化好前端」后，本轮优先完成前端并收口已复现的后端缺陷；工作树仍未提交、未推送、未发布。

- **前端**：修掉浏览器验收发现的两处真实缺陷（展开侧栏页脚缺 `V`；编辑序列后文件名徽标过期），以及任务状态轮询失败导致异步页面永久禁用/旧取消失败错误残留、环状删除区间未按模板长度约束两项问题。Node 24.12.0 与 Node 26.10.0（`NODE_OPTIONS=--no-experimental-webstorage`）均 **82 files / 599 tests** 通过；lint/build/资源对账/预算（+9,673 B / 上限 15,360 B）通过。修复后 D1/D2/F4 已在真实浏览器复核；F3 的持久 404 仅 jsdom 覆盖。
- **真实浏览器验收（修复前基线）**：真实 Chromium 对构建产物完成 5 组清单（外壳、首次坐标帮助、P4 环状扩增端到端、暗色/375×812、i18n/图标/控制台）全部 PASS，另发现上述 2 个缺陷。证据：`docs/optimization/evidence/2026-10-17-browser/`、`2026-10-17-frontend-fixes/`。
- **独立审计后端缺陷**：4 项已复现并修复——Gene ID CDS 多 Parent 嵌合拼接、环状 `end > L` 被取模折叠、保留骨架 40–59 bp 默认产物区间倒置、模板元数据缺 `seqids` 时静默读第一条。定向 **97 passed**；全量 **1657 passed / 1 skipped / 34 deselected, exit 0**（320.03 s），Ruff/版本同步/资源对账 exit 0。证据：`docs/optimization/evidence/2026-10-18-audit-fixes/`。
- **FASTA 索引构建**：无界 `readline()` 改为 1 MiB 分块状态机；旧新实现差分 1,066 次比较 0 差异；128 MiB 单行峰值 RSS 增量 257 MiB → 2 MiB，换行 32 MiB 文件无性能回退；未换行 BGZF 记录可索引。证据：`docs/optimization/evidence/2026-10-17-index/`。
- **环境说明**：宿主沙箱多次出现 `spawn bwrap EAGAIN`/线程耗尽，曾使一次全量出现 4 项环境性失败，降载后同一命令全绿；Node 26 的 vitest/jsdom 冲突已在开发文档给出可选 workaround。Docker/跨平台/湿实验/真实 AT/多日运行等仍开放。
- 完整验证记录：[前端与缺陷收口](docs/optimization/2026-10-18-frontend-and-defect-closeout-verification.md)。


## 24. 2026-10-18 第 2 轮：性能优化主线与审计缺陷收口

用户当日指示：**Docker/容器与跨平台环境项不做**；subagent 使用 mm 提供商模型；本轮以性能优化为主线。工作树仍未提交、未推送、未发布。

- **性能优化（均已量化）**：① 上传扩展载荷哈希融合（整读 2.000→1.000 遍）；② 上传格式校验融合进解压（整读 1.000→0.000 遍，P50 944.9→911.6 ms / P95 1412.5→1059.5 ms，n=40 配对）；③ 未换行大染色体随机读取快路径（256 MiB 单行 19 bp：P50 25.3 ms→51 µs、P95 45.7 ms→61.5 µs）；④ XLSX 导出样式复用 + 单次行遍历（1,000 对 P50 2,549.9→978.3 ms，2.6×，单元格逐值一致）。证据：`docs/optimization/evidence/2026-10-18-upload-io/`、`2026-10-18-upload-validate-fusion/`、`2026-10-18-read-fastpath/`、`2026-10-18-xlsx-export-perf/`。
- **性能画像**：上传/索引/区间读取/库列表/注释/设计/导出 7 组实测已入库（`2026-10-18-perf-profile/`）。下一轮优先级：基因组库列表 10,000 行服务端分页（HTTP P50 2.0 s）、wrapped FASTA 索引块级扫描（128 MiB 1.35 s，目标 ≥3×）、上传分块拼接/压缩暂存再省一次压缩字节写+读。测量 subagent 在写报告前失败，报告由 Lead 按原始 JSON 汇总。
- **独立审计缺陷（5 项 + 1 项文档）**：注释上传到不存在 genome 返回 200 并制造假 genome；`fasta_index.json` 非原子发布；CSV/TSV/XLSX 链列被错误加 `'`；索引任务 `file_hash` 不在删除排除注册表；同内容重复发布先 unlink 再 move；SSE 终帧文档与实现不一致（修文档）。详见 `docs/optimization/evidence/2026-10-18-audit-fixes-round2/`。
- **浏览器复核**：F3 任务轮询失败恢复在真实 Chromium 中验证（fetch 拦截制造 404 → 显示重试、不锁表单、不伪造终态；恢复后重试拿到真实结果）。证据：`docs/optimization/evidence/2026-10-18-f3-poll-recovery/`。
- **门禁**：后端全量 **1776 passed / 1 skipped / 34 deselected, exit 0**（585.91 s）；Ruff/版本同步/资源对账 exit 0；前端沿用同日第 1 轮源码（本轮未改前端）82 files / 599 tests、lint/build 通过。新增性能/审计回归见各证据目录。
- **按用户决定关闭**：Docker/容器、Windows/macOS 完整便携包、跨平台运行不再作为待办推进，也不得写成已验证。
- 完整验证记录：[第 2 轮性能与审计收口](docs/optimization/2026-10-18-round2-performance-and-audit-verification.md)。

## 25. 2026-10-18 第 3 轮：wrapped 索引构建与模板库列表性能

延续用户性能优化指示；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **wrapped FASTA 索引构建**：逐行 Python 状态机前增加块级计数快路径（带区间 `bytes.count` 精确扣除换行/空格/tab/CR；头部、混合终止符、行内 CR、几何未知均回退逐行；chunk 内失败不重试以免二次复杂度）。128 MiB/60 列：**1,370 → 397 ms（3.45×）**；20 条 3.39×；32 MiB 末行短 3.32×；单行大染色体无回退。与变更前实现差分 **288 次比较 0 差异**。证据：`docs/optimization/evidence/2026-10-18-wrapped-index-fast/`。
- **模板库列表**：以 `(genome_meta (mtime,size), 基因组目录 mtime)` 为刷新签名，未变时直接返回已刷新快照；列表用字符串路径 `os.stat` 快路径并只复制顶层 dict，`_list_cache` 只存 id。10,000 行服务层热 **1,205–1,315 → 155–168 ms（7.8×）**；`GET /api/v1/genomes` 新增可选 `limit/offset/q` 与 `total/limit/offset` 响应字段（无参数保持兼容），HTTP 全量 **2,002 → 546 ms（3.7×）**，`?limit=50` **211 ms / 27,952 B**。证据：`docs/optimization/evidence/2026-10-18-genome-list-fast/`。
- **正确性回归**：索引几何差分 + 提交回归（宽度/换行/chunk/空格/不规则行/块路径确实生效）；列表新增 10 项测试（缓存刷新、目录 mtime 变化、rename 失效、分页/过滤/422、跨页同名冲突）；定向批次 **47 passed**（含 10,000 行基准）。
- **门禁**：后端全量见 §25 验证记录（1836 passed / 1 skipped / 34 deselected, exit 0（273.68 s））；Ruff/版本同步/资源对账 exit 0；本轮未改前端，沿用 82 files / 599 tests。
- **仍开放**：前端消费分页参数（当前仍全量列表）；服务层按页构建（可再降至 <100 ms）；列表冷首调 ~2.0 s；真实 B73/烟草库计时；wrapped 索引剩余 ~400 ms 的进一步优化。mm 提供商 subagent 本轮实现任务再次中途失败且未留改动，两项优化由 Lead 完成。
- 完整验证记录：[第 3 轮性能优化](docs/optimization/2026-10-18-round3-performance-optimization.md)。

## 26. 2026-10-18 第 4 轮：模板库服务端分页前端接入

延续性能优化指示；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **服务层按页构建**：`GenomeService.list_genomes_page(limit, offset, query, source)` 在排序后的轻量记录索引上过滤/分页，只复制请求页；同名冲突仍按全库计算；新增 `source=all/upload/reference`。10,000 行服务层页请求 **138 ms P50 / 144 ms P95**（全量列表 155–168 ms）。
- **API**：`GET /api/v1/genomes` 支持 `limit/offset/q/source` 与响应 `total/limit/offset`（无参数保持兼容；非法值 422）；HTTP 50 行页 **178 ms / 27,952 B**（全量 5.48 MB / 546–595 ms）。
- **前端**：`useGenomes({limit,offset,q,source})` 分页模式（默认仍返回数组）；`GenomeLibraryPanel` 受控 `serverPaged` 模式；`GenomeWorkspace` 持有搜索/来源/页码状态、250 ms 搜索防抖、搜索/来源变更回第 1 页、总数缩小时夹紧页码；后向失效沿用 `["genomes"]` 前缀。真实浏览器 120 行合成库：首屏 50 行/页码 1/3、下一页 2/3、搜索匹配 59、来源「参考」匹配 3；证据：`docs/optimization/evidence/2026-10-18-library-pagination-browser/`。
- **测试**：前端 **84 files / 609 tests**（新增 10 项），lint/build/资源同步/预算（+10,330 B / 上限 15,360 B）通过；后端新增分页/source/服务层页测试，全量 **1838 passed / 1 skipped / 34 deselected, exit 0（273.01 s）**。
- **仍开放**：服务层页请求 ~138 ms 主要来自每请求 2×N 次 `os.stat` 签名校验（降到 <100 ms 需 TTL/变更代际，属产品取舍）；列表冷首调 ~2.0 s；真实浏览器未在 10,000 行库计时；删除整页后的页码夹紧未在浏览器实测；真实数据索引测量（mm subagent 再次失败，未留报告）。
- 完整验证记录：[第 4 轮分页前端接入](docs/optimization/2026-10-18-round4-library-pagination-frontend.md)。

## 27. 2026-10-18 第 5 轮：模板库页请求短 TTL 与真实数据验证

延续性能优化指示；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **页请求 TTL 快照**：`GenomeService` 增加 2 s 的已排序记录快照，`list_genomes_page` 复用；任何服务层变更（上传/索引/改名/删除/注释/FAI）使快照立即失效；`list_genomes()` 全量路径保持逐请求即时刷新。10,000 行合成库：服务层 page(50) **138 → 0.47 ms**、page+q **8.6 ms**；HTTP `?limit=50` **178 → 6.0 ms / 27,952 B**；全量兼容路径 356 ms / 5.48 MB。直接改磁盘的编辑最多滞后 2 s（显式取舍，测试钉住）。证据：`docs/optimization/evidence/2026-10-18-genome-list-fast/README.md`。
- **真实数据验证（只读）**：B73 2.1 GiB/685 条 → 6,437 ms（3,128 ms/GiB，RSS 108.6 MiB）；烟草 4.19 GiB/4,748 条 → 12,687 ms（3,100 ms/GiB）；大豆 976 MiB/20 条 → 2,984 ms（3,129 ms/GiB）；B73 旧/新单次配对 **17,959 → 7,135 ms（2.52×）**；首条记录 19 bp 与原始文件字节独立一致；真实库列表冷 2,855 ms / 热 0.05 ms / page 0.06 ms。证据：`docs/optimization/evidence/2026-10-18-real-data-index-verify/`。
- **测试**：列表分页/缓存测试共 14 passed（新增 TTL 前后、服务变更立即失效、全量仍即时 2 项）；后端全量 **1840 passed / 1 skipped / 34 deselected, exit 0（271.29 s）**；前端本轮未改源码，沿用 84 files / 609 tests。
- **仍开放**：TTL 的 2 s 磁盘直接编辑滞后是否可接受（产品取舍）；真实数据单次/半 warm、未做烟草/大豆旧实现 A/B；上传管线单遍流式（省一次压缩暂存写+读，需保持 hash 校验优先级）未做；列表冷首调 2–2.9 s；真实浏览器未在 10,000 行真实库计时。
- 完整验证记录：[第 5 轮页缓存与真实数据](docs/optimization/2026-10-18-round5-page-cache-and-real-data.md)。

## 28. 2026-10-18 第 6 轮：分块上传完成阶段单遍流式

延续性能优化指示；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **单遍流式**：非 BGZF gzip 的分块上传完成不再写/读 `final` 压缩暂存副本，chunk 文件经 1 MiB 缓冲流直接喂给 `gzip.GzipFile`；共用 `_expand_gzip_stream` 保证哈希/校验/预算/清理一致；先按 chunk `stat` 校验大小、有 expected hash 时先校验压缩哈希（保持既有错误优先级）；普通文件/真 BGZF 仍原地暂存。131.1 MiB FASTA / 46.0 MiB gzip：**省 48,245,607 B 写 + 48,245,637 B 读**，CPU P50 **952.2 → 901.3 ms（−5.6%）**，warm cache 墙钟在噪声内（不主张墙钟加速），RSS 不变。
- **测试**：上传 IO 新增 7 用例（无 `final` 创建/读取、plain/BGZF 仍暂存、哈希不匹配先于解压错误、大写哈希接受）；定向上传回归 **161 passed**；后端全量 **1845 passed / 1 skipped / 34 deselected, exit 0（278.38 s）**；前端未改，沿用 84 files / 609 tests。
- **仍开放**：冷盘/慢盘/网络盘与 fsync 对照、多 gzip member/尾随字节/BGZF 超大文件、并发上传竞争压测、上传 UI 大文件浏览器回归；列表冷首调 2–2.9 s、TTL 2 s 磁盘编辑滞后取舍、真实浏览器 10,000 行库计时仍开放。
- 完整验证记录：[第 6 轮分块上传单遍流式](docs/optimization/2026-10-18-round6-upload-single-pass.md)。

## 29. 2026-10-18 第 7 轮：gzip 中段损坏 500 缺陷修复 + 上传 IO 内核证据

延续 BUG 处理与性能主线；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **缺陷修复**：gzip 头部合法、deflate 体中段损坏时 `zlib.error` 从未被捕获的 `except` 逃逸，直传 `/api/v1/uploads` 返回 500。修复：`uploads.py` 的 `_expand_gzip_stream`（save_stream/分块完成）与 `_validate_claimed_stream`（直传校验）加入 `zlib.error`，统一映射既有 422 `validation_error`（"Invalid gzip biological upload: the compressed stream is unreadable."）并保持清理/哈希优先级。新增 4 项回归（两完成路径、validate_stream、API 级 422）。
- **第 6 轮 IO 证据补强**：`/proc/self/io` 仅统计完成阶段——写侧固定少写 **48,245,606 B**（等于删除的 `final` 暂存大小）；读侧不带压缩哈希时少读 **48,507,751 B**。不依赖页缓存时序。
- **测试**：`test_upload_io_passes.py` **58 passed**、`test_upload_chunk_api.py` **5 passed**；后端全量 **1849 passed / 1 skipped / 34 deselected, exit 0（461.63 s）**；前端未改，沿用 84 files / 609 tests。
- **仍开放**：zlib 其他损坏形态 fuzz、BGZF 同类 fuzz、真实浏览器损坏上传；第 6 轮冷盘/慢盘/fsync 对照、并发上传压测；列表冷首调 2–2.9 s、TTL 2 s 取舍。
- 完整验证记录：[第 7 轮 zlib 修复与上传 IO 证据](docs/optimization/2026-10-18-round7-zlib-bug-and-upload-io.md)。

## 30. 2026-10-18 第 8 轮：模板库冷启动首页懒加载

延续性能优化指示；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **懒加载索引**：冷进程首次首页不再为全部 10,000 行做 manifest 刷新；只读每行 `genome_meta.json` 轻量字段用于排序/过滤/冲突计数，仅对返回页行调用 `get_genome_info` 完整刷新并替换缓存记录；`_PENDING_SNAPSHOT` 标记不进响应；全量 `list_genomes()` 仍 eager，TTL 与服务层变更立即失效语义不变。10,000 行合成库 fresh-process HTTP 首页 **2,175.7/2,230.9 → 600.8/681.2 ms（约 3.2–3.6×）**；第二页（TTL 内）15.8 ms；TTL 过期后 461.9 ms。
- **测试**：`test_genome_list_pagination.py` 新增 4 项（共 18 passed）覆盖「只刷新返回行、与全量逐字段一致、source 过滤、冲突计数」；列表/删除/冲突/feature store 定向 60 passed；后端全量 **1853 passed / 1 skipped / 34 deselected, exit 0（275.74 s）**；前端未改，沿用 84 files / 609 tests。
- **代价/仍开放**：冷首页不再顺带预热全量列表（全量 GET 需自己的冷加载，与从未打开库页一致；全量路径未变，本轮独立测得 4.4 s 但宿主负载显著更高，不可与第 3 轮直接比较）；TTL 过期重建可再优化到百毫秒级；真实浏览器 LCP、慢盘/并发未测。
- 完整验证记录：[第 8 轮冷启动首页懒加载](docs/optimization/2026-10-18-round8-cold-page-lazy-index.md)。

## 31. 2026-10-18 第 9 轮：TTL 过期重建按元数据版本复用

延续性能优化指示；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **版本校验复用**：`_refresh_page_records` 在 TTL 过期时按每行元数据文件 `(mtime,size)` 复用上一份索引（一次 stat/行），只重读新/变更行；`os.scandir` 目录扫描使外部增删在 TTL 后可见；服务层变更仍立即失效，名称变更在选中行完整刷新。10,000 行合成库 TTL 过期后首页 **461.9 → 209.4 ms（2.2×）**；TTL 内第二页 16.4 ms；冷首页 602–941 ms（宿主负载较高，不可与第 8 轮直接比较）；全量 eager 路径未变（4.3 s，本机负载下）。
- **测试**：新增 2 项（TTL 后未变行不重读元数据、外部增删可见），`test_genome_list_pagination.py` 共 **20 passed**；列表定向 64 passed；后端全量 **1855 passed / 1 skipped / 34 deselected, exit 0（485.05 s）**；前端未改，沿用 84 files / 609 tests。
- **仍开放**：慢盘/冷盘、真实浏览器 LCP、并发库页；外部增删仍在 TTL 粒度（≤2 s）内可见；全量 eager 冷加载 2–4 s；上传 fuzz/并发压测；冷盘/fsync 对照。
- 完整验证记录：[第 9 轮 TTL 版本复用](docs/optimization/2026-10-18-round9-ttl-revalidation.md)。

## 32. 2026-10-18 第 10 轮：全量 eager 冷加载刷新开销优化

延续性能优化指示；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **注释分区检查合并**：`_refresh_annotation_feature_count` 由 3 次 `manifest.json` 存在性检查改为每 genome 目录 1 次 `os.listdir`（10,000 行少约 30,000 → 10,000 次调用）；**减少嵌套 deepcopy**：刷新 helper 增加内部 `detach` 参数，冷行以浅顶层副本调用，仅返回时深拷贝一次。10,000 行合成库单次冷 `list_genomes` cProfile：服务层 **3.786 → 3.037 s（−20%）**，`posix.stat` 100,002 → 70,002，`deepcopy` 820k → 410k；fresh-process HTTP 全量 4,313 → 4,057 ms（−6%，宿主负载波动，不作干净墙钟结论）。冷首页 ~620 ms、TTL 重建 ~218 ms 不受影响；刷新语义不变（外部注释分区/特异性索引仍被发现）。
- **测试**：新增 2 项（每 genome 目录只 listdir 一次、持久化计数缺失时仍从 manifest 发现分区），`test_genome_list_pagination.py` 共 **22 passed**；列表定向 66 passed；后端全量 **1857 passed / 1 skipped / 34 deselected, exit 0（378.80 s）**；前端未改，沿用 84 files / 609 tests。
- **仍开放**：HTTP 墙钟多轮配对统计、慢盘/冷盘、真实 10k 库、浏览器 LCP；缓存直接持有刷新快照的嵌套共享契约；冷全量 2–4 s 进一步优化需批量/并行 IO 或改刷新语义；上传 fuzz/并发压测。
- 完整验证记录：[第 10 轮全量冷加载刷新优化](docs/optimization/2026-10-18-round10-cold-full-list-refresh.md)。

## 33. 2026-10-18 第 11 轮：上传损坏 fuzz、库页并发/响应隔离测试、10,000 行浏览器首屏

测试/验证轮，无产品代码变更；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **gzip 损坏 fuzz 22 例**：CRC/ISIZE 尾损坏、5 种截断长度、5 种子随机位翻转，各覆盖 save_stream 与分块完成；只允许既有 4xx 或成功，失败零残留，成功时存储字节与 `gzip.decompress` 一致。`test_upload_io_passes.py` **80 passed**。
- **并发与响应隔离**：120 行库 8 线程 48 次分页 + 8 次全量 eager 读一致；API 分页响应原地修改后再次 GET 不受影响（固化缓存-响应隔离契约）。`test_genome_list_pagination.py` **24 passed**。
- **真实浏览器 10,000 行库**：冷导航首屏 50 行可见 **403 ms**、FCP **156 ms**、`GET /genomes?limit=50` **222 ms / 28,252 B**、10,000 行/200 页；证据 `docs/optimization/evidence/2026-10-18-browser-10k-library/`。设计页全量列表加载因会话异常未取得数据，未验证。
- **门禁**：后端全量 **1881 passed / 1 skipped / 34 deselected, exit 0（420.91 s）**；前端未改，沿用 84 files / 609 tests；Ruff/版本同步/资源对账 exit 0。
- **仍开放**：设计页浏览器全量加载、INP/移动端/多标签；多 gzip member/尾随字节/BGZF 大文件/并发上传压测；慢盘/冷盘与真实 10k 库统计分布；引物设计包装侧。
- 完整验证记录：[第 11 轮质量加固与 10k 浏览器首屏](docs/optimization/2026-10-18-round11-quality-hardening-browser-10k.md)。

## 34. 2026-10-18 第 12 轮：gzip 多 member/尾随数据测试与设计页 10k 全量列表实测

测试/验证轮，无产品代码变更；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **gzip 形态一致性 7 例**：多 member（含客户端压缩哈希）、合法 member+非 gzip 垃圾（两路径 422 无残留）、member+NUL 填充（两路径接受且内容正确）。`test_upload_io_passes.py` **87 passed**。
- **设计页 10k 实测**（补第 11 轮未验证项）：真实 Chromium + 10,000 行合成库，`#/primer-design` 冷导航 FCP 196 ms，但模板选择器使用的全量 `GET /api/v1/genomes` **4,172 ms / 5,575,519 B**（库页分页路径仅 222 ms / 28,252 B）。设计页仍是最大剩余前端热点；优化需跨页面改造（轻量投影/按需详情），本轮仅测量、未实施。证据：`docs/optimization/evidence/2026-10-18-browser-10k-library/`。
- **门禁**：后端全量 **1888 passed / 1 skipped / 34 deselected, exit 0（483.58 s）**；前端未改，沿用 84 files / 609 tests；Ruff/版本同步/资源对账 exit 0。
- **仍开放**：设计页全量列表优化（轻量投影/按需详情，需决策与多页面回归）；INP/移动端/多标签；gzip 超多 member/大段填充/BGZF 大文件/并发上传；慢盘/冷盘与真实 10k 库统计分布；引物设计包装侧。
- 完整验证记录：[第 12 轮 gzip 形态与设计页实测](docs/optimization/2026-10-18-round12-gzip-forms-and-design-page.md)。

## 35. 2026-10-18 第 13 轮：基因组列表 summary 视图（模板选择器 5.5×）

延续性能优化指示；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **新增可选 `GET /api/v1/genomes?view=summary`**：复用 TTL/懒加载索引、不做逐行 manifest 刷新，只投影选择器字段（id/name/indexed/sequence_count/seqids/has_*/fai/resource/status + 冲突计数），支持同样的 limit/offset/q/source/total；全量/分页行为与字段不变。
- **前端**：`useGenomes()`（无参、6 个模板选择器）改请求 summary；分页模式仍取完整行；详情仍由 `useGenome(id)` 获取。
- **结果**（10,000 行合成库，fresh process）：summary 冷 **747.6 ms / 2,480,963 B（全量 3,884 ms / 5,575,219 B 的 5.2× 速度、−55.5% payload）**，热 146.2 ms；真实浏览器设计页列表请求 **4,172 → 764 ms、5.58 MB → 2.48 MB（约 5.5×）**，FCP 200 ms；真实库 summary `seqids` 长度 20/4,748/685 已 curl 验证。
- **测试**：后端新增 3 项（字段一致性/过滤/跳过 manifest 刷新，`test_genome_list_pagination.py` 共 27 passed）；前端 hook URL 更新，全量 84 files / 609 tests、lint/build/资源同步/预算（+10,342 B）通过；后端全量 **1891 passed / 1 skipped / 34 deselected, exit 0（420.87 s）**。
- **仍开放**：summary 派生字段不做 manifest 对账（选择器语义）；真实 10k 行库收益、慢盘/并发；真实浏览器「选模板→染色体下拉」功能复核因 CDP 超时未完成；INP/移动端/多标签；引物设计包装侧。
- 完整验证记录：[第 13 轮 summary 视图](docs/optimization/2026-10-18-round13-list-summary-view.md)。

## 36. 2026-10-18 第 14 轮：分块 finalize / 内置资源安装任务的删除互斥修复

延续 BUG 处理与稳定性加固；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **缺陷**：finalize 任务（提交时还不知道 content hash）与内置资源安装任务（metadata 只有 resource_id）没有 reader reference，并发 DELETE 不会被 409 拒绝，可能删掉正在写入的 genome。修复：拿到 `file_hash` 后用 `get_genome_reference_registry().reference(...)` 分别包住索引阶段与整个安装发布窗口；成功/失败路径自动释放。新增 2 项注册测试（索引/发布期间 readers 非空、begin_delete 被拒、结束后释放）。
- **并发上传压力测试**：8 个分块 gzip 上传并发完成，hash/存储互不串扰、暂存清零。定向上传/删除/异步完成回归 **70 passed**；后端全量 **1894 passed / 1 skipped / 34 deselected, exit 0（358.62 s）**；前端未改，沿用 84 files / 609 tests。
- **环境问题记录**：本轮复现宿主线程耗尽（Chrome pthread_create EAGAIN、TestClient can't start new thread），清理残留后台 job 后恢复；已在 `docs/operations/development.md` 增加排查小节。真实浏览器「选模板→染色体下拉」功能复核再次因会话变空白未完成（仍未验证）。
- **仍开放**：真实浏览器功能复核；summary 派生字段语义；热路径/真实 10k 库统计；INP/移动端；引物设计包装侧。
- 完整验证记录：[第 14 轮 finalize/install 删除互斥](docs/optimization/2026-10-18-round14-finalize-install-references.md)。

## 37. 2026-10-18 第 15 轮：大 JSON 响应远程压缩与 summary 选择器功能验证

延续性能优化指示；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **远程 gzip**：新增 `_RemoteOnlyGZipMiddleware`（继承 `GZipMiddleware`，minimum_size=1024），仅对**非 loopback** 客户端压缩大响应；本地 loopback 不压缩以免为零收益传输付 CPU；CORS 仍最外层、`Vary` 正确。10,000 行合成库线缆字节：全量 5,575,219 → **917,855 B（6.07×）**，summary 2,480,963 → **363,748 B（6.82×）**；loopback 墙钟压缩略慢（全量 0.63–0.76 vs 0.79–0.81 s），故限制远程；远程网络墙钟未在本机测量、不声称。
- **summary 选择器功能验证**：真实浏览器复核连续两轮因宿主线程耗尽/会话空白未完成；新增 jsdom 集成测试，用只含 summary 字段的 genome 行挂载真实 `PrimerDesignPage`，选择模板→坐标设计→断言染色体下拉包含 summary `seqids`（chr1/chr2），证明前端不依赖全量字段。真实浏览器复核仍未验证。
- **测试**：后端 gzip 测试 5 项；前端新增 1 项集成测试；后端全量 **1899 passed / 1 skipped / 34 deselected, exit 0（360.99 s）**；前端全量 **85 files / 610 tests**、lint 通过；资源对账无差异（前端产品源码未改）。
- **仍开放**：远程/反代/CDN 实际墙钟、静态资源再压缩成本、代理下 loopback 判定；真实浏览器复核；INP/移动端；慢盘/冷盘与真实 10k 库统计；引物设计包装侧。
- 完整验证记录：[第 15 轮远程压缩与 summary 验证](docs/optimization/2026-10-18-round15-remote-gzip-summary-shape.md)。

## 38. 2026-10-18 第 16 轮：真实浏览器模板选择复核与移动端布局验证

验证轮，无产品代码变更；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **真实浏览器复核成功**（清理残留后台 job 后）：「选中真实 B73 模板→染色体下拉」出现 **685 个**选项（chr1/chr2/chr3 起），与 B73 `seqids=685` 一致；summary 请求 12 ms / 78,729 B（loopback 不 gzip）、模板详情 14 ms / 8,698 B。第 14/15 轮连续失败的同一项至此关闭。
- **移动端**：375×812 库页 3 行、页码存在、无横向溢出。
- 与 jsdom `SummaryListShape.integration.test.jsx` 共同覆盖 summary 选择器链路；证据：`docs/optimization/evidence/2026-10-18-browser-10k-library/`（两张截图）。
- **门禁**：本轮无代码变更，产品树与第 15 轮全量门禁一致（1899 passed / 360.99 s；前端 85 files / 610 tests）；本轮复跑 Ruff/版本同步/资源对账/`git diff --check` 全部通过。
- **仍开放**：INP/交互延迟、移动端更多页面与统计；慢盘/冷盘、远程 gzip 墙钟、引物设计包装侧。
- 完整验证记录：[第 16 轮真实浏览器复核与移动端](docs/optimization/2026-10-18-round16-browser-functional-mobile.md)。

## 39. 2026-10-18 第 17 轮：10,000 行库真实浏览器交互延迟代理测量

验证轮，无产品代码变更；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **真实 Chromium + 10,000 行合成库**：FCP 196 ms；首屏 50 行可见 887 ms（其中冷进程首个 `GET /genomes?limit=50` 657 ms / 28,252 B）；点击「下一页」→ 第 2/200 页 **11 ms**（2 s TTL 快照内）；搜索输入→结果更新 **286 ms**（含 250 ms 防抖，服务端 14–20 ms）。证据：`docs/optimization/evidence/2026-10-18-browser-inp-10k/`。
- **判读**：翻页毫秒级验证懒加载+TTL 对真实浏览器交互有效；**非正式 INP**（无 PerformanceEventTiming/真实输入、单次、无分布）；TTL 过期翻页、移动端、CPU 节流、正式 INP 未验证。
- **门禁**：无代码变更，产品树与第 15 轮全量门禁一致（1899 passed / 360.99 s；前端 85 files / 610 tests）；本轮复跑 Ruff/版本同步/资源对账/`git diff --check` 全部通过。
- **仍开放**：正式 INP 与分布、TTL 过期翻页、移动端/低 CPU 节流；慢盘/冷盘、远程 gzip 墙钟、真实 10k 行库、引物设计包装侧。
- 完整验证记录：[第 17 轮浏览器交互延迟](docs/optimization/2026-10-18-round17-browser-interaction-latency.md)。

## 40. 2026-10-18 第 18 轮：注释/FAI 写入的删除互斥修复（审计残留项）

延续 BUG 处理；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **缺陷**：请求线程内的注释写入（supporting-files → `add_annotation_stream`）与 FAI 写入（`add_fai_stream`）没有 reader reference，并发 DELETE 可能删掉正在写入的 genome 目录/元数据。修复：分别用 `get_genome_reference_registry().reference(canonical_id, "annotation_write"/"fai_write")` 包住完整写入+发布窗口；成功/失败自动释放，与 job 执行器已有 reference 嵌套兼容。
- **测试**：新增 2 项（注释/FAI 写入期间 `begin_delete` 被拒、结束后释放、FAI records=1），引用注册文件共 4 项；定向回归 **102 passed**；后端全量 **1901 passed / 1 skipped / 34 deselected, exit 0（264.75 s）**；前端未改，沿用 85 files / 610 tests。
- **撤回的优化**：`clean_sequence` LRU 缓存尝试（设计结果逐键一致，但服务 P50 381.75→381.85 ms 无收益）已撤回并记录，避免无收益的全局缓存；证据 `docs/optimization/evidence/2026-10-18-design-clean-cache-attempt/`。正式 INP 尝试仍因浏览器 CLI 会话变空白未完成。
- **仍开放**：正式 INP/真实输入、浏览器会话稳定性；进程外删除不在互斥范围；慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计、design 包装层重复校验（约 2%）。
- 完整验证记录：[第 18 轮注释/FAI 删除互斥](docs/optimization/2026-10-18-round18-annotation-delete-mutex.md)。

## 41. 2026-10-18 第 19 轮：引物设计跳过重复默认约束校验

延续性能优化指示；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **重复校验消除**：诊断显示每设计 900 次 `_multi_factor_validation`（300 pair × 两次无约束 + 一次带约束），第一次结果被覆盖。新增 `_apply_pair_score(..., validate=False)` / `_primer_results_to_pairs(..., validate)`，设计管线以 `validate=False` 建池、随后 `_rank_pairs(constraints=global_args)` 做唯一一次约束感知校验；batch/methylation/promoter 保持 eager 不变。**设计结果逐键完全一致**（`d6fb2feeeede0395`）。2,000 bp 合成模板 n=25：服务层 P50 **381.75 → 370.76 ms（−2.9%）**、P95 397.82→386.03 ms、wrapper 占比 42.4→40.5%、每设计校验调用 900→300（−67%）。
- **测试**：design 相关 7 个文件 **112 passed**；后端全量 **1901 passed / 1 skipped / 34 deselected, exit 0（257.66 s）**；前端未改，沿用 85 files / 610 tests。
- **仍开放**：剩余 wrapper ~150 ms（thermo/评分主导，进一步需科学回归）；batch/methylation 仍 eager；正式 INP、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 19 轮 design 校验pass 优化](docs/optimization/2026-10-18-round19-design-validation-pass.md)。

## 42. 2026-10-18 第 20 轮：批量设计跳过重复默认约束校验

延续性能优化指示；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **批量优化**：`BatchService.process_batch` 每行对同一候选池做 3 次多因子校验（builder 默认、行内 `_apply_pair_score` 默认、`_rank_pairs` 真实约束），前两次被覆盖。改为 builder/apply 均 `validate=False`，仅 `_rank_pairs(constraints=row_global_args)` 做一次约束感知校验；methylation/promoter 保持 eager。**批量输出逐键完全一致**（`0ce4a73a9b9853a1`，字节数不变）。8 行×2,000 bp 合成模板 n=3：总耗时 P50 **2,173.2 → 2,024.9–2,050.3 ms（约 −6%）**。
- **测试**：批量+design 定向 **170 passed**；后端全量 **1901 passed / 1 skipped / 34 deselected, exit 0（477.06 s，含一次测试 stub 适配后复跑）**；前端未改，沿用 85 files / 610 tests。
- **仍开放**：真实批量表/更多行数/并发统计分布；methylation/promoter 仍 eager（可评估同款优化）；正式 INP、慢盘/冷盘、远程 gzip 墙钟、真实 10k 行库统计。
- 完整验证记录：[第 20 轮批量校验pass 优化](docs/optimization/2026-10-18-round20-batch-validation-pass.md)。

## 43. 2026-10-18 第 21 轮：protein 注释 kind/属性标签补齐 + 跨设备原子替换测试

功能补齐/残留测试轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **G5/G6**：`featureKind()` 新增 `protein` kind（polypeptide/protein/mature_peptide/signal_peptide）与 `design.contextProtein` 标签；`ANNOTATION_ATTRIBUTE_LABEL_KEYS` 补齐 `translation`/`phase` 中英文标签。新增 12 例 featureKind 测试；前端 **86 files / 622 tests**、lint/build/资源同步/预算（+10,445 B）通过。
- **跨设备原子替换测试**：`_replace_file_atomically` 的 EXDEV 分支（/dev/shm tmpfs ↔ /tmp）新增 2 项（正常替换、暂存失败清理），`test_upload_io_passes.py` **89 passed**；关闭审计残留「cross-device replace untested」。
- **文档真实性**：设计稿 `genome-upload-annotation-region-2026-09-29.md` 状态改为「部分实施（2026-10-18 复核）」，逐项标注 G1–G7（G4 前端分片串行仍开放、上传/注释浏览器交互仍开放）；`docs/README.md` 索引同步修正。
- **门禁**：前端全量/ lint/build/资源同步/预算、后端定向 89 passed、Ruff/版本同步/`git diff --check` 全部通过；后端全量沿用第 20 轮 **1901 passed / exit 0**（本轮产品后端未改）。
- **仍开放**：G4 前端分片串行、protein 专属配色、真实浏览器注释交互；正式 INP、慢盘/冷盘、远程 gzip 墙钟、真实 10k 行库统计。
- 完整验证记录：[第 21 轮 protein 注释与跨设备测试](docs/optimization/2026-10-18-round21-protein-features-crossdev.md)。

## 44. 2026-10-18 第 22 轮：前端大文件分片上传有界并发（G4）

延续性能优化指示；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **G4 修复**：`uploadGenomeInChunks` 原为严格串行（4 GiB/4 MiB = 1024 次往返，受 RTT 限制）。新增 `GENOME_UPLOAD_CONCURRENCY=4` / `GENOME_UPLOAD_CONCURRENCY_MIN_CHUNKS=9`：超过 8 块时 4 个 worker 并行领取上传，≤8 块保持串行；失败停止领取新块并抛首个错误，abort 仍 DELETE 清理，瞬时失败仍保留暂存分片，进度按完成字节单调累计。
- **测试**：新增 2 项（15 块最大在飞 >1 且 ≤4、所有 chunk 恰好一次、complete 一次、最终 100%；2 块仍串行）；既有上传 38 passed；前端全量 **87 files / 624 tests**；lint/build/资源同步/预算通过。
- **门禁**：后端产品未改，沿用第 20 轮 **1901 passed / exit 0**；Ruff/版本同步通过。
- **仍开放**：真实远程 RTT 端到端吞吐未测（loopback 收益不显著）；abort 多请求同时失败仍按首错处理；正式 INP、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计；设计稿上传/注释浏览器交互。
- 完整验证记录：[第 22 轮上传分片并发](docs/optimization/2026-10-18-round22-upload-chunk-concurrency.md)。

## 45. 2026-10-18 第 23 轮：B73 注释上下文浏览器验证 + protein 轨道色调

功能/验证轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **B73 真实浏览器链路**：模板→坐标设计→chr1:100000→提取区域，得到 1,001 bp；上下文图渲染 10 kb 窗口（GC 42.1%、chr1:95,001–105,000、图例齐全）；region 首次（冷服务）619 ms，预热后 5.8–9.8 ms；10 kb 窗口 22 ms、feature-types 19 ms。特性仍在加载时窗口结束，悬停/筛选交互未完全验证（诚实记录）。
- **protein 轨道色调**：含 `protein` kind 的自定义注释轨道改用 warning 色调与其它类别区分；新增 1 项上下文图测试（`GenomeContextPanel.test.jsx` 29 passed）。
- **门禁**：前端全量 **87 files / 625 tests**、lint/build/资源同步/预算通过；后端产品未改，沿用第 20 轮 **1901 passed / exit 0**；Ruff/版本同步通过。
- **仍开放**：注释特性加载完成后的交互确认、region 冷启动预热、真实远程 RTT 上传吞吐、正式 INP、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 23 轮注释浏览器与 protein 色调](docs/optimization/2026-10-18-round23-annotation-browser-protein-color.md)。

## 46. 2026-10-18 第 24 轮：FASTA 索引校验缓存（真实烟草 3.9 s → 0.3 ms）

BUG/性能轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **发现**：`_load_index` 每次坐标读取都跑 `index_source_matches`；新版本索引记录 `source.sha256` 时会调用 `payload_sha256`；后者自带进程级摘要缓存，**只有进程首次/stat 变化后**才哈希整份 payload（真实烟草 4.4 GiB 3,712.7 ms），重复读取即使关索引缓存也只有 ~8–10 ms。索引缓存把重复读取降到 0.3 ms 并让并发首读只校验一次（第 27 轮更正早期「每次读取 3.9 s」的归因）。
- **修复**：进程内已验证索引缓存（stat 身份 key + 30 s TTL + LRU 8 + 锁；重新索引/替换立即失效，delete 清理）。真实数据只读：烟草冷 3,923.2 ms → 缓存 **0.31 ms**；B73 3.3→0.28 ms；大豆 0.4→0.23 ms。取舍：原地改写且恢复旧 mtime 最多滞后 30 s（显式记录）。
- **归因更正**：第 23 轮浏览器「首次提取区域 619 ms」经第 24 轮复核为并发页面活动下的观测；B73 服务端新进程首个 region 40.7/43.7 ms、预热 3.9–5.5 ms。
- **测试**：`tests/test_genome_index_cache.py` 4 项；定向 69 passed；后端全量 **1907 passed / 1 skipped / 34 deselected, exit 0（376.72 s）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：并发读取压测、BGZF sha 指纹/LRU 淘汰/进程重启首读成本；TTL 取舍按威胁模型确认；注释特性加载后的悬停/筛选交互；正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 24 轮索引校验缓存](docs/optimization/2026-10-18-round24-index-validation-cache.md)。

## 47. 2026-10-18 第 25 轮：索引校验缓存加固（并发首读/新建索引/LRU 淘汰）

延续 BUG/性能修复；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **并发首读**：新增 `_index_cache_load_lock` 串行化 cache miss，多个线程同时首次读取同一 genome 时只执行一次 `load_index` + SHA；其余线程命中缓存。
- **新建索引首读**：`index_genome` 写完索引调用 `_remember_validated_index`，本进程紧接着的首次坐标读取不再重复整份 SHA（stat 身份仍防替换/重索引）。
- **LRU 上限**：`_INDEX_CACHE_MAX_ENTRIES = 8`，淘汰后下次读取重新校验。
- **测试**：新增 3 项（4 线程并发只校验 1 次、新建索引首读 0 次校验、LRU 淘汰重校验），`tests/test_genome_index_cache.py` 共 **7 passed**；定向 26 passed；后端全量 **1910 passed / 1 skipped / 34 deselected, exit 0（413.62 s）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：真实烟草「新建索引→首读」复测、高并发/LRU 内存测量、30 s TTL 取舍按威胁模型确认、注释交互浏览器确认、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 25 轮索引缓存加固](docs/optimization/2026-10-18-round25-index-cache-hardening.md)。

## 48. 2026-10-18 第 26 轮：索引缓存 TTL 可配置（所有者可关闭）

延续索引缓存工作；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **设置**：新增 `PRIMER_INDEX_CACHE_TTL_SECONDS`（默认 30，非负；`0` 关闭索引级缓存→每次读取重新 `load_index`+校验，烟草实测 ~8–10 ms/次；整份 SHA 由 `payload_sha256` 摘要缓存只首次/stat 变化时发生）。`GenomeService` 构造时读取；命中/写入均遵循；`README.md` 与 `.env.example` 同步；配置契约测试 34 passed。
- **测试**：新增 `test_zero_ttl_env_disables_the_cache`；索引缓存文件共 **8 passed**。
- **语义**：默认行为与第 24/25 轮一致；`0` 把「重复读取重新加载/校验索引（烟草 ~8–10 ms/次）」的选择权交给所有者，替代硬编码取舍（第 27 轮归因更正）。
- **门禁**：后端全量 **1911 passed / 1 skipped / 34 deselected, exit 0（509.25 s，含一次测试替身兼容修复后复跑）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：真实烟草 TTL=0/30 的端到端复测、运行中环境变量变更（进程级语义）、高并发/LRU 内存、真实烟草新建索引首读、注释交互浏览器确认、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 26 轮索引缓存 TTL 设置](docs/optimization/2026-10-18-round26-index-cache-ttl-setting.md)。

## 49. 2026-10-18 第 27 轮：索引缓存 TTL/内存真实验证与第 24–26 轮归因更正

验证/文档真实性修正轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **归因更正**：`payload_sha256` 自带进程级摘要缓存，只有进程首次/stat 变化后才哈希整份 payload（烟草 4.4 GiB = 3,906.3 ms）。关闭索引缓存（TTL=0）重复读取实测 **9.57/8.12 ms**，不是第 24–26 轮写的 ~3.9 s/次；索引缓存真实收益是重复读取 **~8–10 ms → 0.31 ms（约 25–30×）** 且并发首读只校验一次。第 24–26 轮文档/证据、`docs/README.md` 历史条目与 plan §46/§48 已同步更正；默认行为不变。
- **内存**：三个真实基因组缓存合计 ≈0.9 MiB（B73 125 KB / 烟草 810 KB / 大豆 3 KB），LRU 8 下最坏几 MiB 级。
- **证据**：`docs/optimization/evidence/2026-10-18-index-cache-ttl-and-memory/`（bench.py + result.json）。
- **门禁**：本轮无产品行为变更，产品树沿用第 26 轮全量 **1911 passed / exit 0**；配置契约+索引缓存定向测试、Ruff/版本同步通过。
- **仍开放**：stat 变化后首读重新 SHA 的端到端 HTTP 复测；8 个超大索引的 LRU 内存上限；注释交互浏览器确认；正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 27 轮索引缓存归因更正](docs/optimization/2026-10-18-round27-index-cache-attribution-correction.md)。

## 50. 2026-10-18 第 28 轮：特征分区缓存预算可配置并提高默认值

性能/配置轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **问题**：特征分区缓存预算硬编码 200 MiB；B73 chr1 参考注释 173,974 条/估算 286.4 MiB 超预算 → 每次窗口查询重解析 ~1.35 s。
- **修复**：`PRIMER_FEATURE_CACHE_MAX_MB`（默认 512、非负、0 禁用常驻）替代硬编码；README/.env.example 同步；配置契约通过；新增预算设置测试。
- **结果**（B73 chr1，track=reference，4 窗口）：旧 200 MiB 无缓存 1,344.6–1,372.8 ms/次；新 512 MiB 首查 1,414.9 ms，后续 **36.8–37.1 ms（约 36×）**，常驻 286.4 MiB、RSS 117.1→277.6 MB。repeat 分区（估算 518.1 MiB）仍 read-through，留待窗口桶索引/更高预算。
- **门禁**：后端全量 **1912 passed / 1 skipped / 34 deselected, exit 0（472.31 s）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：repeat 分区常驻、不传 track 时的重复加载、浏览器端到端复测、高并发/LRU 内存、真实烟草新建索引首读、注释交互、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 28 轮特征分区缓存](docs/optimization/2026-10-18-round28-feature-partition-cache.md)。

## 51. 2026-10-18 第 29 轮：B73 注释特性浏览器加载/点击验证 + repeat 轨道缓存调优

验证/配置说明轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **浏览器验证（闭合第 23 轮遗留）**：B73 chr1:100000 提取 1,001 bp（707 ms）；注释特性 5 个（等待 3.15 s）；点击特性打开详情对话框（TE、chr1:86,444–98,123、链 -、GFF/GTF 属性）。首次 `features?type=cds` 3.9 s、repeat 3.8 s（进程内首次解析，非每次成本）；10 kb 上下文 region 19 ms、feature-types 17 ms。
- **repeat 缓存调优**：B73 chr1 repeat 分区估算 518.1 MiB > 默认 512 → read-through ~2.1–2.4 s/次；`PRIMER_FEATURE_CACHE_MAX_MB=1024` 时第二次 53.9 ms（代价 RSS +341 MB）。README/.env/settings 注释补充说明，默认仍 512。
- **门禁**：本轮无产品行为变更，产品树沿用第 28 轮全量 **1912 passed / exit 0**；定向配置/feature 测试、Ruff/版本同步通过。
- **仍开放**：repeat 窗口桶索引（替代提高预算）、不传 track 的重复加载、真实鼠标悬停、类型筛选（B73 available:false）、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 29 轮注释浏览器验证](docs/optimization/2026-10-18-round29-annotation-browser-verification.md)。

## 52. 2026-10-18 第 30 轮：特征分区字节偏移窗口索引

性能/架构轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **问题**：窗口查询必须反序列化整条染色体分区；B73 chr1 参考 50.7 MB、repeat 93.7 MB → 参考 1.35 s/次、repeat 2.3 s/次；提高缓存预算到 1024 仅 repeat 到 53.9 ms 且 +341 MB RSS。
- **实现**：分区写入同时写 `window_index/<seqid>.idx`（每个特征 `[start,end,byte_offset,length]`，二进制偏移精确）；legacy 分区惰性扫描建索引（原子发布）；窗口查询按区间过滤索引、只 seek/read 命中特征；进程内按 generation 缓存 64 MiB；索引缺失/损坏/只读自动回退全分区路径。非窗口查询路径不变。
- **结果**（真实 B73 chr1）：首次建索引参考 1,317.6 ms / repeat 1,866.7 ms；同进程后续 **6.4–6.6 ms / 8.1–8.2 ms**；新进程首查（索引持久化）91.4/114.1 ms；HTTP 后续 11.4–13.8 ms。索引磁盘 5.9/7.8 MB。6 窗口 × 2 轨道对拍 full-partition 结果一致。
- **测试**：`tests/test_feature_window_index.py` 4 项（含跨窗口长特征、惰性构建、不加载全分区、generation 失效）。
- **门禁**：后端全量 **1916 passed / 1 skipped / 34 deselected, exit 0（360.91 s）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：浏览器 INP 复测、首次建索引扫描成本、超大跨窗口特征、只读目录回退测试、并发压测、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 30 轮特征窗口索引](docs/optimization/2026-10-18-round30-feature-window-index.md)。

## 53. 2026-10-18 第 31 轮：窗口索引后的浏览器复测与边界测试

验证/测试轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **浏览器复测**（真实 B73 + Chromium，同一路径对比第 29 轮）：注释特性等待 **3,154 ms → 100 ms**；`features?type=cds` 3,927→217 ms、`track=reference&include_ancestors=true` 347 ms、`track=repeat` 3,831→241 ms；提取完成 707→202 ms；点击详情对话框仍可用（6 个特性元素）。
- **边界测试**：新增 2 项——索引构建失败（只读目录模拟）回退全分区结果一致；`chr1:1–3,000,000` 超大跨窗口特征在多个窗口均可见。`tests/test_feature_window_index.py` **6 passed**。
- **门禁**：后端全量 **1918 passed / 1 skipped / 34 deselected, exit 0（517.93 s）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：正式 INP 指标、慢盘/冷 page cache 首查、legacy 首次建索引扫描成本、并发压测、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 31 轮窗口索引浏览器复测](docs/optimization/2026-10-18-round31-window-index-browser-verification.md)。

## 54. 2026-10-18 第 32 轮：真实数据页面 CWV + INP 尝试

验证轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **CWV（真实 B73，3 次/路由 P50）**：`#/genome` TTFB 3.2 ms / LCP 88 ms / FCP 56 ms / CLS 0.04；`#/batch` 2.9 / 64 / 56 / 0；`#/primer-design` 3.3 / 104 / 52 / 0。初始冷启动 primer-design TTFB 43.5 ms、LCP 360 ms（warm 后下降；TTFB 为 loopback）。
- **INP 未取得（诚实记录）**：vitals 无交互时无 INP；真实鼠标多命令尝试在点击前会话退化为 about:blank；单脚本合成点击 + longtask 观测显示 B73 提取区域交互后 **0 个 ≥50 ms 长任务**（主线程阻塞代理，不是 INP 达标）。
- **门禁**：本轮无产品/测试变更，沿用第 31 轮 **1918 passed / exit 0**；Ruff/版本同步通过。
- **仍开放**：正式 INP/真实输入、移动端/降速 CPU、冷 page cache、远程网络 TTFB、CLS 0.04 元素、legacy 首次建索引、慢盘/冷盘、远程 RTT 上传吞吐、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 32 轮 CWV/INP](docs/optimization/2026-10-18-round32-browser-cwv-inp.md)。

## 55. 2026-10-18 第 33 轮：旧注释存储类型目录惰性重建

功能/数据兼容轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **问题**：B73 注释分区早于类型直方图功能，`GET /feature-types` 恒为 `available:false`，前端类型筛选不可用。
- **实现**：旧存储缺 `manifest.type_counts` 时惰性扫描分区生成直方图并写 `type_histogram/` 边车（seqid 级 partial、整轨道 complete，注释写锁内原子发布）；构建失败保持原 `available:false + rebuild_required:true`，异常被捕获不 500；新注释发布不变。
- **真实结果**（B73）：`seqid=chr1` reference 首次 614.9 ms → 之后 0.5 ms（7 类/173,974 条）；repeat 1,167.5 ms → 0.8 ms（20 类/228,387 条）；整轨道 reference 3,827.5 ms（1,143,803 条）、repeat 8,967.2 ms（1,776,802 条），与 manifest 计数一致。
- **测试**：`tests/test_feature_type_catalog_lazy.py` 4 项（partial 不冒充 complete、complete 计数、失败回退、缺失 manifest）。
- **门禁**：后端全量 **1922 passed / 1 skipped / 34 deselected, exit 0（491.80 s）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：整轨道首次构建 3.8–9 s（一次性）、浏览器类型筛选交互复测、外部手改分区失效假设、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 33 轮惰性类型目录](docs/optimization/2026-10-18-round33-feature-type-catalog-lazy.md)。

## 56. 2026-10-18 第 34 轮：类型目录构建失败负缓存

BUG/性能加固轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **问题**：第 33 轮惰性类型目录在只读/持续失败存储上每次 `feature-types` 调用都会重试全量扫描（reference 3.8 s / repeat 9.0 s）。
- **修复**：失败后按 `(genome, kind, seqid, manifest generation)` 记录 60 s 负缓存（上限 32），TTL 内直接返回原 `available:false + rebuild_required:true`；重发布改变 generation 立即重试；成功不写负缓存。
- **测试**：失败回退测试扩展为两次调用仅 **1 次**构建尝试；定向 `test_feature_type_catalog*.py` **11 passed**。
- **门禁**：后端全量 **1922 passed / 1 skipped / 34 deselected, exit 0**（390.92 s；首次跑 2 个 benchmark fixture `bowtie-build` 子进程失败，复跑通过，判定宿主瞬态）；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：浏览器类型筛选交互复测（本轮再次因宿主线程耗尽失败，后端 health:000、Chromium GLib task_pool 断言；非产品回归）、整轨道首次构建 3.8–9 s（一次性）、外部手改分区失效假设、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 34 轮负缓存](docs/optimization/2026-10-18-round34-type-catalog-negative-cache.md)。

## 57. 2026-10-18 第 35 轮：整轨道类型目录复用 seqid 部分边车

性能轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **问题**：整轨道类型目录构建忽略已有 seqid partial 边车，重新扫描所有分区（B73 reference 3,827.5 ms、repeat 8,967.2 ms）。
- **修复**：`build_type_histogram(seqid=None)` 逐 seqid 先读 partial 边车，仅对无 partial 的分区扫描；合并结果仍写 complete 边车，partial 不冒充整轨道目录。
- **真实 B73**：逐条访问前 10 大染色体生成 partial 共 3,265.8 ms（一次性），之后整轨道 reference 构建 **55.6 ms**（无 partial 时 3,827.5 ms）；剩余 181 个小分区仅 ~56 ms。
- **测试**：新增 partial 复用测试（两个 seqid 都有 partial 后整轨道构建 0 次分区扫描，计数仍正确）；`test_feature_type_catalog_lazy.py` 5 passed。
- **门禁**：后端全量 **1923 passed / 1 skipped / 34 deselected, exit 0（431.32 s）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：浏览器类型筛选交互复测（环境本轮仍不可用：health:000/Chromium GLib 断言）、无 partial 时整轨道首次 3.8–9 s、后台预构建、外部手改分区失效假设、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 35 轮部分边车复用](docs/optimization/2026-10-18-round35-histogram-partial-merge.md)。

## 58. 2026-10-18 第 36 轮：分区流式读取替代单体 JSON

性能轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **问题**：`gff_features.json`/`repeat_features.json` 单行 363 MB/716 MB，旧字符缓冲扫描 reference 50.2 s、repeat 54.3 s；gene CDS 三次扫描实测 **148,938.5 ms**，repeat 全基因组分页同样慢。
- **修复**：新增 `iter_feature_store`（有分区 manifest 时按 seqid 流式读分区，缺失回退单体 JSON）；`iter_feature_json` 对逐行分区格式加快速路径（任意格式回退旧扫描器）；`extract_gene_cds` 与 repeat 全基因组分页改用它。
- **真实 B73**：reference 流式 50.2→**3.79 s**、repeat 54.3→**7.22 s**；gene CDS 提取 **148,938.5→12,411.9 ms（12.0×）**，新旧 FASTA 序列完全一致（仅 header annotation_revision 不同）。
- **测试**：`tests/test_feature_store_stream.py` 2 项（分区流式/缺失回退；repeat 分页在禁用单体文件时仍读分区）。
- **门禁**：后端全量 **1925 passed / 1 skipped / 34 deselected, exit 0（496.62 s）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：gene CDS 3 次扫描未合并、浏览器/任务面板端到端复测、并发压测、浏览器类型筛选交互复测（环境阻塞）、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 36 轮分区流式](docs/optimization/2026-10-18-round36-feature-json-partition-stream.md)。

## 59. 2026-10-18 第 37 轮：gene CDS 提取合并扫描（三次→两次）

性能轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **问题**：gene CDS 提取仍三次完整扫描注释（B73 3.8 s/遍）；前两遍仅为收集少量候选行。
- **修复**：第一次与第二次扫描合并，同一遍收集目标基因记录与全部转录本记录（约 7.2 万行，受上限保护），用完全相同的规则离线筛选；第三次 CDS 扫描与拼装不变。
- **真实 B73**（5 基因，含 2 个无 CDS 错误路径）：12,491.1→8,695.0 ms 等，平均 **1.44×**；新旧 FASTA SHA-256 与错误信息完全一致；进程 RSS ~122.7 MB。
- **测试**：`tests/test_gene_cds.py` **20 passed**；真实数据 5 基因对拍。
- **门禁**：后端全量 **1925 passed / 1 skipped / 34 deselected, exit 0（478.20 s）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：第三次 CDS 扫描未合并（需单独设计/验证）、并发提取压测、真实 HTTP/任务面板端到端、浏览器类型筛选交互复测（环境阻塞）、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 37 轮两次扫描](docs/optimization/2026-10-18-round37-gene-cds-two-pass.md)。

## 60. 2026-10-18 第 38 轮：gene CDS 提取单次扫描

性能轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **变更**：一次扫描同时收集目标基因行、全部转录本行与紧凑 CDS 记录（仅拼装所需字段），扫描后按原规则分组拼装；不再为收 CDS 二次解析注解。
- **真实 B73**（5 基因，含 2 个无 CDS 错误路径）：8,695.0→5,877.3 ms 等，对第 37 轮约 **1.5×**，对第 36 轮原始基线约 **2.2×**，对第 36 轮前单体 JSON 路径约 **26×**；FASTA SHA-256/错误信息全部一致；峰值 RSS 441.7 MB。
- **测试**：`tests/test_gene_cds.py` **20 passed**；真实数据 5 基因对拍。
- **门禁**：后端全量 **1925 passed / 1 skipped / 34 deselected, exit 0（518.62 s）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：峰值内存随 CDS 行数增长（非硬 RSS 界）、并发提取压测、真实 HTTP/任务面板端到端、浏览器类型筛选交互复测（环境阻塞）、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 38 轮单次扫描](docs/optimization/2026-10-18-round38-gene-cds-single-pass.md)。

## 61. 2026-10-18 第 39 轮：gene CDS 列式存储

性能/内存轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **变更**：CDS 字段改为列式数组 + intern 字符串；分组只存命中索引，拼装时才构造 5 字段记录；父关系按需 split，去掉每行 frozenset/tuple。
- **真实 B73**（5 基因，含 2 个无 CDS 错误路径）：5,877.3→5,011.3 ms 等，约 **1.15×**；峰值 RSS **441.7→318.2 MB（−28%）**；相对第 36 轮前单体 JSON 路径累计约 **30×**；输出逐字节一致。
- **测试**：`tests/test_gene_cds.py` **20 passed**；真实数据 5 基因对拍。
- **门禁**：后端全量 **1925 passed / 1 skipped / 34 deselected, exit 0（350.84 s；首跑有 1 个瞬态 name-conflict 失败）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：峰值 RSS 仍随 CDS 行数增长、并发提取压测、真实 HTTP/任务面板端到端、浏览器类型筛选交互复测（环境阻塞）、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 39 轮列式存储](docs/optimization/2026-10-18-round39-gene-cds-columnar.md)。

## 62. 2026-10-18 第 40 轮：gene CDS 提取 HTTP/任务流水线 E2E 验证

验证轮；无产品代码变更。Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **真实 B73 + FastAPI TestClient（进程内 HTTP）**：`POST /cds/extract` 202 queued → 轮询完成 **5.52 s**；结果 1,842 bp / 26 行 FASTA，header 含 genome_id 与 annotation_revision，结果字段齐全；负路径 job **failed** 且错误明确；取消路径 200 `cancelled:true`、终态 cancelled。
- **门禁**：本轮无产品/测试变更，沿用第 39 轮 **1925 passed / exit 0**；文档链接/Ruff/版本同步通过。
- **仍开放**：独立 uvicorn 网络/浏览器任务面板 UI、SSE 事件、并发提交；浏览器类型筛选交互复测（环境阻塞）；正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 40 轮 HTTP E2E](docs/optimization/2026-10-18-round40-gene-cds-http-e2e.md)。

## 63. 2026-10-18 第 41 轮：gene CDS 独立 HTTP/SSE/并发验证

验证轮；无产品代码变更。Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **独立 uvicorn + 真实 B73**：task 202 queued；SSE `running(5%)→progress(100%)×2→completed`（4 keepalive）；终态 1,842 bp/26 行 FASTA。
- **并发**：两个不同基因任务同时提交均 completed（1,842/471 bp），并发墙钟 10.56 s（单 job ~5.5 s，符合 CPU/GIL 解释）；队列 limits（max_workers 4、io 2、external 2）与空闲状态正常。
- **门禁**：本轮无产品/测试变更，沿用第 39 轮 **1925 passed / exit 0**；Ruff/版本同步/文档链接通过。
- **仍开放**：浏览器任务面板 UI/前端轮询渲染、SSE 断线重连、高并发/队列饱和/429；浏览器类型筛选交互复测（环境阻塞）；正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 41 轮网络 E2E](docs/optimization/2026-10-18-round41-gene-cds-network-e2e.md)。

## 64. 2026-10-18 第 42 轮：任务队列饱和（429）与 SSE 断线重连验证

验证轮；无产品代码变更。Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **容量限制服务器**（max_workers=1/queue=1/io=1）：3 个 gene CDS 同时提交 → 1 个 **429 `job_queue_full`**（queue_size=1/running=1/queued=1），2 个 202；队列 telemetry capacity 2/running 1/queued 1/io limit 1；取消两个已接受任务均 `cancelled:true`，队列恢复空闲。
- **SSE 断线重连**：连接 2 s 断开（收到 running 5% 快照），任务完成后重连收到 `status completed` + 终态 `completed` 事件。
- **门禁**：本轮无产品/测试变更，沿用第 39 轮 **1925 passed / exit 0**；Ruff/版本同步/文档链接通过。
- **仍开放**：浏览器任务面板 UI/EventSource 重连渲染、429 Retry-After/退避、优先级老化、去重+取消组合；浏览器类型筛选交互复测（环境阻塞）；峰值 RSS 硬预算；正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 42 轮队列/SSE](docs/optimization/2026-10-18-round42-job-queue-sse.md)。

## 65. 2026-10-18 第 43 轮：窗口索引随机对拍审计 + 边界测试

验证/测试轮；无产品行为变更。Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **随机对拍**（真实 B73 chr1，107 窗口 × reference/repeat，含 7 个边界窗口；`include_ancestors=true`）：窗口索引 vs 强制全分区路径，`total` 与首页 ID **0 不一致**；P50 reference 12.77 vs 63.90 ms、repeat 7.50 vs 50.31 ms。
- **新增边界测试**：损坏 `.idx` 自动回退全分区并重建；未知 seqid 窗口查询返回空而不报错。`tests/test_feature_window_index.py` **8 passed**。
- **浏览器限制**：类型筛选交互复测再次因宿主线程耗尽（Chromium GLib 断言）失败；降线程参数与 no-sandbox 不兼容，已恢复包装脚本；UI 复测仍未完成。
- **门禁**：后端全量 **1927 passed / 1 skipped / 34 deselected, exit 0（388.79 s）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：浏览器类型筛选交互/真实 INP、仅 chr1/仅 total+首页 ID 的审计范围、峰值 RSS 硬预算、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 43 轮窗口索引审计](docs/optimization/2026-10-18-round43-window-index-audit.md)。

## 66. 2026-10-18 第 44 轮：队列满 429 增加 Retry-After

契约/UX 小修；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **变更**：`AppError` 增加可选 `headers`，统一错误响应传递；`JobQueueFullError` 设置 `Retry-After: 1`；其它错误不变。
- **真实 HTTP**：容量限制服务器（max_workers=1/queue=1/io=1）下 3 个 CDS 同时提交 → 1 个 **429 + `retry-after: 1`**、2 个 202；取消后队列空闲。
- **测试**：`tests/test_job_executor_scheduler.py` 新增 header 断言（14 passed）。
- **门禁**：后端全量 **1927 passed / 1 skipped / 34 deselected, exit 0（382.76 s）**；前端未改，沿用第 23 轮 87 files / 625 tests；Ruff/版本同步通过。
- **仍开放**：前端消费 Retry-After、其它错误类型 headers、浏览器类型筛选交互复测（环境阻塞）、峰值 RSS 硬预算、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 44 轮 Retry-After](docs/optimization/2026-10-18-round44-retry-after-header.md)。

## 67. 2026-10-18 第 45 轮：前端 ApiError 暴露 Retry-After

前端契约轮；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **变更**：`ApiError` 新增 `retryAfter`（秒；缺失/非有限值 null），fetch/JSON/blob 错误路径解析标准 `Retry-After`；XHR 上传复用同一处理；不改 UI 文案/策略。
- **测试**：`client.test.js` 新增 2 项（429 `Retry-After: 2` → 2；缺失/`soon` → null），该文件 **5 passed**。
- **门禁**：前端全量 **627 tests / 87 files（lint/build/资源同步/预算通过）**、lint/build/资源同步/预算通过；后端未改，沿用第 44 轮 **1927 passed / exit 0**；Ruff/版本同步通过。
- **仍开放**：任务提交 UI 消费 retryAfter、HTTP-date 形式解析、浏览器类型筛选交互复测（环境阻塞）、gene CDS 峰值 RSS 硬预算、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 45 轮前端 Retry-After](docs/optimization/2026-10-18-round45-retry-after-client.md)。

## 68. 2026-10-18 第 46 轮：窗口索引全染色体对拍审计（subagent 执行）

验证轮；无产品代码变更。用户确认配额恢复后继续 dispatch subagent；Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **分工**：Lead 派 2 个 subagent（mm / MiniMax-M3.1-Flash-Preview）：全染色体窗口索引对拍审计（本轮完成）、浏览器注释类型筛选/INP 复测（另行记录）。
- **审计结果**（真实 B73 v5，只读 overlay）：reference 190 条序列 + repeat 685 条 = **875 条序列、20,125 次窗口查询，0 不一致 / 0 跳过 / 0 错误**；reference P50 窗口 1.90 vs 全分区 1.34 ms、repeat 1.06 vs 0.60 ms（小分区全分区更快）；chr1 reference **15.2 vs 66.47 ms**、repeat **11.22 vs 55.6 ms**；峰值 RSS 604.3 MB。
- **路径区分自检**：窗口臂由 `read_window_features` 真实服务（reference=gff、repeat=repeat，0 回退），全分区臂 0 次触碰窗口索引；真实上传目录未写入。
- **门禁**：本轮无产品/测试变更，沿用第 45 轮前端 627 tests / 87 files 与第 44 轮后端 **1927 passed / exit 0**；Ruff/版本同步/文档链接在归档时复核。
- **仍开放**：顺序审计（未并发）、小分区全分区路径更快（是否按 seqid 大小选路径未改代码）、浏览器类型筛选/INP、gene CDS 峰值 RSS 硬预算、正式 INP、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 46 轮全染色体审计](docs/optimization/2026-10-18-round46-window-index-all-chromosomes.md)。

## 69. 2026-10-18 第 47 轮：真实浏览器注释类型筛选验证（纠正 subagent 误判）

验证轮；无产品代码变更。Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **subagent 尝试**：成功驱动 B73 页面、坐标提取 1,001 bp（201 ms）、6 个特性；但把类型筛选当成原生 `<select aria-label=注释类型>`，等待 30 s 超时误判为失败。
- **Lead 纠正**：实际控件是 `SearchableSelect` 的 `button[role=combobox][aria-label="注释类型"]` + `[role=option]`；真实页面列出 `全部 / exon (68,813) / CDS (61,506) / five_prime_UTR / three_prime_UTR / mRNA / gene / chromosome`，选择 exon 后特性元素 6→5（该窗口参考注释无 exon 被正确过滤，剩余 5 条为独立 repeat 轨道，不受类型筛选影响），筛选生效。
- **INP**：subagent 的 event timing `isTrusted=false`，不能作为 INP；本轮未取得正式 INP。
- **门禁**：本轮无产品/测试变更，沿用第 45 轮前端 **627 tests / 87 files** 与第 44 轮后端 **1927 passed / exit 0**；Ruff/版本同步/文档链接归档时复核。
- **仍开放**：正式 INP、repeat 轨道/多次切换/键盘可访问性、gene CDS 峰值 RSS 硬预算、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 47 轮浏览器类型筛选](docs/optimization/2026-10-18-round47-browser-type-filter.md)。

## 70. 2026-10-18 第 48 轮：浏览器验证双跑复现、证据合并与 runbook

验证/文档轮；无产品代码变更。Docker/跨平台项继续关闭。工作树仍未提交、未推送、未发布。

- **双跑复现**：两个 subagent 分别在 8822/8823 独立验证 B73 注释类型筛选，结论一致：控件存在、8 个选项、选 exon 后 `[data-feature-id]` **6→5**、chip「仅显示 exon」；API median 15.9–20.5 ms / max 46.3 ms，>200 ms 0，长任务 0。
- **INP 口径**：8822 的 Event Timing `isTrusted=false` 不可用；8823 的筛选交互为 trusted click，代理值 **32 ms（n=1）**，提取区域为合成点击，仍**不是正式 INP 基线**。
- **证据合并**：8823 复跑不覆盖并发写者，另存 `README-8823.md`/`result-8823.json`/截图/日志，Lead 在首跑 README §9 交叉链接。
- **runbook**：`docs/operations/development.md` 补 agent-browser 单次 Bash 调用、长 eval、`--args` 单 token、`--session` 隔离、自定义 combobox 选择器、采集器落盘等经验。
- **门禁**：本轮无产品/测试变更，沿用第 45 轮前端 **627 tests / 87 files** 与第 44 轮后端 **1927 passed / exit 0**；Ruff/版本同步/资源对账/文档链接复核通过。
- **仍开放**：正式 INP/多轮采样、注释密集位点复测、repeat 筛选/键盘可访问性、gene CDS 峰值 RSS 硬预算、远程 RTT 上传吞吐、慢盘/冷盘、远程 gzip 墙钟、真实 10k 库统计。
- 完整验证记录：[第 48 轮双跑复现](docs/optimization/2026-10-18-round48-browser-dual-run.md)。

## 71. 2026-10-18 第 49 轮：gene CDS 内存预算、模拟 RTT、远程 gzip、10k 冷热列表、密集注释浏览器

性能/验证轮；Docker/跨平台项继续关闭。基线 `573ed9c` 已提交；本轮改动待验收后提交。

- **gene CDS 有界内存**：新增 `PRIMER_GENE_CDS_MAX_IN_MEMORY_CDS_ROWS`（默认 500000，0=two-pass）；B73 two-pass **8.809 s / 227.3 MiB** vs 单遍 5.095 s/302.9 MiB（−25%），三基因 FASTA SHA 一致；默认 B73 仍单遍。定向 76 passed。
- **模拟远程 RTT 上传**：延迟代理实测 RTT P50 77.39 ms；12×256 KiB 串行 2.128→并发 0.593 s（3.59×）、8×1 MiB 3.879→1.029 s（3.77×），失败 0；乱序 finalize/索引/删除全通过。loopback 并发反而慢 6–15%。
- **远程 gzip（ASGI）**：真实库端点 5.27×/5.47×/22.76×/3.90×；loopback 全部不压缩；2 MB DNA 压缩 CPU 1366 ms（收益需 >8.7 Mbit/s），列表 JSON 1.5–4 ms（>330 Mbit/s 即划算）。
- **10k 合成库**：冷全量 2,126.5 ms/热 183.7 ms，cold page50 123.4 ms/热 0.5 ms，summary 0.8/0.5 ms；慢盘未验证（无 root/cgroup）。
- **浏览器密集注释**：chr1:1,000,000 → 1,001 bp、49 特性；reference 34/repeat 4；类型筛选 8 项，选 gene 后 **49→4**；subagent driver 选择器错误导致原 result FAILED，已由 Lead 修正验证。键盘 a11y 未通过、正式 INP 未取得。
- **门禁**：gene 定向 76 passed；后端全量 **1950 passed / 1 skipped / 34 deselected, exit 0（542.79 s）**；前端沿用第 45 轮 627 tests/87 files；Ruff/版本同步通过。
- **仍开放**：正式 INP、类型 combobox 键盘可访问性、真实跨网 RTT/gzip、慢盘/冷盘、repeat 分页、>500k CDS 真实库。
- 完整验证记录：[第 49 轮](docs/optimization/2026-10-18-round49-memory-rtt-gzip-10k.md)。

## 72. 2026-10-18 第 50 轮：密集注释、键盘可访问性、多轮 trusted INP 代理、repeat 轨道

浏览器验证轮；无产品代码变更。Docker/跨平台项继续关闭。基线 `e9fe0e8`。

- **密集注释**：chr1:1,000,000 → 1,001 bp、49 个特性；reference 34 / repeat(TE) 4；类型 combobox 8 项，选 `gene (5,892)` 后 **49→4**。subagent driver 选择器错误导致原结果 FAILED，Lead 修正后复测成功。
- **键盘**：120 次 Tab 可达类型 combobox（DOM tab index 68）；ArrowDown 打开/暴露 8 options；Enter 提交并归还焦点；Escape（打开时）关闭并归还焦点（subagent 的 escape 伪失败是 Enter 已先关闭 listbox）；120 次 Tab 显示 SVG 特性节点占据 tab 顺序（改进候选，未改产品）。
- **trusted INP 代理**：主样本 5/5 轮全部真正切换（exon→CDS→gene→mRNA→全部），每轮最大 **P50 16.0 / P95 22.4 / max 24 ms（n=5）**；全部 trusted 条目 n=40 P50 16.0 / P95 24.4 / max 32 ms；longtask 0；第二样本 3 轮有效 P50 32/P95 32/max 32。限制：16ms 阈值漏报、8ms 量化、n=5 远低于 n≥50、无 throttling/98 分位 → **不是实验室级 INP**，正式 INP 仍开放。
- **repeat**：不是类型 option；50kb 窗口 25 条、无分页可测；更密集位点未测。
- **门禁**：无产品/测试变更，沿用第 49 轮后端 **1950 passed / exit 0** 与第 45 轮前端 **627 tests / 87 files**；Ruff/版本同步/文档链接复核通过。
- **仍开放**：正式 INP（≥50 交互/98th percentile/throttling）、Escape 焦点归还复现、键盘 Shift+Tab/Home/End、120 Tab 改进、repeat 分页、慢盘/冷盘、真实跨网 RTT/gzip、>500k CDS 真实库。
- 完整验证记录：[第 50 轮](docs/optimization/2026-10-18-round50-keyboard-inp-repeat.md)。

## 73. 2026-10-18 第 51 轮：真实冷缓存 / 真实网卡 gzip / >500k CDS 大库 / 键盘与 repeat 分页 / 实验室 INP

证据轮；**无产品代码变更**（只有证据脚本与文档更正）。Docker/跨平台项继续关闭。基线 `b353a19`。

- **反证（先做的一步）**：第 49 轮的「冷缓存」用 `posix_fadvise(DONTNEED)` 制造，本轮 `mincore` 实测**驻留 1.0 → 1.0，完全没驱逐**；
  用 `O_DIRECT` 写出的控制文件驻留 0.0，证明探针可信。设备真读基线 **O_DIRECT 210.2 MB/s vs buffered 11,603.2 MB/s（55×）**。已更正第 49 轮文档与 10k 库证据。
- **真实冷缓存（无 root）**：cgroup v2 的 `memory` 控制器委派进 systemd user unit，`memory.reclaim` 可写；
  关键机制是**页缓存按首次读取它的 cgroup 计费**，所以必须先把库复制成全新目录再预热/回收（对已缓存文件连写 400 次全部 `EAGAIN`）。
  10k 合成库冷 n=10 / 热 n=5：冷 page50 **P50 168.24 / P95 2,663.10 ms**（热 0.51 ms）、冷全量 **P50 127.53 / P95 1,384.82 ms**（热 116.04 ms）、summary 冷热都在 0.5–0.7 ms（不读每条元数据）。**慢盘仍未验证**（无 sudo/无 `/dev/fuse`/无 `/dev/loop*`）。
- **真实网卡 gzip / RTT**：后端绑 `0.0.0.0:8832`，loopback 与网卡 `10.133.20.92` 同一进程对照，客户端 `trust_env=False`。实测 RTT loopback 1.0387 ms / 网卡 1.0938 ms（n=30）。
  loopback + gzip **不压缩**、`Vary: Origin`；网卡 + gzip **压缩**、`Vary: Accept-Encoding, Origin`。
  压缩比 5.27×/5.47×/22.76×/3.90×。2 MB region 的 gzip 代价全在服务端压缩 CPU（`x-response-time` 两侧都 ~22.5 ms，`zlib level=9` 单独测 1,465.84 ms）。
  实测交叉点（chunk 模型，真实 socket）：region **单程 63.29 ms / 实测 RTT 181.09 ms / 8.28 Mbit/s**，features 42.22 ms / 138.22 ms / 12.42 Mbit/s。
  纯 latency 模型两档失败（代理断连），**未验证**。
- **>500k CDS 库**：合成但结构真实的 **640,169 行 CDS** 库（6 seqid/6 分区/35,379 基因/正负链/phase 非零/多转录本）。
  包装 `_scan_annotation` 计数证明默认配置**实测走 two-pass**（2 次扫描，`=0` 两次、`=100000000` 一次）；5 基因 × 3 配置 FASTA SHA **逐字节一致**；
  `SYNPROBE03` 单遍 7.729 s / 364.5 MiB vs two-pass 13.256 s / 243.3 MiB（RSS −33.3%，墙钟 1.72×）；边界 6 用例全对（恰好等于阈值=单遍、−1=two-pass、histogram 回退、两者皆无=保守单遍）。
- **键盘**：Escape **73 次可信输入 73/73 回到「注释类型」触发器**，BODY/其它 0 次 → **不是 bug**（第 50 轮那次 BODY 落点未复现；microtask 采样早于 `setTimeout 0`，是批处理不是竞态）。
  Shift+Tab 反向 54 次可达。Home/End 折叠态两类 combobox 一致无效（**实现如此**，APG 可选键）；
  **展开态 searchable 的 Home/End 全无效而同会话 ArrowDown 生效**（可用性缺口，非 APG 违规），展开态非 searchable Home/End 生效 3/3（对照）。本轮未改产品。
- **repeat 分页**：三段式扫描找到最密 50 kb 窗口 **chr1:137,225,001–137,275,000（305 条，299 条 `centromeric_repeat`＝着丝粒）**；
  默认 500 条/页只有 1 页且翻页 disabled，改 100 后 4 页，点「下一页」文案 `1/4→2/4` 且两页 100 个 id **0 交集**（双证据），可原路返回，无空页/无重复。
  附带：无跳页控件（未验证，控件不存在）；翻页使按钮 disabled 时**焦点掉到 BODY**（可访问性瑕疵，未修）。
- **实验室 INP（做完但不构成 INP）**：正常 106 次 trusted 交互 / 9 个 4 秒窗口 / 窗口值 P98 **48 ms（rank 9/9＝max）**；限速（CPU 4× + RTT 50 ms + 10 Mbps，CDP 实测生效三条证据）48 次交互 / 5 窗口 / P98 **248 ms（rank 5/5＝max）**；
  两场景 `constitutes_inp=false`，只能读作「本次运行最差的一次交互」。限速场景 long task 0→14（最长 217 ms）。
- **门禁**：后端全量 **1950 passed / 1 skipped / 34 deselected, exit 0（348.79 s）**；Ruff、版本同步、`git diff --check` 通过；本轮未改前端，沿用第 45 轮 **627 tests / 87 files**。
- **仍开放**：可宣称的 INP（需 ≥50 交互 + ≥50 窗口）、真实慢盘、跨主机/广域网测量、
  searchable combobox 的 Home/End 一致性修复、翻页按钮 disabled 时焦点掉 BODY、跳页控件（产品决策）、gzip 按载荷设阈值（产品决策）。
- 完整验证记录：[第 51 轮](docs/optimization/2026-10-18-round51-coldcache-nicgzip-largecds-inp.md)。

## 74. 2026-10-20 第 52 轮（本轮范围验证完成）：键盘/分页修复、长序列与 CE Design 评估

- Home/End 搜索框光标边界跳转、注释/repeat/模板库分页焦点转移已实施；637 tests / 87 files、lint、build、资源同步与预算通过。Node 26 全量需 `NODE_OPTIONS=--no-experimental-webstorage`；默认环境失败记录保留。
- 异步焦点所有权先复现 3 失败、修复后通过：用户移开焦点后不得抢回。新构建 Chrome 7 项 trusted 验收通过，含 searchable/非 searchable Home/End、Escape、305 条 repeat 的 4 页 Enter 往返和两端 disabled 焦点转移；其他浏览器/屏幕阅读器未验证。
- 正常/限速各 80 有效轮，观察交互 ID 153/155，各 80 个自定义 4 秒窗口；窗口 P98 56/224 ms。**纠正 §73 及更早口径：INP 没有 50 窗口要求，窗口最大值 P98 不是标准 INP。** 错误 `constitutes_inp=true` 已撤回并复算；标准 collector 采集仍开放。
- [慢盘与跨主机交接](docs/optimization/2026-10-20-round52-slow-disk-cross-host-handoff.md)：换环境，不再本机重试；不提供未经验证的设备命令或假 CLI 参数。
- [CE Design 评估](docs/optimization/2026-10-20-round52-single-enzyme-ce-design-evaluation.md)：官方单酶流程是载体线性化 + 同源重组引物。现有 digest 已支持单酶；新设计需同源臂/切口/junction 契约和独立科学验证，仅评估、不实施。
- 验证、回滚单位与后续范围：[第 52 轮记录](docs/optimization/2026-10-20-round52-accessibility-inp-progress.md)。本轮交付止于两项修复、长序列跑法/口径纠正、环境交接和功能评估；标准 INP、新硬件测量、新克隆实现仍非已验证事实。完成最终校验后关闭本轮目标；仅本地提交，不推送/发布。
- 追加指定子代理路由 `mm/minimax-3.1f` 被会话拒绝（not allowed）；未派遣、未使用替代模型，不冒充独立审查。

## 75. 2026-10-20 最新稳定依赖与环境冲突迁移（已完成）

- 用户要求升级最新版并修复环境；已批准最新兼容组合，ESLint 暂留 9.x（最新 React/a11y 插件 peer 不接受 10），不用 force 或 legacy-peer-deps。
- 以 `dfad650` 干净工作树为基线。前后端清单、锁文件、项目虚拟环境、Vite/Vitest/React/Zod 与 CI 命令分批迁移；内嵌 primer3-py 更新独立 diff/编译/科学回归，不 pip 覆盖，不改科学判据。
- **包管理器统一 pnpm 12.14.0**（用户后续要求）：`packageManager` 固定、唯一锁文件 `frontend/pnpm-lock.yaml`，`frontend/package-lock.json` 已删除；有效开发/CI/Docker/打包/当前文档入口全部改 pnpm，历史证据文档不改写。
- **科学绑定 2.3.0 → 2.3.1**：本地补丁（thermo 锁、bindings 包装、禁 VLA、Win32 垫片）逐条保留，Cython 3.1.8 重编；A/B 对拍 **4 处差异**，设计/热力学输出**逐键相同**，非 ASCII 由哨兵值 `-999999.9999` 改为显式 `ValueError`（上游内存安全修复）。
- **环境冲突按根因修**：pnpm store 操作锁（只读 `$XDG_RUNTIME_DIR` → 真实写探针 + `.tool-tmp` 回落）、pnpm 12 的 `--` 参数转发（门禁改 `--pool=threads --maxWorkers=1`）、Node 26 实验性 `localStorage`（随 Vitest 5/jsdom 30 消失）、仓库根 `*.egg-info` 遮蔽版本元数据、宿主 `no_proxy` 含裸 `[::1]` 致 httpx `Invalid port`（测试侧 `trust_env=False`，不改宿主）、`.nvmrc` 与新 engines 冲突、CI Node 版本浮动（钉 22.23.3）。
- **门禁（升级后实跑）**：后端 **1950 passed / 1 skipped / 34 deselected, exit 0（329.83 s）**、Ruff exit 0、`pip check` 无破损；前端 **87 files / 637 tests passed, exit 0**、lint/build 通过、预算 gzip **+0 B**、资源同步无差异；浏览器关键流程 **6/6 pass**（bundle SHA-256 一致、设计 100 对、模板选择、分页 1/10→2/10、克隆入口）。**第 52 轮绿色结果不再继承。**
- **仍开放**：跨平台原生 ABI、pydantic-settings 2.16.1（项目 pip 镜像未同步，固定 2.16.0）、ESLint 10（待插件 peer 放开）、远端 CI 实跑、屏幕阅读器与跨浏览器矩阵。
- 方案、验收、回滚与后续证据：[依赖迁移](docs/optimization/2026-10-20-latest-dependencies-migration.md)；证据目录：[evidence](docs/optimization/evidence/2026-10-20-latest-dependencies/)。

## 77. 2026-10-24 双远端同步与便携版（部分交付，Windows 外部阻塞）

- 用户批准 main 普通推送到 CNB 与 GitHub；修复提交 e5cb9d4 已成功推送并两端核验 SHA，不改写版本 tag。
- 首轮 Linux 冻结包健康正常但合成 HTTP 500；已补齐引擎 CSV，解压修复包 10 项真实功能/原生工具通过，后端全量 1955 passed、新增 gate 相关回归另 27 passed；本机构建 glibc 2.43，不承诺 Ubuntu 22.04。
- Windows x64 未交付：新 GitHub push 和 dispatch 均因账户付款/额度限制未启动 runner，产物为 0，需账户所有者恢复额度或提供原生 Windows 环境；不反复重试同一外部失败，不宣称 CI 构建完成。CNB 仅核验推送，远端 CI 未验证。
- 具体命令、回退单位与产物/未验证边界见[交付记录](docs/optimization/2026-10-24-portable-delivery.md)。

## 76. 2026-10-20 设计页布局与 CDS 解析加速（本轮范围已完成）

- 用户要求常规导航显示克隆检查/合成优化、优化截图布局并加速 CDS 提取；已实施导航提升、下拉真实按钮尺寸修复、统计卡片自适应及工具栏换行。
- CDS 仅优化紧凑行 JSON 解码，保留 consumed-length 校验与现有回退/错误行为；不改转录本、坐标、phase、内存预算或科学判据，不新增缓存/依赖。
- 四档浏览器下拉溢出 12→0px，GC/坐标横向裁切归零；B73 热缓存 n=5/臂 P50 5.015→4.240s（−15.45%）、完整结果/错误一致；后端 1955 passed、前端 638 tests / 87 files、lint/build/预算通过。应用已重启保持 0.0.0.0:8000；跨浏览器、冷盘及深色文字对比度仍非已验收项。详见[本轮记录](docs/optimization/2026-10-20-layout-cds.md)。

## 78. 2026-10-29 优化版核查、双远端确认与便携包复验（Linux 已交付，Windows 仍外部阻塞）

- **运行与核查**：当前源码（`fd016b0`）以 `./.venv/bin/python -m primer3.web --host 0.0.0.0 --port 8000 --no-browser` 启动，监听 `0.0.0.0:8000`，http://10.133.20.92:8000/ 可达。真实 HTTP 核查 8 项全通过：health ok、ready 4 项全 true（engine BindingsRunner）、首页 + 7 个 JS/CSS 全 200 无 404、设计 2 对（含 left/right/pair thermo）、EcoRI 1 切 5+9 bp、合成 MKT*→ATGAAAACCTAA 且默认终止密码子不变、multipart FASTA 上传索引区域序列与 `SEQ[14:25]` 一致、6 个原生 companion + BLAST+ 离线全部 rc=0。首轮打包失败点（缺 `complements.csv` 致 HTTP 500）未复现。
- **进程托管更正**：子代理用 `setsid nohup` 起的服务在其会话回收时被优雅 SIGTERM 关闭；改为常驻终端托管后稳定驻留。宿主 `HTTP_PROXY` 会代理 `127.0.0.1`/`localhost`，客户端须 `--noproxy '*'`/`trust_env=False`，服务端须导出 `no_proxy`。
- **便携包复验（实跑，非引用）**：`primer-workbench-linux-x86_64-20261024.tar.gz` 408304823 B，重算 SHA-256 `dd4025548c69477092920550b7e0f9f13b7678d68800cc8798f4225a34d003ae`，侧车 `sha256sum -c` OK。冻结冒烟 **10/10 passed**（exit 0，二次重跑同样 passed，代理未干扰）。独立解压直启：health/ready 200、设计 `pair_count=3`、合成 MKT* 正常；`/proc/<pid>/maps` 对仓库 .venv 与 miniforge **0 命中**，证明依赖来自包内。负控证明两个资源载荷必需：移除 `complements.csv` → HTTP 500，移除 `e_coli_316407.csv` → HTTP 422（均在硬链接克隆上做，交付物未动）。
- **不重建的理由**：`packaging_commit=e5cb9d4`，`git diff --name-only e5cb9d4..HEAD -- primer3 packaging scripts frontend tests` 为空 —— `fd016b0` 相对打包提交**只增文档**，产物即当前优化版代码内容；重建只会得到功能相同、摘要不同的归档并需重新全量复验。
- **双远端**：发布前确认 `cnb=https://cnb.cool/crl-code/primer` 与 `origin=https://github.com/caoronglin/primer-workbench.git`，分支均为 `main`；两端远端 SHA 经 `git ls-remote` 实读同为 `fd016b0b25ecdfe691bc2ae3c21de5e015d77432`，本轮推送均为 `Everything up-to-date`（无需推送）。未强推、未新建/改写 tag、未删除远端 ref。
- **GitHub 连不上的根因**：本机 DNS 把 `github.com` 解析到 `20.205.243.166`，该边缘 IP 的 443 被丢弃（SYN 无应答）；`api.github.com` 443 可直连 200，`github.com` 换 `140.82.121.4` 返回 200 且证书 `CN=github.com` 校验 OK。本机 xray 代理（127.0.0.1:10808）CONNECT 200 但隧道内 TLS 停滞，只服务境内目标。`GIT_SSL_NO_VERIFY`/`sslVerify=false`/`HTTP/1.1` 同报 `error:0A000126` —— 是**传输黑洞，不是证书或 git 配置问题**。可用路径（仅命令行、未持久化）：`git -c http.proxy= -c http.https://github.com.proxy= -c http.curloptResolve=github.com:443:140.82.121.4`。
- **Windows x64 仍外部阻塞**：间隔 5 天后**只派发一次** run 40899242441，门禁 job 1 s 失败、**无 runner**、其余 job skipped、artifacts 0，原始注解与 10-24 三个 run 完全一致（账户付款/额度限制）；job 日志 404 `BlobNotFound`。未改额度、未用旧版二进制顶替、未宣称 CI 构建完成。本工作流最后成功为 37923061100（2026-10-09）。CNB 无 Windows 兜底（官方节点均为 Linux 容器）。
- **CNB 远端流水线为红（首次取得实证）**：`fd016b0` 与 `e5cb9d4` 的 `cnb/push/pipeline-1(main-verify)`、`pipeline-2(main-package-linux)` 均为 `state=error`（约 2m），更早 main 提交无状态记录，`commit-assets` 为 `[]`（无候选包附件）；本轮推送 `12fd073` 后再次复现（error 2m 8s / 2m 18s、无附件），**三次连续推送结果一致，属稳定复现而非偶发抖动**。根因**不可读**：阶段日志需 `repo-cnb-trigger:r`、构建历史需 `repo-cnb-history:r`，当前 token 不足（HTTP 403 errcode 10023），本机无 docker/podman 可复现，**未擅自扩大 token 作用域**。指向共享「工具链」stage 早期失败是**假设**而非已证实根因。
- **门禁**：`pytest tests/test_packaging.py tests/test_portable_smoke.py -q` **27 passed** exit 0。后端全量、前端全量、lint/build/预算本轮**未重跑**（`fd016b0` 相对 `e5cb9d4` 仅 3 个 .md、+15/−9），沿用 10-24 已验证结论不冒称本轮实跑。
- **交付物**：`dist/portable/primer-workbench-linux-x86_64-20261024.tar.gz`，408304823 B，SHA-256 `dd4025548c69477092920550b7e0f9f13b7678d68800cc8798f4225a34d003ae`，Linux x86_64 / glibc 2.43（仅声明当前宿主兼容）。同目录**无后缀**归档（`765f1a5c…`）是首轮失败构建，**不是交付物**。
- **仍开放**：Windows x64 包（账户计费）、macOS 包、更老 Linux 发行版兼容、联网路径（在线 NCBI / Bowtie）、CNB 红流水线根因（需只读 scope）。详见[本轮交付记录](docs/optimization/2026-10-29-portable-release.md)与[证据目录](docs/optimization/evidence/2026-10-29-portable-reverification/)。


## 79. 2026-11-02 Node 26 LTS 与剩余功能收口（最终产物待下载）

- Node入口统一26.13.0 LTS，前端663tests/88files、lint/build/预算通过；44文件远端产物已下载同步，资源对账已绿。最新产品源码7e40119的最终回归正在执行。
- §67剩余功能：批处理/外向引物提交429倒计时与退避、HTTP-date与服务端Date校时已实施并通过全量前端回归。其它任务入口退避未接入，不宣称全任务统一；真实浏览器/屏幕阅读器/跨浏览器仍开放。
- 重命名元数据发布原子失效分页快照，防止同序ID列表重建后复用旧同名冲突计数；新增先失败后通过的定向测试。
- Windows缓存步骤固定Bash；普通main执行release gate，手动/tag/发布意图才构三平台包；手动/push独立并发组，避免新推送替换显式等待任务。
- 旧bfcc53f三平台均已构建并通过冻结冒烟，仅用于流水线验证；run41425350708（7e40119）三平台候选包已完成并下载校验：Linux 380,903,662 B `85a29cc2…`、macOS 269,618,105 B `25a66cbd…`、Windows 199,113,838 B `81189eef…`，各 10/10 冻结冒烟 passed。S0 契约改动晚于该构建，最终产物需按新 HEAD 重建。
- **S0 契约止血已实施**：`screen_specificity` 成为单设计全基因组筛查唯一开关（默认 `false` 不排队），`bowtie_enabled` 只补充已请求的筛查；前端开关不再因已索引参考被强制点亮/禁用，请求值与界面一致；错配预算前端对齐 API 的 `2`（已披露影响）。证据：[S0 记录](docs/optimization/2026-11-03-s0-screening-contract.md)。
- 键盘Home/End和分页焦点以§74已完成状态为准；科学判据与新克隆设计不在本次改动中。标准INP、慢盘/跨主机测量、CNB根因与其它任务入口仍开放。
- 当前证据：[Node与CI](docs/optimization/2026-11-02-node26-frontend-ci.md)、[任务退避](docs/optimization/2026-11-02-job-submit-retry-after.md)。

- **重命名竞争已修复**：后台索引的迟到快照曾把旧名称写回磁盘并撤销重命名（同名计数断言间歇失败）。`_publish_genome_metadata` 新增 `preserve_name`，持锁时读取当前显示名，索引流程不再决定名称。证据：[竞争修复记录](docs/optimization/2026-11-03-genome-rename-index-race.md)。

- **最终产物**（HEAD 4ac9e70）：Quality/Python3.15/portable push 门禁全绿；手动 portable run 41614078373 三平台成功，SHA-256 全部校验通过、冻结冒烟各 10/10。产物在 `dist/remote/4ac9e70/`。

- **外部阻塞（非本轮改动）**：最后的两个纯文档提交 `c1f767e6`/`3948004` 的 CI 任务未获得 runner，注解为账户付款/额度限制；产品代码 HEAD `4ac9e70` 的全部门禁与三平台产物均已通过。

- **CNB 流水线首次全绿**：改用 CNB CLI（OAuth 设备授权）后取得 `repo-cnb-history:r` / `repo-cnb-trigger:r` 权限，流水线真正执行并暴露三处真实缺陷——`prepare_bowtie.sh --print-env` 的 stdout 污染（eval 执行了提示行）、editable 安装的 egg-info 遮蔽版本元数据、冻结冒烟 BLAST 的 30 s 墙钟过紧。三处均已修复；`dbe23dc` 的 build 全绿（后端+前端门禁、打包、校验和、commit 附件），CNB Linux 便携包已下载并校验通过。证据：[CNB 记录](docs/optimization/2026-11-03-cnb-pipeline-unblocked.md)。
