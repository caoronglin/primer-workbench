# Development Guide

## Prerequisites

- Python 3.14+ (3.14 is the CI release target)
- Node.js 20+ and npm
- C compiler (gcc/clang) if building C extensions from source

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
npm install
npm run dev
```

The Vite dev server runs at http://127.0.0.1:5173 and proxies `/api` requests to port 8000 automatically.

## Running Both Simultaneously

Run backend in one terminal, frontend dev server in another:

```bash
# Terminal 1
python -m primer3.web --reload --no-browser

# Terminal 2
cd frontend && npm run dev
```

Open http://127.0.0.1:5173 for hot-reloaded frontend dev.

## Testing

```bash
# Python tests
python -m pytest tests/ -v

# Frontend tests
cd frontend && npm run test:run

# Frontend type checking/lint
cd frontend && npm run lint
```

### Native extension build

For a clean ABI build (CI and desktop packaging), remove stale shared objects
and run `python setup.py build_ext --inplace` before importing or testing.
The supported release gate is `python -m pytest tests/ -q`; archived legacy API
contract tests are intentionally excluded by the project pytest marker.

## Building Frontend Assets

```bash
cd frontend
npm ci
npm run build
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
