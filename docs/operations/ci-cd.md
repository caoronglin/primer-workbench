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
- `launch` runs `scripts/cloud-dev-start.sh`, which binds the backend to
  `0.0.0.0:8686` (the platform proxy cannot reach a loopback-only bind), waits for
  `/api/v1/ready`, prints the access hints and exits while leaving the server in
  the background.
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

因此两个脚本都按「先自检、再自愈、失败可诊断」实现：

| 脚本 | 职责 | 失败行为 |
|---|---|---|
| `scripts/cloud-dev-setup.sh` | 装系统包 / Python 依赖 / 原生扩展 / 前端产物 | 硬依赖（uvicorn、fastapi、pydantic）缺失时 **显式报错**；前端产物失败只告警 |
| `scripts/cloud-dev-start.sh` | Prepare 阶段的 launch | 启动前自检 `import uvicorn`，缺失时按 `requirements.txt` 就地补装；失败时打印后端日志与修复提示 |

`tests/test_packaging.py` 额外钉死：start 脚本包含依赖自检与诊断输出、
setup 脚本断言 `uvicorn` 可导入、且测试套件 `import` 的第三方模块（如
`yaml`）必须出现在 `[dev]` 或运行时依赖声明里——后者正是本次依赖缺失的
同类根因。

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
