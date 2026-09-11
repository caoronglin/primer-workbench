# 仓库清理记录

本文件记录仓库卫生排查：删除不再使用的实现层与误跟踪产物、修正文档与实现不一致
之处，并说明 `.gitignore` 的当前策略。

## 1. 移除的可选 Rust 加速层

应用是纯 Python（FastAPI + Cython 绑定的 libprimer3）实现，Rust 只是历史上引入的
「可选加速」实验层。经确认：

- `primer3/_rust.py` 桥接模块**没有任何业务代码引用**，Rust 加速实际从未生效；
- `src-tauri/` 桌面壳没有 CI 构建任务，也不是发布载体（发布走 PyInstaller 便携包与 Docker）。

因此整层移除，避免「看起来接入、实际无调用者」的半成品长期存在：

- 删除 `crates/`（`primer-core` / `primer-py`）、`src-tauri/`、根 `Cargo.toml`、`Cargo.lock`；
- 删除桥接与守卫脚本 `primer3/_rust.py`、`scripts/check-rust-modules.py`、
  `scripts/build-tauri.sh`、`scripts/generate-icns.py`；
- 从 `.cnb.yml`、`.github/workflows/*`、`packaging/primer-backend.spec`、
  `scripts/build-portable*.sh`、`.gitignore` 中移除 Rust / Tauri 相关内容；
- 删除 Rust 专有文档 `docs/architecture/rust-core{,-remediation}.md`，
  并更新其余文档中对 Rust 层的描述。

图标等发布资产原本从 `src-tauri/icons/` 复制，现迁到 `packaging/icons/`
（`primer-workbench-1024.png` / `.ico` / `.icns`）作为唯一真源。

## 2. `generated-image.png`

- 根目录 43 KB PNG，由 v2.0.0 的发布提交带入，被 `.gitignore` 忽略却一直留在
  版本库里——典型的误跟踪产物。
- 唯一引用来自 `scripts/build-portable.sh` 的复制步骤，且带 `|| true` 容错。

**处理**：删除文件、`.gitignore` 中的对应规则，以及 `build-portable.sh` 的复制步骤。

## 3. `.gitignore` 调整

| 变更 | 原因 |
|---|---|
| 删除 `generated-image.png` | 文件已移除，规则不再有对象 |
| 删除 Rust / Tauri 相关规则 | `src-tauri/`、`crates/`、`/target/` 已随实现层移除 |

## 4. 未处理的项（有意保留）

排查中发现但**不做删除**的内容，避免误伤发布流程：

- **`primer3/web_assets/`**：构建产物目录，但被
  `verify-wheel.py` / `verify-sdist.py` / `MANIFEST.in` 当作发布输入，
  且流水线会用 `git diff --exit-code -- primer3/web_assets` 校验同步一致性。
  仍保持跟踪。
- **`tests/benchmark/genomes/synthetic_10kb.fa`**：`.gitignore` 用
  `*.fa` + `!tests/benchmark/genomes/...` 显式保留的基准数据。
- **`.gitignore` 中指向已删除文件的规则**：属于「防止回归」的护栏，保留。

## 5. 文档与实现的一致性

- `primer3/web/{__init__,settings}.py` 的默认监听地址为 `127.0.0.1`，
  与 README / `SECURITY.md` 声明的安全边界对齐。
