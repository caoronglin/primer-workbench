# CI/CD operations

## Workflow boundaries

| Event | Workflow | Required outcome | Published result |
|---|---|---|---|
| Pull request targeting `main` | `Quality baseline` | `backend`, `frontend`, `wheel`, and aggregate `PR quality gate` pass | None |
| Push to `main` after merge | `Quality baseline` + `Portable packages` | Quality gate and three native portable builds pass | Build verification only; no long-lived candidate artifacts |
| Push tag matching `v*` | `Portable packages` | Verification gate and all native BLAST-supported packages pass | One GitHub Release with all archives and `.sha256` files |
| Manual dispatch | `Portable packages` | Verification gate and selected-ref packages pass | Downloadable Actions artifacts only; no Release mutation |

## Portable package matrix

| Artifact | Runner | Build entry point |
|---|---|---|
| `primer-workbench-linux-x86_64.tar.gz` | `ubuntu-22.04` | `scripts/build-portable.sh` |
| `primer-workbench-windows-x86_64.zip` | `windows-2022` | MSYS2 builds Primer3 `.exe` companions; `scripts/build-portable-win.bat` builds MSVC `.pyd` modules and PyInstaller carrier |
| `primer-workbench-macos-x86_64.tar.gz` | `macos-15-intel` | `scripts/build-portable-macos.sh` (prepares `bin/blast/`) |

Each carrier first validates or downloads its host-platform BLAST+ archive into `bin/blast/`, is built on its target platform, readiness-smoked through
`/api/v1/ready`, and accompanied by a SHA-256 file. Tag jobs upload their two
verified files directly to the draft GitHub Release; the final release job checks
for all six assets before publishing. Manual dispatches retain the optional
Actions-artifact upload path for candidate inspection.

## Maintainer controls

- Keep **PR quality gate** as the stable branch-protection check for `main`.
- Do not grant write permissions to PR workflows. The package release job alone
  receives `contents: write`, and only for a `push` of a `v*` tag.
- Use an annotated semantic-version tag only after candidate artifacts and PR
  checks have passed.
- Treat generated workflow artifacts as candidates; distribute only artifacts
  attached to the matching GitHub Release with its checksum file.

## CNB pipeline (`.cnb.yml`)

The same gates run on CNB (Cloud Native Build), configured in `.cnb.yml`.
It replaces the two GitHub Actions workflows one-for-one and removes the
Artifacts-storage indirection.

| GitHub Actions | CNB pipeline | Notes |
|---|---|---|
| `quality-baseline.yml` / pull_request | `main.pull_request` → `quality-gate` | First failing stage aborts the pipeline, so `pr-gate` becomes implicit |
| `quality-baseline.yml` / push to `main` | `main.push` → `main-verify` | Backend + frontend gates |
| `build-desktop.yml` / `verify` | `main.push` → `main-verify` | Same gate, no separate `needs` graph |
| `build-desktop.yml` / `package` | `main.push` → `main-package-linux` | Linux portable carrier on `main` |
| `build-desktop.yml` / `prepare_release` + `release` | `$` → `tag_push` → `release-linux` | `git:release` creates the Release, `cnbcool/attachments` uploads assets |
| `workflow_dispatch` | `web_trigger` + `.cnb/web_trigger.yml` | "打包便携包" button with a platform selector |
| dev container button | `$` → `vscode` → `云原生开发（仅预览）` | Only-preview cloud dev; opens the workbench preview directly instead of a WebIDE |

Artifact mapping:

- **Candidate builds** (push to `main`) upload the archive and its `.sha256` as
  *commit attachments* instead of Actions artifacts. Each Linux package job first
  re-verifies the archive and checksum and asserts the bundled BLAST+ archive is
  present before uploading.
- **Tag releases** upload the same files as *Release attachments* on the CNB
  Release created by `git:release`.
- **Python distributions** (`*.whl`, `*.tar.gz`) are published to the CNB PyPI
  artifact repository on tag push.

### Cloud dev (`.cnb.yml` `$: vscode:`)

The repository's "云原生开发" button is wired to an **only-preview** pipeline so
clicking it lands on the running workbench rather than an editor:

- `services: [{ name: vscode, options: { onlyPreview: true, launch: ... } }]` is
  **required** — without the `vscode` service the event has no effect and the
  button silently falls back to the platform default (a WebIDE), which is how the
  cloud-dev configuration was lost in an earlier merge.
- `stages` runs `scripts/cloud-dev-setup.sh` (system packages, Python deps,
  `libprimer3`, Cython extensions, frontend bundle) before the preview opens.
- The pipeline declares `docker.image: python:3.14-slim`. CNB only syncs the
  `stages` workspace (which carries `.venv`) to the container that carries
  `launch` for **Docker jobs**, so without an explicit `docker` block the two
  run in different containers — the exact mismatch behind the
  `externally-managed-environment` incident below.
- `launch` runs `scripts/cloud-dev-launch.sh`, which hands over to
  `scripts/cloud-dev-start.sh`: it binds the backend to `0.0.0.0:8686` (the
  platform proxy cannot reach a loopback-only bind), waits for `/api/v1/ready`,
  prints the access hints and exits while leaving the server in the background.
- `failStages` runs `scripts/cloud-dev-diagnose.sh` so a failed `stages` leaves
  an actionable diagnosis instead of a bare exit code.
- Only-preview is a beta capability and **does not support proxying**:
  `CNB_VSCODE_PROXY_URI` is not set in this mode, so the platform opens the
  preview page itself once it sees port `8686` listening.

`tests/test_packaging.py` asserts the `$: vscode:` event, the `vscode` service,
`onlyPreview`, and the `8686`-bound launch script, so this configuration cannot
disappear again unnoticed.

#### 为什么 launch 脚本必须「可失败之外还留后路」

`options.launch` 在 **Prepare 阶段**就执行——比 `stages` 更早。因此
`scripts/cloud-dev-start.sh` 一旦以非 0 退出，整条流水线立即报
`Preview launch script execution failed`，**`stages` 会被整体跳过**，
连「准备开发环境」都来不及跑。

2026-09-11 的构建 `cnb-74o-1k28dipun-001` 就是这样一个事故：运行时依赖
（`uvicorn`）没有真正装进容器，`python3 -m uvicorn` 只打了一行
`No module named uvicorn` 就退出，平台侧只看到返回码 1。

第二次事故（同日，构建 `cnb-hv7-1k28e092r-001`）说明「就地补装」这条路同样不成立：

```
==> uvicorn 不可用（依赖未安装或已损坏），尝试就地安装运行时依赖
error: externally-managed-environment
╰─> This Python installation is managed by uv and should not be modified.
==> [WARN] 从 requirements.txt 安装失败，退化为安装最小依赖集
error: externally-managed-environment
==> 启动失败：后端依赖不可用，请先执行 bash scripts/cloud-dev-setup.sh
```

平台托管解释器由 **uv** 管理并带 `EXTERNALLY-MANAGED` 标记（PEP 668），
`pip install` 一律以非 0 退出；launch 又运行在平台自己的容器里，
看不到 stages 装的站点包。因此现在的约定是：

1. **同一个解释器原则** —— 依赖只装进 workspace 的 `.venv`；
2. **解释器实体化** —— stages 里把 `.venv/bin` 的解释器复制成
   `.venv/bin/python-venv`（平台会解引用并改写 `python` / `python3` 软链，
   只有实体文件不会被改写），路径记录在 `.venv/cloud-dev-python`；
3. **禁止 `--break-system-packages`** —— 那只是把 PEP 668 的保护关掉，
   并不能解决「容器错配」。

| 脚本 | 职责 | 失败行为 |
|---|---|---|
| `scripts/cloud-dev-env.sh` | 解释器选择 / `.venv` 修复（被其它脚本 source） | 找不到可用解释器时返回非 0 |
| `scripts/cloud-dev-setup.sh` | 装系统包 / 建 `.venv` / 装依赖 / 原生扩展 / 前端产物 | 硬依赖（uvicorn、fastapi、pydantic）缺失时 **显式报错**；前端产物失败只告警 |
| `scripts/cloud-dev-launch.sh` | `options.launch` 入口 | 交给 `cloud-dev-start.sh` |
| `scripts/cloud-dev-start.sh` | 激活 `.venv`、启动服务并等待 8686 就绪 | 依赖缺失或后端早退时打印日志 + 可操作提示后非 0 退出 |
| `scripts/cloud-dev-diagnose.sh` | `failStages` 诊断（零依赖，只用 shell 内建 + coreutils） | 永远 `exit 0`，只负责把话说清楚 |

`tests/test_packaging.py` 额外钉死：云原生开发段落必须声明 `docker.image`、
依赖必须装进 workspace 的 `.venv`、launch 必须使用实体化的解释器副本
（`python-venv`）、任何脚本都不许出现 `--break-system-packages`、
以及 `failStages` 必须挂诊断脚本。测试套件 `import` 的第三方模块（如
`yaml`）也必须出现在 `[dev]` 或运行时依赖声明里。

### Deviations to be aware of

- CNB pipelines run inside Linux containers, so the Windows and macOS portable
  carriers are not part of the default pipeline. Build them on a self-hosted
  runner (`runner: { namespace: group, tags: <label> }`) or continue to use the
  GitHub workflows for those two targets.
- `Bowtie 1.3.1` is installed by `scripts/prepare_bowtie.sh`, which downloads the
  upstream release bundle into `/opt/bowtie1` and exports
  `PRIMER_BOWTIE_BIN` / `PRIMER_BOWTIE_BUILD`. This keeps the B1 benchmark's
  `required_ci_source` contract (`configured`) identical to the pinned bioconda
  environment used by GitHub Actions. Relying on the distribution package would
  resolve as `system` and fail the gate, and could silently drift off 1.3.1.
- The PyPI publish step needs no extra secrets: CNB injects
  `TWINE_USERNAME` / `TWINE_PASSWORD` for the build, and the repository URL is
  derived from `CNB_GROUP_SLUG_LOWERCASE`
  (`https://pypi.cnb.cool/<group>/primer/-/packages/simple`). The `primer` PyPI
  registry is created on first push, as long as the build user has developer
  rights in the organization.

### Maintainer controls on CNB

- Keep `quality-gate` as the required status check for `main` protection rules.
- Release credentials stay on `tag_push` only; PR pipelines never receive the
  write-capable token.
- Verify the `.cnb.yml` and `.cnb/web_trigger.yml` files with the platform
  validator before merging changes to them.
