# 仓库清理记录

本文件记录一次仓库卫生排查：删除无关产物、修正文档与实现不一致之处，并说明
`.gitignore` 的当前策略。

## 1. 移除的文件

### `generated-image.png`

- 根目录 43 KB PNG，由 v2.0.0 的发布提交带入。
- 它被 `.gitignore` **忽略**（`generated-image.png`），却因为“先提交、后加规则”
  一直留在版本库里——典型的误跟踪产物。
- 唯一引用来自 `scripts/build-portable.sh`：

  ```bash
  cp generated-image.png "$PORT/generated-image.png" 2>/dev/null || true
  ```

  即复制进便携包，且带 `|| true` 容错，缺失不影响构建。

**处理**：删除文件与 `.gitignore` 中对应的忽略规则，并移除 `build-portable.sh`
里的复制步骤。

## 2. `.gitignore` 调整

| 变更 | 原因 |
|---|---|
| 删除 `generated-image.png` | 文件已移除，规则不再有对象 |
| 新增 `/target/` | cargo 在 workspace 根写 `target/`，此前只有 `crates/**/target/` 与 `src-tauri/target/` |

## 3. 未处理的项（有意保留）

排查中发现但**不做删除**的内容，避免误伤发布流程：

- **`primer3/web_assets/`**：构建产物目录，但被
  `verify-wheel.py` / `verify-sdist.py` / `MANIFEST.in` 当作发布输入，
  且流水线会用 `git diff --exit-code -- primer3/web_assets` 校验同步一致性。
  仍保持跟踪。
- **`tests/benchmark/genomes/synthetic_10kb.fa`**：`.gitignore` 用
  `*.fa` + `!tests/benchmark/genomes/...` 显式保留的基准数据。
- **`.gitignore` 中指向已删除文件的规则**（如 `/primer3/web_legacy.py`、
  `/crates/primer-tauri/`）：属于“防止回归”的护栏，保留。

## 4. 文档与实现的一致性

- `primer3/web/{__init__,settings}.py` 的默认监听地址改为 `127.0.0.1`，
  与 README / `SECURITY.md` 长期声明的安全边界对齐
  （详见 [`architecture/rust-core-remediation.md`](architecture/rust-core-remediation.md) 第 2 节）。
- 新增 [`architecture/rust-core.md`](architecture/rust-core.md) 与
  [`architecture/rust-core-remediation.md`](architecture/rust-core-remediation.md)，
  见 [`architecture/overview.md`](architecture/overview.md) 的文档索引。
