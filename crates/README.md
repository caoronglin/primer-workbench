# Rust crates (primer-core acceleration)

This directory contains the native Rust acceleration layer for Primer3 Workbench.

## Structure

| Crate | Purpose |
|---|---|
| `primer-core` | Pure-Rust library: FASTA streaming parser, reverse-complement, k-mer index, Hamming distance, ORF scanning, GC sliding window, Wallace Tm. All safe Rust, no unsafe, with unit tests. |
| `primer-py` | PyO3 bindings exposing `primer_core` to Python as `import primer_py`. Build with `maturin develop` / `maturin build`. Falls back transparently if the wheel is not installed (Python code paths are still present). |

## Build

Install Rust (via <https://rustup.rs>), then:

```bash
# Build just the core library + run unit tests
cargo test -p primer-core

# Build Python extension (requires maturin)
pip install maturin
cd crates/primer-py && maturin develop --release

# Build the optional desktop shell from the top-level checkout
bash scripts/build-tauri.sh
```

## GPU acceleration

`primer-core` has an optional `gpu` feature using `wgpu` (WebGPU) to parallelise
GC sliding windows across the GPU. It falls back transparently to CPU if no
compatible GPU/driver is present. Enable with:

```bash
cargo build -p primer-core --features gpu --release
```

The GPU path is purely a performance optimisation; the CPU implementation is
always correct and used as the reference for tests.

## Calling from Python with graceful fallback

```python
try:
    import primer_py as _rust     # type: ignore
    _have_rust = True
except ImportError:
    _rust = None
    _have_rust = False

def revcomp(seq: bytes) -> bytes:
    if _have_rust:
        return bytes(_rust.py_reverse_complement(seq))
    # pure-Python fallback
    comp = bytes.maketrans(b'ACGTacgt', b'TGCAtgca')
    return seq.translate(comp)[::-1]
```

This pattern is used throughout `primer3/web/genome/` for hot loops.
