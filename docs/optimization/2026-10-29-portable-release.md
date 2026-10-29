# 优化版核查、双远端确认与便携版复验交付

> 日期：2026-10-29
> 状态：Linux x86_64 便携包复验通过并交付；双远端 `main` 一致（均为 `fd016b0`）；Windows x64 仍被 GitHub 账户计费外部阻塞
> 基线提交：`fd016b0`（= CNB/GitHub `main`），开始时工作树干净

## 目标平台（发布前确认）

用户批准的平台是 **Windows x64 + Linux x64**。本轮确认结果：

| 目标平台 | 交付物 | 状态 | 依据 |
|---|---|---|---|
| Linux x86_64 | `dist/portable/primer-workbench-linux-x86_64-20261024.tar.gz` | **已交付并复验** | 本轮 10/10 冻结冒烟 + 独立解压启动 + 完整性逐字节匹配 |
| Windows x64 | 便携 ZIP + `.sha256` | **未交付（外部阻塞）** | 本轮新派发 run 40899242441 仍因账户计费未启动 runner，artifacts=0 |
| macOS x86_64 | 非本轮批准目标 | 未交付 | 仅 `.cnb.yml`/workflow 中声明，未构建 |

CNB 官方节点均为 Linux 容器（`.cnb.yml` 第 8 行明示），Windows/macOS 只由 GitHub Actions `windows-2022` / `macos-15-intel` 承担，因此 Windows 无 CNB 兜底路径。

## 优化版运行与核查（本轮实跑）

以当前源码（`fd016b0`）启动，命令与监听：

```
cd /mnt/data02/T25ronglin/code/primer
export no_proxy="localhost,127.0.0.1,::1"; export NO_PROXY="localhost,127.0.0.1,::1"
./.venv/bin/python -m primer3.web --host 0.0.0.0 --port 8000 --no-browser
```

- 监听 `0.0.0.0:8000`（PID 4072664），访问地址 **http://10.133.20.92:8000/**（回环与网口地址均实测 200）。
- 该进程由本会话持有的常驻终端托管；早先由子代理用 `setsid nohup` 起的进程在其会话回收时被 SIGTERM 优雅关闭（见 server.log），故改为常驻终端托管，避免再次随会话结束而退出。
- 宿主设置了 `HTTP_PROXY/http_proxy`，会把 `127.0.0.1`/`localhost` 请求也送进代理；客户端须用 `--noproxy '*'` 或 `trust_env=False`，服务端须导出 `no_proxy`。这是环境事实，不是应用缺陷。

真实 HTTP 核查 8 项全部通过（载荷逐字复用 `scripts/smoke-portable.py`）：

| # | 检查 | 结果 | 证据 |
|---|---|---|---|
| 1 | `GET /api/v1/health` | 200 | `{"status":"ok","service":"primer-web"}` |
| 2 | `GET /api/v1/ready` | 200 | `status=ready`，4 项检查全 true，engine `BindingsRunner` |
| 3 | `GET /` 与 7 个 JS/CSS + 图标 | 200 | 1907 B HTML，引用资源全部 200，无 404 |
| 4 | `POST /api/v1/design` | 200 | `pair_count=2`，左 Tm 60.0499/GC 55.0、右 Tm 59.9091/GC 52.38、产物 161 bp，含 `left_thermo`/`right_thermo`/`pair_thermo.heterodimer` |
| 5 | `POST /api/v1/cloning/digest`（EcoRI） | 200 | `cut_count=1`，`fragments=[5, 9]`，切点 5 |
| 6 | `POST /api/v1/synthesis/optimize`（MKT, seed 7） | 200 | `optimized_protein='MKT*'`、`optimized_dna=ATGAAAACCTAA`（12 nt）、默认终止密码子 TAA 不变、`codon_table_sha256=5086d4fd…` |
| 7 | multipart FASTA 上传 → 索引 → 区域序列 | 200 | `indexed=True`，区域序列 `CCAAAATCAAG` 与 `SEQ[14:25]` 一致 |
| 8 | 原生 companion 工具 | 通过 | primer3_core `libprimer3 release 2.6.1`、ntdpal `score=20.00`、ntthal、oligotm、amplicon3_core、long_seq_tm_test 全部 rc=0；BLAST+ `makeblastdb`/`blastn` rc=0 并命中 |

第 6 项是首轮打包失败点（缺 `dnachisel` `complements.csv` 导致 HTTP 500）的回归确认，本轮未复现。

## 便携包复验（本轮实测，非引用旧结论）

交付物：`dist/portable/primer-workbench-linux-x86_64-20261024.tar.gz`

- **完整性**：大小 **408304823 B**；重算 SHA-256 = `dd4025548c69477092920550b7e0f9f13b7678d68800cc8798f4225a34d003ae`；侧车 `sha256sum -c` → `OK`，exit 0，逐字节匹配。
- **产物与当前代码的关系**：`packaging_commit=e5cb9d4`，`git diff --name-only e5cb9d4..HEAD -- primer3 packaging scripts frontend tests` **为空** —— 即 `fd016b0` 相对打包提交只增文档，产物对应当前优化版的代码内容。因此本轮**不重建**（重建只会得到功能相同、摘要不同的新归档并需重新全量复验）。
- **冻结冒烟**：`./.venv/bin/python scripts/smoke-portable.py --archive <archive> --output <json>` → `status=passed`，exit 0，**10/10 通过**（frozen_help、ready_health_native_bindings、embedded_web_assets、nonempty_design_and_thermo、biopython_cloning、synthesis_csv_tables_and_translation、xlsx_export、multipart_upload_index_region、six_native_companions_load、bundled_blast_offline_index_and_search）；二次重跑同样 passed。宿主代理未干扰该结论（harness 自身使用 `ProxyHandler({})`，首次运行即通过，未做清代理重跑掩盖）。
- **独立解压直启**：解压到全新空目录（537 MB / 719 项），以消毒环境（清 `PYTHONPATH/PYTHONHOME/VIRTUAL_ENV/LD_LIBRARY_PATH`、PATH 仅 `/usr/bin:/bin`）、独立数据目录启动 `primer-workbench`：`/api/v1/health` 200、`/api/v1/ready` 200、`POST /api/v1/design` 200 且 `pair_count=3`、`POST /api/v1/synthesis/optimize` 200 且 `MKT*`/`ATGAAAACCTAA`。
- **自包含性**：`/proc/<pid>/maps` 对仓库 `.venv` 与 miniforge **0 命中**，全部映射 `.so` 来自包内 `_internal`；宿主 conda 环境本身没有 `python_codon_tables`/`dnachisel`/`Bio`/`primer3`，证明这些依赖来自包内而非宿主。
- **运行依赖清单**：Python 3.14.9 运行时（`libpython3.14.so.1.0` + 54 个 cp314 扩展 + PyInstaller PYZ 1708 模块）；primer_web 3.9.0、Biopython 1.88、numpy 2.5.4、pandas、pydantic 2.14.1、click、tqdm、websockets、httptools、uvloop、watchfiles、PyYAML、dateutil、opentelemetry-api；Primer3 **2.6.1** 原生模块（`p3helpers`/`thermoanalysis`）+ 6 个 companion 可执行文件 + `primer3_config/`；编译后前端 43 个文件 / 14 MB；**BLAST+ 2.17.0** 归档；DnaChisel 数据文件；python_codon_tables 9 张表。
- **两个曾致 500 的资源为“载荷必需”（负控证明）**：在**硬链接克隆**上把 `complements.csv` 改名 → `POST /api/v1/synthesis/optimize` 返回 **HTTP 500**（`FileNotFoundError …/dnachisel/biotools/data/complements.csv`），还原 → 200；移除 `e_coli_316407.csv` → **HTTP 422** `Codon table 'e_coli' is unavailable`，还原 → 正常。交付物本体全程未被改动，复验后摘要不变。
- **未包含、因此不宣称离线齐全**：bowtie / bowtie2 / bowtie-build、samtools、seqkit（包内各 0 文件；`tools-manifest.json` 中亦标为 `optional: true`）。

## 双远端确认与推送

发布前确认的远端与分支（唯一目标，未新建/改写任何 tag，未删除任何远端 ref，未使用 `--force`）：

| 远端 | URL | 分支 | 远端 SHA | 本轮推送 |
|---|---|---|---|---|
| `cnb` | `https://cnb.cool/crl-code/primer` | `main` | `fd016b0b25ecdfe691bc2ae3c21de5e015d77432` | 无需推送，`Everything up-to-date` |
| `origin` | `https://github.com/caoronglin/primer-workbench.git` | `main` | `fd016b0b25ecdfe691bc2ae3c21de5e015d77432` | 无需推送，`Everything up-to-date` |

> 远端 SHA 一律取自 `git ls-remote` 实读结果，非本地跟踪引用推断。

**GitHub 之前连不上的真实原因（本轮定位）**：本机 DNS 把 `github.com` 解析到 `20.205.243.166`，该边缘 IP 的 443 端口从本机被丢弃（SYN 无应答，`curl` rc=124）；`api.github.com`（`20.205.243.168`）443 可直连 200；`github.com` 换 `140.82.121.4` 443 返回 200 且证书 `CN=github.com`（Sectigo DV，校验 OK）。本机代理 `127.0.0.1:10808`（xray）对 `github.com` 返回 CONNECT 200 但隧道内 TLS 停滞，只服务 cnb.cool / gitee / aliyun 等境内目标。`GIT_SSL_NO_VERIFY`、`http.sslVerify=false`、`http.version=HTTP/1.1` 均为同一报错 `error:0A000126 unexpected eof`，说明是**传输层黑洞，不是证书或 git 配置问题**。可用路径（仅命令行、未持久化、未改宿主配置）：

```bash
env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy -u ALL_PROXY -u all_proxy \
  git -c http.proxy= -c http.https://github.com.proxy= \
      -c http.curloptResolve=github.com:443:140.82.121.4 ls-remote origin main
```

## Windows x64：本轮仍外部阻塞

本轮对 `main`（`fd016b0`）**只派发一次**（间隔 5 天后的单次复核，不重复重试同一外部失败）：

- run **40899242441**（workflow_dispatch，`head_sha=fd016b0`）→ `conclusion=failure`；门禁 job `Portable release gate`（123536699241）耗时 **1 s**、**无 runner**、无 step；`Prepare draft GitHub Release`、`Portable ${{ matrix.label }}`、`Publish GitHub Release` 全部 `skipped`；artifacts `total_count=0`。
- 原始注解（与 2026-10-24 三个 run 完全一致）：
  `The job was not started because recent account payments have failed or your spending limit needs to be increased. Please check the 'Billing & plans' section in your settings`
- `/actions/jobs/<id>/logs` → HTTP 404 `BlobNotFound`（job 从未启动，无日志可读）。
- 本工作流最后一次成功为 run 37923061100（2026-10-09，sha `d68bf245`）；此后每一条 run 都失败。

**结论：Windows x64 目前不可交付**，阻塞点在账户计费/额度，而非仓库脚本或打包逻辑。未改额度、未改账单、未用旧版本二进制顶替、未宣称 CI 构建完成。解除条件：账户所有者恢复 Actions 额度后 dispatch 当前 `main`，或提供真实 Windows x64 构建环境。

## CNB 远端流水线为红（本轮首次取得实证）

此前记录只核验了“推送已落地”，本轮通过 CNB OpenAPI（`GET /-/git/commit-statuses/<sha>`，只读）取得状态：

- `fd016b0`：`cnb/push/pipeline-1(main-verify)` = **error**（`error [2m 9s]`）、`cnb/push/pipeline-2(main-package-linux)` = **error**（`error [2m 7s]`）。
- `e5cb9d4`：同样两条 `error`（3m 21s / 2m 5s）。
- 更早的 main 提交（如 `d4979ad`、`059ee46`）**没有**任何状态记录。
- `GET /-/git/commit-assets/fd016b0…` → `[]`：本次提交**没有**候选包附件。

即：**推送落地属实，但 CNB 远端门禁是红的，且没有产出 Linux 候选包附件**。

本轮推送 `12fd073` 后流水线再次触发并以同样方式失败，**三次连续推送结果一致**：

| 提交 | main-verify | main-package-linux | commit 附件 |
|---|---|---|---|
| `e5cb9d4` | error [3m 21s] | error [2m 5s] | 无 |
| `fd016b0` | error [2m 9s] | error [2m 7s] | 无 |
| `12fd073`（本轮） | error [2m 8s] | error [2m 18s] | 无 |

失败**可稳定复现**，不是偶发抖动。

失败根因**本轮未能读出**：阶段日志接口返回 `HTTP 403 errcode 10023 Missing required scopes: repo-cnb-trigger:r`（构建历史需 `repo-cnb-history:r`），当前 token 作用域不足；本机亦无 docker/podman 可复现容器内行为。**未擅自扩大 token 作用域**（属账户权限决定）。可观察证据指向：两个流水线都以共享的「工具链」stage（`.install-toolchain-script`，`apt-get` + Node 22.23.3 + `npm i -g pnpm@12.14.0` + `pip install`）开头，且失败耗时几乎相同（约 2 分钟），与「早期工具链/网络步骤失败」相符——但这只是**假设**，不是已证实的根因。后续动作：授予上述两个只读 scope 后重跑一次流水线读阶段日志。

## 本轮门禁

- `./.venv/bin/python -m pytest tests/test_packaging.py tests/test_portable_smoke.py -q` → **27 passed**，exit 0（打包相关回归）。
- 后端全量、前端全量、lint、build、预算等门禁**本轮未重跑**：相对 2026-10-24 已验证的 `1955 passed` / `638 tests`，`fd016b0` 只增文档（`git diff --stat e5cb9d4..fd016b0` = 3 个 .md 文件，+15/−9），沿用既有结论不冒称本轮实跑。
- 工作树在提交前保持干净；未改任何业务代码、科学判据、前端资源或打包脚本。

## 交付物与校验信息

| 项 | 值 |
|---|---|
| 产物 | `dist/portable/primer-workbench-linux-x86_64-20261024.tar.gz` |
| 大小 | `408304823` 字节 |
| SHA-256 | `dd4025548c69477092920550b7e0f9f13b7678d68800cc8798f4225a34d003ae` |
| 侧车校验 | `dist/portable/primer-workbench-linux-x86_64-20261024.tar.gz.sha256`（`sha256sum -c` → OK） |
| 构建清单 | `dist/portable/primer-workbench-linux-x86_64-20261024.manifest.json` |
| 平台 | Linux x86_64，构建宿主 glibc **2.43** / Python **3.14.9**（仅声明当前宿主兼容，**不承诺** Ubuntu 22.04 等更老发行版） |
| 打包提交 | `e5cb9d4`（与当前 `main` 的差异仅文档） |
| 复验 | 2026-10-29，冻结冒烟 10/10 + 独立解压直启通过 |

同目录下的**无后缀**归档（`primer-workbench-linux-x86_64.tar.gz`，`765f1a5c…`，400282110 B）是首轮失败构建，**不是交付物**，请勿分发。

## 仍未交付 / 未验证

- **Windows x64 便携包**：账户计费外部阻塞，未交付。
- **macOS x86_64 便携包**：本轮未构建。
- **更老 Linux 发行版兼容性**：未验证（glibc 取自宿主，包内虽自带 libstdc++/libgcc_s/libz/libicu/libssl）。
- **联网路径**（在线 NCBI、依赖 Bowtie 的功能）：未验证，只测了随包离线 BLAST+。
- **CNB 远端流水线失败根因**：因 token scope 不足不可读；CNB 门禁当前为红。
- **GitHub Actions 产物**：本轮 artifacts 为 0，无 Windows/Ubuntu 22.04 官方基线包。
