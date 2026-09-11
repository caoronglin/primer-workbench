//! Optional GPU acceleration for GC sliding windows using wgpu (WebGPU).
//!
//! # Status: stub
//!
//! The `gpu` feature compiles this module and pulls in wgpu, but
//! [`gc_sliding_gpu`] **always delegates to the CPU implementation**. There is
//! no compute-shader dispatch yet: `try_gpu_dispatch` returns an error, and the
//! caller falls through.
//!
//! Enabling the feature therefore costs a wgpu dependency and buys no speedup.
//! It is kept because the module boundary and the `Result` signature are the
//! parts downstream callers depend on, and because the CPU implementation is
//! defined to be the reference the GPU path must match bit for bit. Do not
//! enable `gpu` in a release build until `try_gpu_dispatch` is implemented.
//!
//! The comment that previously claimed the shader was in
//! `shaders/gc_sliding.wgsl` and "compiled at build time via `include_wgsl!`"
//! was inaccurate on both counts: that path does not exist in this crate, and
//! nothing includes it.

use crate::Result;

/// Compute GC sliding windows on the GPU when one is available, else on the CPU.
///
/// The return signature matches [`crate::gc_sliding`], and the two are
/// interchangeable: today they are the same computation.
pub fn gc_sliding_gpu(seq: &[u8], window: usize, step: usize) -> Result<Vec<(usize, f64)>> {
    #[cfg(feature = "gpu")]
    {
        if let Ok(via_gpu) = try_gpu_dispatch(seq, window, step) {
            return Ok(via_gpu);
        }
    }
    Ok(crate::gc_sliding(seq, window, step))
}

#[cfg(feature = "gpu")]
fn try_gpu_dispatch(seq: &[u8], window: usize, step: usize) -> Result<Vec<(usize, f64)>> {
    // Instance -> adapter -> device -> queue -> bind groups -> dispatch ->
    // read staging buffer is not implemented. Returning `Err` here is the
    // documented contract: the caller falls through to the CPU path and
    // correctness is preserved regardless.
    let _ = (seq, window, step);
    Err(crate::PrimerError::GpuInit(
        "GPU dispatch not implemented; using the CPU reference path".into(),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn gpu_path_matches_cpu_reference() {
        let seq = b"ACGTACGTGGCCNNACGT";
        assert_eq!(
            gc_sliding_gpu(seq, 4, 1).unwrap(),
            crate::gc_sliding(seq, 4, 1)
        );
    }
}
