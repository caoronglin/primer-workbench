# Development Guide

## Prerequisites

- Python 3.14+；3.14 / 正式 3.15 已通过本地全量；3.14 发布门禁保留，另设 Python 3.15 CI（远端待验）。当前实测状态见迁移记录。
- Node.js：`frontend/package.json` 的 engines 要求 `^22.22.2 || ^24.15.0 || >=26.0.0`；`frontend/.nvmrc` 固定为 26.13.0（当前 Node 26 LTS，代号 Lithium）。包管理器只有 pnpm：`packageManager` 固定 `pnpm@12.14.0`，engines 要求 `>=12.14.0 <13`，锁文件为 `frontend/pnpm-lock.yaml`（仓库内没有 npm 锁文件）。当前测试工具链为 Vitest 5 + jsdom 30：先前「Node 26 的实验性 `localStorage` 遮蔽 jsdom 实现」的问题已随工具链升级消失，Node 26.13.0 作为当前目标运行时；Node 26.10.0 已实测无需 `NODE_OPTIONS=--no-experimental-webstorage` 即可跑通全量（87 files / 637 tests）。注意 pnpm 12 的参数转发：`pnpm run test:run -- --pool=threads` 里的 `--` 会被原样传给脚本，其后的参数变成位置参数而被 vitest 忽略，门禁一律写成 `pnpm run test:run --pool=threads --maxWorkers=1`。
- C compiler (gcc/clang) if building C extensions from source

依赖升级与 3.15 验证见 [迁移记录](../optimization/2026-10-17-python315-dependency-migration.md)。使用 3.15 时需安装完整更新的依赖，并重新编译两个原生扩展；不要复用 3.14 的 `.so`/`.pyd`。

## Backend Setup

```bash
# Install Python dependencies
pip install -e ".[dev]"

# Run development server with auto-reload
python -m primer3.web --reload --no-browser

# Or use uvicorn directly
uvicorn primer3.web:create_app --factory --reload --host 127.0.0.1 --port 8000
```

CLI flags, environment variables and `.env` share one precedence rule:
explicit CLI flag > environment / `.env` > `Settings` default. For example,
`PRIMER_WEB_PORT=9000 python -m primer3.web` listens on 9000 and
`--port 9100` overrides it again. `PRIMER_OPEN_BROWSER=false` and
`--no-browser` both suppress the browser launch.

## Long-running / LAN server

The reload command above is for development. To keep a server up beyond the current
terminal, and to reach it from another machine, use the serve helper. It binds
`0.0.0.0` by default, writes a PID file and a log, waits for `/api/v1/health` before
reporting success, and refuses to start a second copy when the port is already
listening (judged by the listener, not by a PID lookup, which containers often hide):

```bash
scripts/serve.sh start      # 0.0.0.0:8000 by default
scripts/serve.sh status     # bind / listener / health / ready
scripts/serve.sh logs 80
scripts/serve.sh restart
scripts/serve.sh stop
```

Override with `PRIMER_SERVE_HOST`, `PRIMER_SERVE_PORT`, `PRIMER_DATA_DIR`,
`PRIMER_SERVE_LOG`, `PRIMER_SERVE_PID` or `PRIMER_BIN`.

On Windows, or when the server must survive logout and reboot, install the
user-level unit instead:

```bash
mkdir -p ~/.config/systemd/user
cp scripts/primer-web.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now primer-web
loginctl enable-linger "$USER"
```

`scripts/serve.sh` launches the process with `setsid` + `nohup`, so it has to run from
a normal shell or from systemd. A sandbox that tears down its whole process group the
moment the command returns will take the server down with that call.

The API will be available at http://127.0.0.1:8000 with:
- API docs: http://127.0.0.1:8000/docs
- OpenAPI JSON: http://127.0.0.1:8000/openapi.json

## Frontend Setup

```bash
cd frontend
pnpm install
pnpm run dev
```

The Vite dev server runs at http://127.0.0.1:5173 and proxies `/api` requests to port 8000 automatically.

## Running Both Simultaneously

Run backend in one terminal, frontend dev server in another:

```bash
# Terminal 1
python -m primer3.web --reload --no-browser

# Terminal 2
cd frontend && pnpm run dev
```

Open http://127.0.0.1:5173 for hot-reloaded frontend dev.

## Testing

```bash
# Python tests
python -m pytest tests/ -v

# Frontend tests
cd frontend && pnpm run test:run --pool=threads --maxWorkers=1

# Frontend type checking/lint
cd frontend && pnpm run lint
```

### Native extension build

For a clean ABI build (CI and desktop packaging), remove stale shared objects
and run `python setup.py build_ext --inplace` before importing or testing.
The supported release gate is `python -m pytest tests/ -q`; archived legacy API
contract tests are intentionally excluded by the project pytest marker.

## Building Frontend Assets

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm run build
cd ..
node scripts/sync-web-assets.mjs
```

Vite's canonical output is `frontend/dist/`. The sync step embeds the same
bundle in `primer3/web_assets/` for FastAPI/PyInstaller consumption. Docker also
consumes `frontend/dist/` directly before packaging.

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PRIMER_WEB_HOST` | 127.0.0.1 | Bind address (CLI flag `--host` overrides) |
| `PRIMER_WEB_PORT` | 8000 | Port for CLI/uvicorn entries (CLI flag `--port` overrides). The Docker image keeps a fixed internal 8000; change the Compose port mapping instead |
| `PRIMER_DATA_DIR` | ./primer-data | Data directory |
| `PRIMER_LOCAL_DATA_ROOT` | (unset) | Optional separate directory for reference/template files |
| `PRIMER_MAX_UPLOAD_SIZE` | 8589934592 | Max upload in bytes (8 GiB) |
| `PRIMER_MAX_PARSE_SIZE` | 268435456 | Max in-memory parser input (256 MiB); must not exceed max upload size |
| `PRIMER_MAX_EXPANDED_SIZE` | 8589934592 | Max bytes one compressed upload may decompress to (8 GiB); must not be smaller than max parse size |
| `PRIMER_MAX_COMPRESSION_RATIO` | 200 | Max expanded/compressed byte ratio for one compressed upload |
| `PRIMER_CHUNK_SIZE` | 4194304 | Chunk size in bytes for chunked uploads (4 MiB) |
| `PRIMER3_CORE_PATH` | (auto-detect) | Path to the `primer3_core` binary; legacy alias `PRIMER_PRIMER3_CORE_PATH` accepted |
| `PRIMER_USE_BINDINGS` | true | Prefer Cython bindings; `false` forces the subprocess engine |
| `PRIMER_THERMO_CACHE_SIZE` | 10000 | Thermodynamic calculation cache size; legacy alias `PRIMER_THERMO_CACHE` accepted |
| `PRIMER_MAX_WORKERS` | 4 | Concurrent persisted-job workers |
| `PRIMER_JOB_QUEUE_SIZE` | 32 | Pending jobs admitted beyond active workers |
| `PRIMER_JOB_IO_WORKERS` | 2 | Concurrent genome/upload I/O jobs |
| `PRIMER_JOB_EXTERNAL_WORKERS` | 2 | Concurrent Bowtie/BLAST jobs |
| `PRIMER_JOB_PROGRESS_PERSIST_INTERVAL` | 0.25 | Minimum seconds between progress snapshots |
| `PRIMER_UPLOAD_TTL_HOURS` | 72 | Retention for abandoned upload sessions |
| `PRIMER_JOB_TTL_HOURS` | 168 | Terminal job-history retention (`0` disables TTL pruning) |
| `PRIMER_JOB_HISTORY_MAX_RECORDS` | 500 | Maximum retained terminal records (`0` disables the cap) |
| `PRIMER_JOB_HISTORY_INLINE_RESULT_BYTES` | 65536 | Result size threshold before gzip sidecar archival |
| `PRIMER_OPEN_BROWSER` | true | Auto-open browser on start; `--no-browser` overrides |

## Project Structure Reference

See `docs/architecture/overview.md` for module layout.


### SMB 挂载上的验证

如果 `.venv/bin/python`、`node_modules/.bin/*` 或 esbuild 显示为 664，先检查挂载权限；不要把 EACCES 当成产品失败，也不要在原仓库强行重装覆盖依赖。可在 `/tmp` 创建当前代码快照并恢复其中原生工具的执行位；验证记录必须注明源码快照与主工作树的对应关系。`bash scripts/serve.sh` 可绕过脚本自身执行位，但不会修复子进程的二进制权限。

本轮还复现了沙箱中的 asyncio 跨线程唤醒超时。若 TestClient 卡在 `start_task_soon`，先用最小事件循环程序区分执行环境问题；未得到退出码的测试不得写作通过。

### 后台服务/浏览器任务残留导致的线程耗尽

同一会话里反复启动隔离服务（`python -m primer3.web --port …`）、浏览器 daemon 或 `sleep` 持有任务而不结束时，宿主的
线程/PID 配额可能被占满：症状是 Chrome 报 `pthread_create: 资源暂时不可用 (11)` / `GLib-GIO ... task_pool != NULL`，
或 pytest 在 TestClient 启动处报 `RuntimeError: can't start new thread`（并非产品缺陷）。
排查顺序：先 `job_list`/`job_kill` 清理仍 running 的后台 job（用 `ps -eo pid,comm,args` 按端口确认没有残留 python 服务），
等数秒后用最小 TestClient 探针复验：

```bash
.venv/bin/python - <<'PY'
import os, tempfile
os.environ["PRIMER_DATA_DIR"] = tempfile.mkdtemp()
from fastapi.testclient import TestClient
from primer3.web.app import create_app
with TestClient(create_app()) as c:
    print(c.get("/api/v1/health").status_code)
PY
```

探针通过后再重跑门禁；不要把清理前的线程错误写成产品失败或已验证。

### agent-browser 浏览器验证 runbook（宿主线程受限时）

2026-10-18 的两次真实 B73 浏览器验证确认了以下可复现约束：

- **整个交互流程必须在同一次 Bash 调用内完成**：每次 Bash 调用是独立 PID namespace，agent-browser daemon 不跨调用存活；
  跨调用复用会连到陈旧 socket 并落到 `about:blank`。把 open/eval/click/screenshot 串在一条命令里。
- **少次长 eval，而不是多次短 eval**：每次调用都可能是一次 fork；宿主 `fork()`/`pthread_create()` 偶发 EAGAIN 时，
  频繁短 eval 会放大失败概率。给页面脚本 `AGENT_BROWSER_DEFAULT_TIMEOUT=600000` 之类的长超时。
- **结束显式 `close --all`**；后台服务用 job 管理并 kill，避免线程/PID 配额继续被占用。
- **`ab.sh` 的 `--args` 只接受一个 token**：不要拼多个 flag（例如 `--no-sandbox --single-process`），
  Chrome 会把后续 token 当额外 target URL，headless 直接报 `Multiple targets are not supported in headless mode` 并退出 13；
  需要多 flag 时用可执行包装脚本注入。
- **并发会话用 `--session` 隔离**：不同会话的同端口/同名浏览器会抢共享标签页；证据目录若已被另一并发写者占用，按
  AGENTS.md 不覆盖，另存带端口/运行标识的文件并在 README 交叉链接。
- **自定义下拉不是原生 `<select>`**：共享 `components/ui/select.jsx` 渲染为 `SearchableSelect`
  （`[role="combobox"]` 触发器 + `[role="option"]` 行），`select[aria-label=...]` 永远匹配不到；
  触发器常嵌在 `<label>` 内，合成 `.click()` 会冒泡到 label 导致菜单开了又关，需要可信点击（CDP/`ab.sh click`）。
  参考模板、坐标 seqid、注释类型筛选都适用这一条。
- **证据采集**：页面每步 `fetch` POST 到本地采集器落盘（如 `events.ndjson`），可避免 renderer 被杀后证据丢失；
  运行后要 kill 该采集器与服务。

已知会静默卡死的两个坑：模板下拉浮层未关闭时后续可信点击会被吞（CLI 报 Done 但状态没变）；
heredoc 终止符引号不配对会吞掉后续脚本。浏览器证据必须保留原始日志/截图，并注明 trusted/synthetic 事件来源。
