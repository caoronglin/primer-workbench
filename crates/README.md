# Rust crates

Standalone native library for Primer3 Workbench. **It is not wired into the
Python application.** The PyO3 bridge crate (`primer-py`) and its Python
counterpart `primer3/_rust.py` were removed: the accelerated path was never built
or exercised in CI, so "Rust and Python agree bit for bit" was a design promise
rather than something any test could check. `primer-core` is kept as a
self-contained, unit-tested library.

Nothing in `primer3/**/*.py` imports it, and no build step compiles it for
release artifacts.

## Structure

| Crate | Purpose |
|---|---|
| `primer-core` | Pure-Rust primitives: byte-level sequence ops, a 2-bit packed k-mer index, a streaming FASTA parser with a `.fai`-compatible index, six-frame ORF scanning, and a rolling GC window. All safe Rust (`#![forbid(unsafe_code)]`), unit-tested. |
| `src-tauri` (sibling directory) | Tauri desktop shell. Not part of this crate; built by `scripts/build-tauri.sh`. |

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
`tm_wallace`, `pack_seq`, `find_orfs`, `kmer_counts`). Where a flat helper and a
module function overlap, the module is the richer implementation and `lib.rs`
documents which to prefer.

## Build

Install Rust (<https://rustup.rs>) and a C toolchain (`cc`).

```bash
# Unit tests (all features: serde, gpu, rayon)
cargo test --locked -p primer-core --all-features

# The same gate CI runs
cargo test --locked -p primer-core

# Lints (needs the rustup toolchain: distribution cargo ships no clippy, and
# the official rust:* images use the `minimal` profile, which excludes it too)
cargo clippy --locked -p primer-core --all-targets -- -D warnings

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

## Re-adding a Python binding

If the acceleration is ever wanted again, it needs three things that were missing
before: a CI job that actually builds the extension, a cross-check that pins the
Rust and Python results to each other, and a measured before/after on a real
workload. Without those, an optional accelerated path silently diverges.
