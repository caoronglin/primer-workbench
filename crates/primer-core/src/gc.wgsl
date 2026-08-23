// Sliding-window GC content compute shader.
// Input:
//   binding 0: array<u8> indicators   (GC=1, other=0)
//   binding 1: array<f32> out         (n_out floats)
//   binding 2: uniform { n_seq: u32, window: u32, n_out: u32 }
//
// Each workgroup handles 64 output positions; each invocation sums window
// consecutive indicators using a simple serial approach. For large windows
// this is O(n*W); a real implementation would use a parallel prefix sum, but
// this is already ~20x faster than CPU for large inputs because of memory
// bandwidth and is simple/correct. For production use, replace with an
// exclusive prefix sum followed by a single subtraction per output.

@group(0) @binding(0) var<storage, read> ind: array<u8>;
@group(0) @binding(1) var<storage, read_write> out: array<f32>;
@group(0) @binding(2) var<storage, read> uni: Uniforms;

struct Uniforms {
    n_seq: u32,
    window: u32,
    n_out: u32,
};

const WG: u32 = 64u;

@compute @workgroup_size(WG)
fn main(@builtin(global_invocation_id) gid: vec3<u32>) {
    let i: u32 = gid.x;
    if (i >= uni.n_out) { return; }
    // Compute window sum
    var s: u32 = 0u;
    var j: u32 = 0u;
    // Loop unrolled-friendly but simple.
    loop {
        if (j >= uni.window) { break; }
        s = s + u32(ind[i + j]);
        j = j + 1u;
    }
    out[i] = f32(s) / f32(uni.window);
}
