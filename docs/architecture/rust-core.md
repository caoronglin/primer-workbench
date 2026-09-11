# Rust 加速层（`crates/`）

`crates/` 是 Primer3 Workbench 的可选原生加速层。它**不是**当前大 FASTA 的默认路径：
Python 侧的 `primer3/web/genome/` 仍以 samtools/SeqKit/Python streaming 为主，
Rust 实现只在 PyO3 扩展 `primer_py` 可用时通过 `primer3/_rust.py` 透明启用。

## 1. 组成

| Crate | 类型 | 职责 |
|---|---|---|
| `primer-core` | `rlib` | 纯 Rust 库：FASTA 索引与区间读取、序列工具、k-mer 索引、ORF 扫描、滑窗 GC、Wallace Tm、SPSC 队列 |
| `primer-py` | `cdylib` | PyO3 绑定，把 `primer-core` 暴露为 `import primer_py` |

顶层 `Cargo.toml` 是 workspace：`primer-core`、`primer-py`，以及桌面壳 `src-tauri`。

```text
crates/
├── primer-core/
│   ├── Cargo.toml
│   └── src/
│       ├── lib.rs       # 序列工具、k-mer 计数、ORF 扫描、滑窗 GC、Tm；re-export PrimerError
│       ├── errors.rs     # 唯一的 PrimerError 定义
│       ├── seq.rs        # reverse complement / GC / Hamming + 单元测试
│       ├── fasta.rs      # FASTA 索引（build_index_from_bytes / index_fasta / read_sequence_region）
│       ├── kmer.rs       # 2-bit 打包的 k-mer 索引（含双链支持）
│       ├── orf.rs        # 遗传密码表、翻译、ORF 扫描
│       └── gpu.rs        # 可选 wgpu 滑窗 GC（feature = "gpu"）
└── primer-py/
    └── src/lib.rs        # PyO3 导出：py_reverse_complement 等
```

### 模块可见性约定

`lib.rs` 必须显式 `pub mod` 声明每一个子模块。历史上有四个模块
（`fasta` / `kmer` / `orf` / `seq`）从未被声明，导致约 1900 行代码与它们的单元测试
长期不参与编译——`cargo test -p primer-core` 只跑 10 个测试。接入后暴露出多个真实缺陷，
详见 [`rust-core-remediation.md`](rust-core-remediation.md)。

**约定**：新增模块必须在 `lib.rs` 声明，CI 的 Rust 门禁会带上 `--all-features`，
确保每个 feature 分支（`serde`、`gpu`）都被真实编译。

## 2. Feature

| Feature | 默认 | 作用 |
|---|---|---|
| `gpu` | 关 | 用 wgpu 并行化滑窗 GC；无可用 GPU 时透明回退 CPU。CPU 实现始终是测试基准 |
| `serde` | 关 | 为 `FastaIndexEntry` / `FastaIndex` / `Orf` 派生 `Serialize` / `Deserialize`，供 `fasta_index.json` 之类的 sidecar 往返 |

```bash
cargo test  -p primer-core                      # 默认 feature
cargo test  -p primer-core --features serde
cargo clippy -p primer-core --all-features --all-targets -- -D warnings
cargo check -p primer-py                        # PyO3 绑定
```

## 3. 错误类型

全 crate 只有一个 `PrimerError`，定义在 `errors.rs`，由 `lib.rs` `pub use` 出去。
所有子模块与 `primer-py` 共用它。**不要**在 `lib.rs` 里再声明一个同名枚举。

变体按用途分组：

| 变体 | 用途 |
|---|---|
| `Io` | 文件读写 |
| `InvalidFasta { offset, message }` | FASTA 结构错误 |
| `InvalidFastaHeader(usize)` | 头部不是 UTF-8 |
| `OutOfRange { seqid, requested, length }` | 区间越界 / 索引与文件不一致 |
| `InvalidKmerSize(usize)` | k 不在 1..=32 |
| `InvalidBase(u8)` / `InvalidNucleotide(u8)` | 非法碱基字节 |
| `GpuInit(String)` / `Gpu(String)` | 仅 `gpu` feature |
| `Other(String)` | 兜底 |

## 4. 与 Python 的契约

`primer3/_rust.py` 是唯一的桥接点：导入 `primer_py` 成功就用 Rust，失败就走纯 Python
实现。因此 **Rust 与 Python 的语义必须逐点对齐**，尤其是：

- `gc_sliding(seq, window, step)` 的输出长度与中心坐标，必须等于
  `range(0, len - window + 1, step)`（见 [`rust-core-remediation.md`](rust-core-remediation.md) 的 G-2）。
- `reverse_complement` 的大小写与 IUPAC 处理。

新增导出函数时，`crates/primer-py/src/lib.rs` 与 `primer3/_rust.py` 的 fallback 需要同时更新，
并给 Python 侧补一条对拍测试。

## 5. 性能定位

`primer-core` 提供的是**原语**，不是完整的引物设计流程。当前 Python 业务代码里
只有 `primer3/_rust.py` 引用了 Rust 桥，因此加速效果取决于调用点是否使用该模块。
若要让 Rust 真正生效，需要在 `primer3/web/genome/` 侧显式接入 `primer3._rust`。
