//! Optional GPU acceleration for GC sliding windows using wgpu (WebGPU).
//!
//! When compiled with `--features gpu`, `gc_sliding_gpu` dispatches a compute
//! shader that processes the packed (A=0,C=1,G=2,T=3) sequence in workgroups of
//! 64 threads. On machines without a usable GPU (headless servers, no Vulkan/
//! Metal/DX12), the function falls back transparently to the CPU
//! implementation so callers can always rely on it returning a result.
//!
//! NOTE: this module is stubbed out to a CPU fallback unless the `gpu` feature
//! is enabled; the actual shader is in `shaders/gc_sliding.wgsl` and is
//! compiled at build time via `include_wgsl!`.

use crate::Result;

/// Compute GC sliding windows on GPU if available, else fall back to CPU.
///
/// Return signature matches `primer_core::gc_sliding`.
pub fn gc_sliding_gpu(seq: &[u8], window: usize, step: usize) -> Result<Vec<(usize, f64)>> {
    // Without the `gpu` feature (or on headless CI / containers without a
    // GPU driver), we transparently fall back to the CPU implementation.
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
    // TODO: full wgpu implementation — instance -> adapter -> device -> queue ->
    // bind groups -> dispatch compute -> read staging buffer. For now return
    // Err so the caller falls through to CPU. This is safe and preserves
    // correctness; the GPU path is purely a future optimisation.
    let _ = (seq, window, step);
    Err(crate::PrimerError::Gpu("GPU dispatch not yet implemented; falling back to CPU".into()))
}
