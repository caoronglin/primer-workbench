# 第二轮 Batch C：运维与部署加固验证记录

> 日期：2026-09-17
> 状态：已实施；自动化门禁通过，容器与真实代理环境未验证
> 基线提交：`e5e0123` + Batch A/B 未提交改动；本次修改尚未提交
> 对应问题：plan.md P2-4（缓存无回收）、P2-5（目录权限）、P3-1（Cookie Secure）、P3-5（日志级别）；并落地 §4.2/§4.3 的 Compose/Docker 加固

## 1. 修改内容

| 文件 | 变更 |
|---|---|
| `primer3/web/maintenance.py`（新增） | `prune_directory_cache()`、`prune_all_window_caches()`、`run_maintenance()`；按 mtime 保留最新 N 个目录，`limit<=0` 关闭；文件不删；缺目录不报错 |
| `primer3/web/settings.py` | 新增 `log_level`（校验并大写归一）、`cleanup_interval_seconds`、`bowtie_window_cache_limit`；`ensure_dirs()` 新建目录为 0700，已存在目录不改权限 |
| `primer3/web/app.py` | lifespan 启动时执行一次清理并创建周期性清理任务（可取消）；`setup_logging` 使用配置级别；job owner cookie 按 `request.url.scheme` 决定 `Secure` |
| `primer3/web/logging.py` | 新增 `resolve_log_level()`；`setup_logging(force=True)` 使级别变更生效 |
| `primer3/web/services/bowtie_service.py` | 写入窗口缓存后按上限剪枝，避免两次周期清理之间无限增长 |
| `docker-compose.yml` | `init`、`read_only` + `tmpfs /tmp`、`no-new-privileges`、`cap_drop: ALL`、`pids_limit`、`stop_grace_period`、CPU/内存上限；新增 io/external 车道、Bowtie 建索引线程与两个清理开关的环境变量 |
| `Dockerfile` | CMD 增加 `--proxy-headers --forwarded-allow-ips 127.0.0.1 --limit-concurrency 128`；容器端口仍固定 8000 |
| `README.md`、`.env.example` | 记录三个新配置项 |
| `docs/operations/capacity-and-runtime.md`（新增） | 单进程约束、三类并发上限、thermo 全局锁、磁盘/内存预算、资源经验值 |
| `tests/test_maintenance.py`（新增，17 项） | 剪枝语义、清理扫描、幂等、目录权限 0700、已存在目录不重设、HTTPS/HTTP Cookie、日志级别与两个新配置的校验 |
| `tests/test_deployment_hardening.py`（新增，5 项） | Compose 加固键、回环端口映射、worker/保留量、健康检查端点、Dockerfile CMD 代理与并发参数 |

决策取值（此前向项目所有者确认）：清理间隔 `3600s`，窗口缓存上限 `64 / 基因组`，两者均可配置且 `0` 表示关闭对应行为（周期清理关闭后启动仍清理一次）。

## 2. 验证命令与退出码

工作目录为仓库根目录；Python 3.14.6 / Node v26.8.1。

| 命令 | exit | 结果 |
|---|---:|---|
| `.venv/bin/python -m pytest tests/test_maintenance.py tests/test_deployment_hardening.py -q` | 0 | 22 passed |
| `.venv/bin/python -m pytest tests/ -q` | 0 | 576 passed，3 skipped，1 warning，60.14s |
| `.venv/bin/python -m ruff check primer3 tests` | 0 | All checks passed |
| `.venv/bin/python scripts/check-version-sync.py` | 0 | 版本一致（含 Dockerfile LABEL 与 compose image） |
| `cd frontend && npm run lint && npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true && npm run build` | 0 | 26 files / 161 tests passed；构建 2.07s |
| `node scripts/sync-web-assets.mjs && git diff --exit-code -- primer3/web_assets` | 0 | 无差异 |

3 个 skip 与前两批相同（两项 B1 需要 Bowtie，一项需要 samtools）。

## 3. 未验证（不得写成通过）

- **Docker 与容器 smoke**：本环境没有 `docker` 命令，`docker compose config` 与 `read_only`/`tmpfs` 组合、`--limit-concurrency` 实际行为均未执行。`tests/test_deployment_hardening.py` 只校验文件内容，不能替代容器启动。
- **真实 TLS 反向代理**：`--proxy-headers` 与 `Secure` cookie 的组合未在代理后验证；HTTP 本地路径的行为由 TestClient 覆盖。
- **周期清理的长期行为**：未在长驻进程中观察多轮清理；测试通过直接调用 `run_maintenance()` 与 `prune_directory_cache()` 验证语义，并用 mtime 构造过期条目。
- **并发压测**：仍未做（429/413/SSE 慢消费者），容量文档中的数字是配置与框架语义，不是实测吞吐。
- **P3-3（同步端点并发）**：本轮只写入容量文档，未加应用级信号量；40 并发的 anyio 默认值未改变。

## 4. 回滚与后续

回滚单位：`maintenance.py` 与 lifespan 任务、settings 三项与目录权限、cookie/日志级别、bowtie 剪枝、compose 与 Dockerfile、三个新文档与两个新测试文件。前端未改动。

未实施：Batch D（indel/gapped 决策、B2 公开数据集、hg38 内存门禁）。
