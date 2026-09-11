# Rust 加速层：状态、契约与缺陷修复记录

日期：2026-09-11。状态：**primer-core 已接入编译与测试，桥接层已接入首个真实调用点**。

本文说明 `crates/` 原生加速层的现状、两个实现（Rust / Python）必须共同遵守的契约，
以及本次修复的问题清单与验证方式。历史方案文档（`full-stack-accuracy-plan.md`、
`implementation-plan.md`、`remaining-gaps.md`）中的 Rust 相关描述已过时，以本文为准。

---

## 1. 现状一览

| 组件 | 状态 |
|---|---|
| `crates/primer-core` | 5 个模块全部声明并编译，45 个单元测试（含 `--all-features` 46 个） |
| `crates/primer-py` | PyO3 绑定，暴露 10 个函数；构建通过 |
| `primer3/_rust.py` | Rust/Python 双实现桥接，77 个契约测试 |
| 真实调用点 | 1 处：`methylation_service.predict_cpg_islands` 的滑动 GC 预筛 |
| `gpu` 特性 | **仍为 CPU 桩**，开启只增加 wgpu 依赖，无加速。勿在发布构建开启 |

### 1.1 调用链

```
primer3/web/services/methylation_service.py
    _sliding_gc_percent(...)          # CpG 岛扫描的 O(n) 预筛
        └─ primer3/_rust.py :: gc_sliding
              ├─ primer_py.py_gc_sliding   （已安装原生 wheel 时）
              └─ _py_gc_sliding            （回退，CI 默认路径）
                    └─ 契约由 crates/primer-core/src/lib.rs :: gc_sliding 定义
```

**CI 走的是回退路径**：本仓库任何流水线都不构建 `primer-py`（需要 maturin 与
Rust 工具链）。因此 Rust 路径在 CI 中不执行，回退路径才是被测试覆盖的那条。
两者的行为一致性靠两边的测试共同锁定：

- `crates/primer-core/src/*.rs` 的 `#[cfg(test)]`：定义契约；
- `tests/test_rust_bridge.py`：验证回退路径满足同一契约，并与朴素实现交叉比对。

---

## 2. 契约（两个实现必须一致）

以下行为不是"实现细节"，而是跨语言接口的约定。任何一侧改动都必须同步另一侧。

### 2.1 `reverse_complement`

- 输出**统一大写**；
- 覆盖完整 IUPAC：`A↔T`、`C↔G`、`R↔Y`、`K↔M`、`B↔V`、`D↔H`，`N→N`；
- **`S`(C/G) 与 `W`(A/T) 是自互补回文，必须映射为自身**；
- `-` 与 `.` 原样保留（软屏蔽 / 空位信息不得被改写成 `N`）。

### 2.2 `gc_content`

- 分母只计 A/C/G/T/U；歧义码与其它字节**同分子分母一起排除**；
- 因此 `GCCTNN` = `0.5`，而非 `3/6`；
- 全部为非 ACGTU 时返回 `0.0`（不抛异常、不除零）。

### 2.3 `gc_sliding(seq, window, step)`

- `window <= 0`、`step <= 0`、`len(seq) < window` 一律返回**空列表**，不抛异常；
- 窗口起点为 `0, step, 2*step, …`，条件是 `start + window <= len`，
  **因此最后一个窗口只要放得下就必须输出**；
- 每项为 `(start + window // 2, gc_fraction)`，中心随 `start` 精确递增 `step`。

### 2.4 `kmer_counts(seq, k)`

- `k <= 0` 或 `k > len(seq)` 返回空字典；
- 大小写不敏感；键为 `bytes`，值为 `int`。

### 2.5 `parse_fasta(data)`

- 每条记录**必须**含 `header` / `seq` / `seq_offset` 三个键；
- `seq` 已去除空白并大写；`seq_offset` 为首个序列字节在 `data` 中的偏移。

### 2.6 `hamming(a, b)`

- 长度不等时 `ValueError`（Rust 侧为 `PrimerError::LengthMismatch`）；
- 大小写不敏感。

---

## 3. 本次修复的问题

### 3.1 根因：模块从未接入 → 掩盖 6 个真实缺陷

`crates/primer-core/src/lib.rs` **从未声明** `fasta` / `kmer` / `orf` / `seq` 四个模块。
约 1900 行代码、31 个测试长期不参与编译：

- `cargo test -p primer-core` 只跑 10 个测试即"通过"；
- 模块间的不一致（错误的重复错误类型、类型错误）无人发现；
- 其中隐藏的真实缺陷见 3.2。

接入后 crate 立刻编译失败（11 个错误），证实这份代码从未被编译器看过。

### 3.2 接入后暴露的缺陷

| # | 位置 | 问题 | 后果 |
|---|---|---|---|
| 1 | `lib.rs` / `errors.rs` | `PrimerError` 定义两份，变体集不相交 | 接入即编译失败 |
| 2 | `orf.rs` | `t[idx]` 中 `idx` 为 `u8` | 接入即编译失败 |
| 3 | `kmer.rs` | `(i - k + 1)` 在 `i < k - 1` 时 `usize` 下溢 | debug panic / release 回绕 |
| 4 | `kmer.rs` | 反向链 k-mer 用**未取反补**的片段编码 | 正/反链命中落入不同键，`both_strands` 查询静默丢失一半命中 |
| 5 | `orf.rs` | `translate_codons` 把终止符 `*` 写入产物 | 蛋白长度、`protein_seq` 全部偏移一位 |
| 6 | `fasta.rs` | 索引只取首行宽度；读取端按该宽度算字节偏移 | **首行短于正文的合法 FASTA 会静默返回错误碱基，并越界读入下一条记录** |
| 7 | `fasta.rs` | 读取端按 `end - 1` 行边界取字节，尾部换行被 strip | 请求 8 个碱基可能返回 10 个 |
| 8 | `lib.rs` | `gc_sliding` 循环条件 `i + step <= len`，中心坐标加 `step / 2` | **丢失最后一个窗口**；步长 > 1 时中心漂移 |
| 9 | `Cargo.toml` | `cfg_attr(feature = "serde")` 引用了未声明的特性 | 序列化分支从未参与编译，且产生 `unexpected cfg` 警告 |
| 10 | `gpu.rs` / `gc.wgsl` | 文档称着色器经 `include_wgsl!` 在构建期编译 | 该文件无任何引用，路径也不存在；特性开启无加速 |

### 3.3 桥接层（Python 侧）的缺陷

`primer3/_rust.py` 此前**没有任何测试**，因此两个实现的漂移不会被发现。本次新增
`tests/test_rust_bridge.py` 后立刻暴露：

| # | 问题 | 后果 |
|---|---|---|
| 11 | 互补表把 `S` 映射为 `W`、`W` 映射为 `S` | **生物学错误**：`S`(C/G)、`W`(A/T) 是自互补回文，应映射自身 |
| 12 | 文档声称保留大小写，实际表中两个大小写都映射为大写 | 文档与行为不符（已统一为大写并修正文档） |
| 13 | `gc_content` 归一化到 `len(seq)`，而 Rust 只计 A/C/G/T/U | `GCCTNN` 两侧分别得 0.5 / 0.75 —— 依赖是否安装 wheel |
| 14 | `gc_sliding` 回退在 `step=0` 时抛 `ValueError`，Rust 返回空列表 | 同一输入两种行为 |
| 15 | `parse_fasta` 回退**缺少 `seq_offset` 键** | 无 wheel 的主机读取该键直接 `KeyError` |
| 16 | `kmer_counts` 推导式用 `k` 复用为 k-mer 键名 | 变量遮蔽，函数难以推理 |

### 3.4 修复原则

- **Rust 为准**：`crates/primer-core` 的语义是契约，Python 回退向其对齐。
- **不静默**：错误输入（如 `step=0`）在两侧产生相同结果，不出现"抛异常 / 返回空"的分叉。
- **可验证**：每个修复都带回归测试；契约用朴素实现交叉比对，而非断言实现自身。

---

## 4. 仓库清理

| 项 | 处理 |
|---|---|
| `generated-image.png`（43 KB） | 已从版本控制移除。它是 v2.0.0 的陈旧截图，`.gitignore` 第 118 行已声明忽略，却仍被跟踪，并被 `scripts/build-portable.sh` 打进便携包。同时删除该拷贝步骤。 |
| `crates/primer-core/src/lib.rs :: kmer_index` | 已删除。全仓库零调用者，且被 `kmer::build_kmer_index` 完全覆盖（u64 打包、支持双链、k≤32）。 |
| `crates/primer-core/src/gc.wgsl` | 已删除。无消费者，且 `gpu.rs` 的文档指向一个不存在的路径。 |
| `/target/` | 已加入 `.gitignore`。此前 `cargo test` 会在仓库根留下约 200 MB 构建产物并进入暂存区。 |
| `lib.rs` 与模块的重复实现 | 收敛：`seq`/`kmer`/`orf`/`fasta` 为规范实现；`lib.rs` 保留桥接所需的扁平面（`gc_content`/`hamming`/`gc_sliding`/`tm_wallace`/`pack_seq`/`find_orfs`/`kmer_counts`），并在文档注释中写明两者的层级关系与适用场景。 |

---

## 5. CI 守卫

本次缺陷的共同特征是"代码存在但从未被编译/执行"。已加入两道守卫（CNB 与
GitHub Actions 双平台）：

1. **`scripts/check-rust-modules.py`** — `crates/` 下每个 `*.rs` 必须能从 crate root
   经 `mod` 声明到达。文件可用首行 `// not-a-module: <理由>` 显式豁免。
   已用原始缺陷（删除 `pub mod fasta;` / `pub mod orf;`）验证会失败。
2. **`cargo clippy --all-targets --all-features -- -D warnings`** — 警告即失败。

Rust 门禁同时从 `cargo test --locked -p primer-core` 改为 `--all-features`，
使 `serde` / `gpu` / `rayon` 路径也进入编译与测试范围。

### 5.1 运行环境：CNB 上连踩三个坑（镜像字段 / 独立容器 / 组件缺失）

CNB 侧第一版门禁直接复用了 `python:3.14-slim` + `apt-get install cargo`，结果
Rust stage 以 `error: no such command: clippy`（code 101）失败；后端、前端两个
stage 全绿，失败信息看起来像代码问题，**实际是工具链问题**：

- Debian 自己打包的 cargo（bookworm 上是 `0.66` / `rustc 1.63`）**不含
  `cargo-clippy` 子命令**，也不认 `rustup component add`；
- 该 rustc 还低于 workspace 声明的 `rust-version = 1.75`；
- 与 GitHub Actions 的 `dtolnay/rust-toolchain@stable`（含 clippy 组件）不是同一
  个工具链 —— 同一份代码在两个平台的门禁强度不一样，这本身就是隐患。

因此 Rust 门禁不再复用 Python 镜像，而是单独声明镜像。但**第一次改的时候改错了字段**，
下面把三个坑依次记清楚。

#### 5.1.1 坑一：Pipeline / Stage / Job 的镜像字段名不是同一个

CNB 三层结构里环境镜像是**三个不同的字段名**（`docs.cnb.cool/zh/build/grammar.md`）：

| 层级 | 字段 | 说明 |
|---|---|---|
| Pipeline | `docker: { image, volumes }` | 整个流水线的容器 |
| Stage | `image` | 该阶段的容器；**没有** `docker` 字段 |
| Job | `image` | 该任务的容器；「配置了 `image` 的任务在独立容器中执行」 |

第一版把 Rust stage 写成 `<<: *rust-build`，而 `*rust-build` 里带的是 `docker:` 键。
在 Stage 层这属于**未知字段，被平台静默丢弃** —— 没有报错、没有警告，Rust stage
继续跑在流水线容器 `python:3.14-slim` 里。于是拿到的是 apt 装进去的
`rustc 1.85.0 (built from a source tarball)`，门禁再次以 `cargo-clippy 不可用` 失败，
**失败信息依然伪装成工具链问题**（那正是这次修复想消灭的东西）。

```yaml
# ✗ 错：*rust-build 带的是 docker 键，Stage 层不认识，被静默忽略
- name: Rust 质量门禁
  <<: *rust-build

# ✓ 对：Stage / Job 层用 image
- name: Rust 质量门禁
  image: rust:1-slim-bookworm
```

#### 5.1.2 坑二：Job 指定 image 后在独立容器里跑

「配置了 `image` 的任务在独立容器中执行」，只共享 `CNB_BUILD_WORKSPACE` 与
`docker.volumes` 声明的目录。**流水线容器里装好的 python / git / gcc 在它内部不可见。**
所以 Rust 任务必须自带全部依赖，不能指望 `.install-toolchain-script`。

#### 5.1.3 坑三：官方 rust 镜像既没有 python3，也没有 clippy

查 `rust:1-slim-bookworm` 的镜像 config 可以确认两件事：

- 它只 `apt-get install` 了 `ca-certificates gcc libc6-dev wget`，**没有 python3**
  —— 而模块接线检查是 Python 脚本，直接 `python scripts/...` 会以
  `python: not found`（127）失败；
- 它的 `rustup-init` 用的是 `--profile minimal`。按 rustup 文档，
  **minimal = rustc + rust-std + cargo**，`clippy` 属于 `default` profile
  —— 所以镜像里**同样没有 clippy**。这一点与「发行版 cargo 没有 clippy」是两个
  独立的原因，第一版修复只考虑了后者。

因此门禁脚本自己补齐这两项，并对每项都给出可读报错：

```bash
# 1) 官方 rust 镜像不含 python3
if ! command -v python3 >/dev/null 2>&1; then
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends python3
  rm -rf /var/lib/apt/lists/*
fi

# 2) minimal profile 不含 clippy，先尝试自愈
if ! cargo clippy --version >/dev/null 2>&1; then
  rustup component add clippy >/dev/null 2>&1 || true
fi
if ! cargo clippy --version >/dev/null 2>&1; then
  echo "ERROR: cargo-clippy 不可用（rustc: $(rustc --version 2>&1 || echo 'not found')）" >&2
  exit 1
fi
```

其它 stage 仍用 `.python-build`（已装好 `setup.py build_ext` 依赖的 gcc 与
`build-essential`）；镜像的改动只对 Rust stage 生效。

### 5.2 门禁在两个平台上的覆盖范围

| 检查 | GitHub Actions | CNB |
|---|---|---|
| 模块接线 | `rust` job，PR + push/main | `Rust 质量门禁`（PR）+ `main-verify-rust`（push/main） |
| `cargo test --all-features` | 同上 | 同上 |
| `cargo clippy -D warnings` | 同上 | 同上 |
| 工具链 | `dtolnay/rust-toolchain@stable`（default profile，自带 clippy） | `rust:1-slim-bookworm` + `rustup component add clippy` |

> 注意两边并不是天然等价：`dtolnay/rust-toolchain@stable` 默认装 default profile，
> **自带 clippy**；而 `rust:1-*` 镜像走 minimal profile，**必须显式
> `rustup component add clippy`**。只换镜像、不加这一步，门禁照样跑不起来。

CNB 的 push 门禁此前只跑后端与前端，**main 上没有任何 Rust 检查**（与 GitHub 的
`push: branches: [main]` 不一致）。本次补齐 `main-verify-rust`，使两条路径一致。

---

## 6. 验证方式

```bash
# 1) 模块接线
python scripts/check-rust-modules.py

# 2) Rust 单元测试（含全部特性）
cargo test --locked -p primer-core --all-features      # 46 passed

# 3) Rust 静态检查
cargo clippy --locked -p primer-core --all-targets --all-features -- -D warnings

# 4) 桥接层契约与调用点等价性
python -m pytest tests/test_rust_bridge.py -q          # 77 passed
```

改动前 `cargo test -p primer-core` 为 **10 passed**（其余 31 个测试不参与编译）。
改动后为 **46 passed / 0 failed / clippy 0 warning**。

### 6.1 调用点等价性

`methylation_service.predict_cpg_islands` 在接入滚动 GC 预筛前后，对 60 组随机序列
× 3 种窗口 × 3 种步长 × 3 个阈值（共 540 组参数组合）逐字段比对，结果完全一致。
该比对作为 `test_methylation_cpg_scan_matches_the_naive_reference` 固化在测试中。

---

## 7. 仍未完成 / 已知限制

| 项 | 说明 |
|---|---|
| **`gpu` 特性无加速** | `try_gpu_dispatch` 直接返回 `Err` 并回退 CPU；`gc.wgsl` 已删除。实现需接 wgpu 的 instance→adapter→device→queue→dispatch→staging 全链路，且必须以 CPU 实现为逐位基准。 |
| **多数模块仍无调用者** | `kmer::build_kmer_index`、`orf::find_orfs`、`fasta::read_sequence_region`、`seq::gc_sliding_window*` 目前只被自身测试覆盖。`remaining-gaps.md` 记录过 k-mer 预筛的收益尚无证据，因此在拿到 B1 hit 量的实测前不再盲目接入。 |
| **CI 不构建 `primer-py`** | 原生路径在 CI 中不执行。契约靠两侧测试对齐，但"Rust 与 Python 逐位一致"目前是设计保证 + 用例保证，而非运行时断言。 |
| **`primer3/web/genome/orf.py` 等仍有 Python 实现** | 与 `crates/primer-core` 的 ORF 扫描是两套独立实现，语义（1-based 坐标、终止符计入 `length_nt`）一致但未做交叉验证。若要让 Rust 承担该热点，需先补两侧对拍测试。 |
