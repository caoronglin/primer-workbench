# Rust crates (primer-core acceleration)

Native acceleration layer for Primer3 Workbench. See
[`docs/optimization/rust-acceleration.md`](../docs/optimization/rust-acceleration.md)
for the full contract, the defect history, and what is still incomplete.

## Structure

| Crate | Purpose |
|---|---|
| `primer-core` | Pure-Rust primitives: byte-level sequence ops, a 2-bit packed k-mer index, a streaming FASTA parser with a `.fai`-compatible index, six-frame ORF scanning, and a rolling GC window. All safe Rust (`#![forbid(unsafe_code)]`), unit-tested. |
| `primer-py` | PyO3 bindings exposing `primer_core` as `import primer_py`. Built with `maturin`; `primer3/_rust.py` falls back to pure Python when it is absent. |

### Module map (`primer-core`)

| Module | Responsibility |
|---|---|
| `seq` | `complement`, `reverse_complement` (+ in-place), GC count/fraction, Hamming distance, fixed-window GC |
| `kmer` | `build_kmer_index`, `kmer_lookup`, `kmer_lookup_both_strands` — 2-bit packed keys, strand-signed positions, `k <= 32` |
| `fasta` | streaming parser, `build_index_from_bytes`, `read_sequence_region` (random access) |
| `orf` | `find_orfs` with a configurable `OrfConfig`, `translate_codons` |
| `errors` | the single `PrimerError` type |
| `gpu` | optional wgpu GC window — **CPU stub, no speedup** |

`lib.rs` additionally exposes a flat surface (`gc_content`, `hamming`, `gc_sliding`,
`tm_wallace`, `pack_seq`, `find_orfs`, `kmer_counts`) because that is the shape the
PyO3 bridge calls. Where a flat helper and a module function overlap, the module
is the richer implementation and `lib.rs` documents which to prefer.

> **Invariant enforced by CI.** Every `*.rs` file under `crates/*/src/` must be
> reachable from its crate root through `mod` declarations
> (`scripts/check-rust-modules.py`). Four modules once sat undeclared here, so
> `cargo test` passed while ~1900 lines and 31 tests were never compiled — and six
> real defects hid behind that. A file can opt out with `// not-a-module: <reason>`
> as its first line.

## Build

Install Rust (<https://rustup.rs>) and a C toolchain (`cc`) — build scripts need one.

> **Use rustup, not a distribution package.** Debian/Ubuntu's `cargo` ships without
> the `clippy` subcommand and may be older than the workspace's `rust-version`
> (1.75), so `cargo clippy` fails with `error: no such command: clippy`. CI hit
> exactly this on CNB: the Rust gate ran inside a Python image with
> `apt-get install cargo`.
>
> **Switching to an official Rust image is not enough on its own.** `rust:1-slim-bookworm`
> installs the rustup **minimal** profile (`rustc` + `rust-std` + `cargo` — no `clippy`,
> which lives in the `default` profile) and has **no `python3`**, so the gate installs
> `python3` and runs `rustup component add clippy` itself. Also note a Job with an
> `image` runs in its own container, so the pipeline image's tooling is invisible to it.
> See `docs/optimization/rust-acceleration.md` §5.1.

```bash
# Unit tests (all features: serde, gpu, rayon)
cargo test --locked -p primer-core --all-features

# Lints
cargo clippy --locked -p primer-core --all-targets --all-features -- -D warnings

# Verify module wiring
python ../scripts/check-rust-modules.py

# Python extension (requires maturin)
pip install maturin
cd crates/primer-py && maturin develop --release

# Optional desktop shell
bash ../scripts/build-tauri.sh
```

## Features

| Feature | Default | Effect |
|---|---|---|
| `serde` | off | `Serialize`/`Deserialize` for the FASTA index types |
| `rayon` | off | reserved; enabling it does not yet change behaviour |
| `gpu` | off | compiles the `gpu` module and pulls in `wgpu`, but `gc_sliding_gpu` still delegates to the CPU path. **No speedup.** Do not enable it in a release build until `try_gpu_dispatch` is implemented. |

The CPU implementations are the reference: any GPU path must match them bit for bit,
and `gc_sliding_gpu` is asserted equal to `gc_sliding` in a unit test.

## Calling from Python

`primer3/_rust.py` is the only supported entry point. It imports `primer_py` when
available and otherwise uses the pure-Python implementations, so call sites never
need to know which path is live:

```python
from primer3._rust import gc_sliding          # uses Rust when present

percents = gc_sliding(seq.encode(), window=200, step=1)
```

`primer3._rust._HAVE_RUST` reports which path is active. **Never branch on it for
correctness** — both paths implement the same contract, and `tests/test_rust_bridge.py`
holds them to it. Note also that this repository's CI never builds the native wheel,
so the pure-Python path is the one under test; a divergence introduced only in Rust
would not be caught by the Python suite.

Read the contract in `docs/optimization/rust-acceleration.md` §2 before changing
either implementation. The two most easily-mistaken points:

- `S` (C/G) and `W` (A/T) are **self-complementary**: they complement to themselves.
- `gc_content` excludes ambiguity codes from the denominator, so `GCCTNN` is `0.5`.
