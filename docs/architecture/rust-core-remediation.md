# Rust 加速层修复记录

本文件记录一次对 `crates/primer-core` 的系统性排查与修复。问题分三类：
**未编译的死代码**、**由死代码掩盖的真实缺陷**、**默认配置的安全边界**。

修复范围：`crates/primer-core/**`、`crates/primer-py/**`、`primer3/web/{__init__,settings}.py`。

---

## 0. 根因：模块未被声明

`crates/primer-core/src/lib.rs` 从未声明 `fasta` / `kmer` / `orf` / `seq` 四个模块：

```rust
// 修复前
use std::collections::HashMap;
use thiserror::Error;

#[cfg(feature = "gpu")]
pub mod gpu;

#[derive(Error, Debug)]
pub enum PrimerError { ... }
```

后果：

1. 约 1900 行实现与 **29 个单元测试**不参与编译，
   `cargo test -p primer-core` 只执行 10 个测试，长期“全绿”。
2. `lib.rs` 与 `errors.rs` 各有一份**不兼容**的 `PrimerError`。一旦声明模块就编译失败，
   这也是模块一直被“遗忘”而没人发现的原因。
3. `serde` feature 从未在 `Cargo.toml` 中声明，`cfg(feature = "serde")` 恒不生效，
   序列化分支从未被编译验证。

**修复**：在 `lib.rs` 声明四个模块，删除 `lib.rs` 中的重复枚举，统一 `pub use errors::PrimerError`；
在 `Cargo.toml` 补上 `serde = ["dep:serde"]`。测试数从 10 → 41。

---

## 1. 真实缺陷（接入编译后立即暴露）

### F-1 `kmer.rs` — `usize` 下溢 panic

```rust
if i >= k - 1 && bad == 0 {
    let pos = (i - k + 1) as u64;   // i == k - 1 时 i - k 下溢
```

debug 构建 panic，release 构建回绕成一个巨大的位置值。
`k == 0` 时 `k - 1` 本身也会下溢。

**修复**：改写为永不欠减的形式 `i + 1 - k`（`k >= 1` 且有 `i + 1 >= k` 保证）。

### F-2 `kmer.rs` — 反向链 k-mer 存错键

`both_strands` 把反向互补链上读到的 `v2` **原样**作为 map 键：

```rust
map.entry(v2).or_default().push(pos_encode_minus(fwd));
```

`kmer_lookup(K)` 会用**正向** k-mer 编码去查表，因此永远命中不到这些反向条目——
`both_strands` 的契约（同一键同时查到两条链）实际不成立。

**修复**：存入前先把 `v2` 规范化成它对应的正向 k-mer（即自身反向互补），
再 `kmer_to_u64` 作为键；无法编码时跳过而不是写错键。新增回归测试
`both_strands_are_stored_under_forward_kmer`。

### F-3 `orf.rs` — 翻译产物带终止符

```rust
out.push(aa);
if aa == b'*' { break; }   // 先 push 再判断，产物的最后一个字符是 '*'
```

**修复**：先判断 `b'*'` 再 push。对应的测试期望 `length_aa = 49` 本身也是错的
（`ATG` + 49 个 `AAA` 的产物是 `M` + 49 个 `K`），一并修正为 50。

### F-4 `fasta.rs` — 非均匀行宽静默读错碱基

索引只采**首行**宽度作为 `line_width`：

```rust
if first_line {
    let mut lw = 0u64;
    for &b in &data[line_start..pos] { ... }
    line_width = lw;
}
```

`read_sequence_region` 的 O(1) 随机访问完全建立在这个宽度上。遇到合法但首行短于正文的
FASTA（例如首行 2 碱基、后续每行 60 碱基）时：

- 不报错；
- 返回**错误的碱基**；
- 越过本条记录读进下一条（数据完整性事故，比崩掉更糟）。

**修复**：新增 `FastaIndexEntry::uniform_line_width`。索引构建时逐行校验
（只有**最后一行**允许短于 `line_width`），不满足则置 `false`；
`read_sequence_region` 对这些记录走顺序扫描回退。同时：

- 用 checked 运算计算字节偏移，索引不一致时回退而不是 panic / 回绕；
- `read_exact` 失败（文件被截断/替换）返回 `OutOfRange`，不返回被截断的数据；
- 顺序回退以 `entry.length` 为界，避免读入下一条记录。

`serde` 场景下该字段 `#[serde(default = "default_true")]`，
旧 `fasta_index.json` 仍按原有几何解释，向后兼容。

### F-5 `lib.rs::gc_sliding` — 中心坐标漂移 + 丢失尾窗

```rust
out.push(((i + step / 2), ...));   // 整数除法：step > 1 时中心漂移
while i + step <= seq.len() { ... } // step 不能整除时丢掉最后一个窗口
```

与 `primer3/_rust.py` 的 fallback（`range(0, len - window + 1, step)`、
中心恒为 `i + window // 2`）语义不一致：有 Rust 扩展和没有它，前端拿到的是两套坐标。

**修复**：窗口起点取 `step` 的整数倍且满足 `start + window <= len`，
中心恒为 `start + window / 2`，循环条件改为 `start + step > last` 时收尾，
保证最后一个窗口一定被输出。新增两条回归测试：中心序列精确匹配、
GC 分数与逐窗朴素重算在所有 `window × step` 组合下相等。

### F-6 `lib.rs::scan_orfs_on_strand` — 无终止密码子的 ORF 被丢弃

没有下游同框终止密码子时直接 `break` 结束整个读框，导致
**第一个起始密码子之后的同框起始密码子全部丢失**。

**修复**：改为遍历该读框剩余的所有起始密码子，各自产出一条到序列末尾的 ORF。

### F-7 其它

| 位置 | 问题 | 修复 |
|---|---|---|
| `lib.rs::hamming` | 长度不等时返回 `InvalidNucleotide(0)`，渲染为“invalid nucleotide byte: 0”，语义完全无关 | 返回带长度的 `Other(...)`，与 `seq.rs::hamming_distance` 对齐 |
| `orf.rs::put!` 宏 | `t[idx]` 用字面量推导出的 `u8` 下标，接入编译后 E0277 | 显式 `as usize` |
| `orf.rs` 闭包 | `map_or(false, ..)` + `iter().any()` | `is_some_and` + `contains`（clippy） |
| `seq.rs` / `lib.rs` | 手工大小写比较 | `eq_ignore_ascii_case`（clippy `manual_ignore_case_cmp`） |
| `kmer.rs` / `fasta.rs` | 未使用变量 | 删除 |

### F-8 测试期望本身写错的三处

修复过程中发现 3 条测试断言的**期望值**是错的，不是实现错：

1. `fasta.rs`：`read_sequence_region(s1, 4, 12)` 期望 10 个碱基，
   但 `end` 是开区间，`[4, 12)` 只有 8 个。
2. `orf.rs`：`length_aa` 期望 49，实际应为 50（含起始甲硫氨酸）。
3. `orf.rs`：`finds_orfs_both_strands` 里构造的序列，其反向互补链**不存在**
   ATG + 同框终止的 ORF，`assert!(...strand == '-')` 不成立。
   改为分别构造正向与反向两条序列来各自验证。

---

## 2. 安全：默认监听地址

`primer3/web/__init__.py` 的 `--host` 与 `settings.py` 的 `web_host` 默认 `0.0.0.0`，
而 README 与 `SECURITY.md` 都写明本应用是**本地优先、单用户、无鉴权**、应绑定回环地址。
默认配置会在所有网卡上暴露基因组数据与无鉴权 API。

**修复**：默认改为 `127.0.0.1`；`--host` 与 `PRIMER_WEB_HOST` 仍可显式覆盖；
Docker 镜像本就显式设置 `PRIMER_WEB_HOST=0.0.0.0`，容器内行为不变。

---

## 3. 验证

```bash
cargo test   -p primer-core                      # 41 passed
cargo test   -p primer-core --features serde     # 41 passed
cargo clippy -p primer-core --all-features --all-targets -- -D warnings   # 0 warning
cargo check  -p primer-py                        # 通过
```

`primer-py` 的 PyO3 绑定此前无法编译，一并修正：

- import 引用了从未存在的 `find_orfs` 导出名，收拢为 `use primer_core::{...}`；
- `PyBytes::new_bound` / `PyDict::new_bound` / `PyList::empty_bound`
  （pyo3 0.22 的 `_bound` API）。

---

## 4. 遗留与建议

1. **CI 未覆盖**：`cargo test --locked -p primer-core` 不带 `--all-features`，
   `serde` / `gpu` 分支不会被编译。建议改为 `--all-features`。
2. **模块清单一致性**：这次事故的根因是“文件存在但未被 `mod` 声明”。
   建议在 Rust 门禁里加一条检查：`src/*.rs` 的每个文件都必须在 `lib.rs` 被声明。
3. **桥接未接入业务**：`primer3/_rust.py` 目前没有任何业务代码引用，
   Rust 加速实际未生效。要真正生效需在 `primer3/web/genome/` 侧接入。
4. **GPU 路径**：`gpu.rs` 仍是占位实现（返回 `Gpu` 错误并回退 CPU），
   `--all-features` 只保证它能编译。
