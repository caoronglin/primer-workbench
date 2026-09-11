//! primer-core — high-performance bioinformatics primitives for Primer3 Workbench.
//!
//! A self-contained, safe-Rust library. Nothing in the Python application links
//! against it today: the PyO3 bridge crate (`primer-py`) and its `primer3/_rust.py`
//! counterpart were removed because the accelerated path was never exercised in
//! CI and therefore could not be trusted. The module is kept — with the defects
//! found while wiring it up fixed — as a standalone library with its own tests.
//!
//! # Module map
//!
//! | Module | Responsibility |
//! |---|---|
//! | [`seq`] | byte-level sequence primitives: complement, reverse complement, GC, Hamming |
//! | [`kmer`] | 2-bit packed k-mer index for seed/off-target pre-screening |
//! | [`fasta`] | streaming FASTA parser plus a `.fai`-compatible random-access index |
//! | [`orf`] | six-frame ORF scanning and codon translation |
//! | [`errors`] | the single shared [`PrimerError`] type |
//! | `gpu` | optional wgpu GC sliding window (feature `gpu`) |
//!
//! This module additionally hosts small flat helpers (`gc_sliding`,
//! `tm_wallace`, `pack_seq`, `gc_content`, `hamming`, `kmer_counts`) for callers
//! that want a single entry point rather than the per-module API.
//!
//! # Features
//!
//! - `gpu` *(optional, default off)*: wgpu-accelerated GC sliding window.
//! - `rayon` *(optional, default off)*: reserved for parallel k-mer builds.
//! - `serde` *(optional, default off)*: `Serialize`/`Deserialize` for the FASTA index.
//!
//! # Invariant
//!
//! Every module declared below is part of the compiled crate. A module that is
//! present on disk but *not* declared here is invisible to `cargo test`, which
//! is exactly how ~1.9k lines of primitives previously shipped untested — see
//! `crates/README.md`.

#![forbid(unsafe_code)]

use std::collections::HashMap;

pub mod errors;
pub mod fasta;
pub mod kmer;
pub mod orf;
pub mod seq;

#[cfg(feature = "gpu")]
pub mod gpu;

// Single canonical error type for the whole crate. `errors` holds the
// definition; `lib.rs` re-exports it so every module (`fasta`, `kmer`, `seq`,
// `orf`) and downstream crates share one `PrimerError`. Previously `lib.rs`
// declared a second, incompatible `PrimerError` while the modules referenced
// the one in `errors.rs`, which is why those modules could not compile.
pub use errors::{PrimerError, Result};
pub use seq::{complement, reverse_complement};

// ---------------------------------------------------------------------------
// Flat helpers
//
// The canonical byte-level primitives live in `seq` and are re-exported above.
// The helpers below are thin, allocation-light wrappers over the per-module
// API, kept for callers that prefer a flat surface.
// ---------------------------------------------------------------------------

/// GC fraction in `0.0..=1.0`, computed over A/C/G/T/U only.
///
/// Ambiguity codes (`N`, `R`, `Y`, …) are skipped entirely: they count neither
/// as G/C nor towards the denominator.
#[inline]
pub fn gc_content(seq: &[u8]) -> f64 {
    let mut gc = 0u64;
    let mut atgc = 0u64;
    for &b in seq {
        match b {
            b'G' | b'g' | b'C' | b'c' => { gc += 1; atgc += 1; }
            b'A' | b'a' | b'T' | b't' | b'U' | b'u' => { atgc += 1; }
            _ => {}
        }
    }
    if atgc == 0 { 0.0 } else { gc as f64 / atgc as f64 }
}

/// Hamming distance between two equal-length byte strings, case-insensitive.
///
/// Returns [`PrimerError::LengthMismatch`] when the lengths differ. The previous
/// implementation reported a bogus `InvalidNucleotide(0)` here, which made a
/// calling-convention bug indistinguishable from a bad base.
#[inline]
pub fn hamming(a: &[u8], b: &[u8]) -> Result<usize> {
    if a.len() != b.len() {
        return Err(PrimerError::LengthMismatch { left: a.len(), right: b.len() });
    }
    let mut d = 0usize;
    for (x, y) in a.iter().zip(b.iter()) {
        if !x.eq_ignore_ascii_case(y) { d += 1; }
    }
    Ok(d)
}

/// Count occurrences of each k-mer in a sequence, using a pre-sized `HashMap`.
/// K should be small (<=16) to avoid memory blowup; case-insensitive.
pub fn kmer_counts(seq: &[u8], k: usize) -> HashMap<Vec<u8>, u32> {
    let mut counts: HashMap<Vec<u8>, u32> = HashMap::new();
    if k == 0 || seq.len() < k { return counts; }
    let upper: Vec<u8> = seq.iter().map(|b| b.to_ascii_uppercase()).collect();
    for win in upper.windows(k) {
        *counts.entry(win.to_vec()).or_insert(0) += 1;
    }
    counts
}

// NOTE: a `kmer_index(seq, k) -> HashMap<Vec<u8>, Vec<usize>>` helper used to live
// here. It had no caller anywhere in the workspace and was strictly dominated by
// [`kmer::build_kmer_index`], which packs k-mers into `u64` (no per-k-mer
// allocation), models both strands, and caps `k` at 32. It was removed rather
// than left as a second, subtly different k-mer API for the next reader to pick
// by accident. Use the [`kmer`] module.

// ---------------------------------------------------------------------------
// ORF scanning
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum Strand { Forward = 0, Reverse = 1 }

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Orf {
    pub start: usize,   // 0-based inclusive
    pub end: usize,     // 0-based exclusive
    pub strand: Strand,
    pub frame: u8,      // 0,1,2
    pub length: usize,  // nt length (multiple of 3)
}

const START_CODONS: &[&[u8]] = &[b"ATG"];
const STOP_CODONS: &[&[u8]] = &[b"TAA", b"TAG", b"TGA"];

/// Minimal six-frame ORF scan: both strands, fixed ATG/TAA/TAG/TGA codons,
/// returns `(start, end, strand, frame, length)` sorted by length descending.
///
/// Intentionally small. For anything that needs the translated protein, the
/// start codon, the originating `seqid`, configurable start/stop codons, or
/// 1-based coordinates, use [`orf::find_orfs`] with an [`orf::OrfConfig`] — it
/// is a strict superset, so prefer it unless you specifically need this shape.
///
/// NOTE: the two returned `Orf` types are distinct (`crate::Orf` here,
/// `orf::Orf` there). Do not mix them.
pub fn find_orfs(seq: &[u8], min_len_codons: usize) -> Vec<Orf> {
    let upper: Vec<u8> = seq.iter().map(|b| b.to_ascii_uppercase()).collect();
    let min_nt = min_len_codons.saturating_mul(3);
    let mut orfs = Vec::new();
    scan_orfs_on_strand(&upper, Strand::Forward, min_nt, &mut orfs);
    let rc = reverse_complement(&upper);
    let rc_len = rc.len();
    let n_before = orfs.len();
    scan_orfs_on_strand(&rc, Strand::Reverse, min_nt, &mut orfs);
    // Convert reverse-complement coords back to forward strand
    for o in orfs.iter_mut().skip(n_before) {
        let s = rc_len - o.end;
        let e = rc_len - o.start;
        o.start = s;
        o.end = e;
    }
    orfs.sort_by_key(|o| std::cmp::Reverse(o.length));
    orfs
}

fn scan_orfs_on_strand(seq: &[u8], strand: Strand, min_nt: usize, out: &mut Vec<Orf>) {
    for frame in 0..3 {
        let mut i = frame;
        // Scan each reading frame independently. When a start codon has no
        // downstream in-frame stop, end this frame's scan (no later start in the
        // same frame can form an ORF either) and move on to the next frame.
        // Written as an explicit per-frame state machine; behaviour is unchanged
        // from the previous nested-loop version, which used the same `break`.
        while i + 3 <= seq.len() {
            let codon = &seq[i..i+3];
            if !START_CODONS.contains(&codon) {
                i += 3;
                continue;
            }
            // Walk to the next in-frame stop (or end of sequence).
            let mut j = i + 3;
            let mut stop_at: Option<usize> = None;
            while j + 3 <= seq.len() {
                if STOP_CODONS.contains(&&seq[j..j+3]) {
                    stop_at = Some(j);
                    break;
                }
                j += 3;
            }
            match stop_at {
                Some(stop) => {
                    let len = stop - i; // excludes stop codon
                    if len >= min_nt {
                        out.push(Orf {
                            start: i,
                            end: stop + 3, // include stop in interval
                            strand,
                            frame: frame as u8,
                            length: len,
                        });
                    }
                    // Resume after the stop codon (nested starts are skipped,
                    // matching the documented "longest per stop" behaviour).
                    i = stop + 3;
                }
                None => {
                    // No downstream stop in this frame: no further start in this
                    // frame can form an ORF either, so end this frame's scan.
                    break;
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// FASTA streaming parser (iterator-style, zero-copy on input buffer)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FastaRecord<'a> {
    pub header: &'a str,   // without leading '>'
    pub seq: &'a [u8],
    pub seq_offset: usize, // byte offset in source buffer where 'seq' starts
}

/// Streaming FASTA parser operating on a byte slice (e.g. a memory-mapped
/// file). Yields records without copying sequence bytes. Multi-line sequences
/// are joined logically by the caller via [`FastaRecord::joined_seq`] if they
/// need a contiguous buffer.
pub struct FastaParser<'a> {
    src: &'a [u8],
    pos: usize,
}

impl<'a> FastaParser<'a> {
    pub fn new(src: &'a [u8]) -> Self { Self { src, pos: 0 } }

    /// Parse one record, returning its header slice and a *raw* byte slice
    /// that may contain embedded newlines. The caller can call
    /// [`pack_seq`] to strip newlines in-place if needed, or iterate lines.
    pub fn next_record(&mut self) -> Result<Option<FastaRecord<'a>>> {
        // Skip blank lines
        while self.pos < self.src.len() {
            let b = self.src[self.pos];
            if b == b'>' { break; }
            if b == b'\n' || b == b'\r' { self.pos += 1; continue; }
            // Line without '>' before first record — ignore for robustness
            self.pos += 1;
        }
        if self.pos >= self.src.len() { return Ok(None); }
        self.pos += 1; // consume '>'
        // Header goes to end of line
        let hdr_start = self.pos;
        while self.pos < self.src.len() && self.src[self.pos] != b'\n' {
            self.pos += 1;
        }
        let hdr_end = self.pos;
        if self.pos < self.src.len() { self.pos += 1; } // consume '\n'
        // Sequence goes until next '>' or EOF
        let seq_start = self.pos;
        while self.pos < self.src.len() && self.src[self.pos] != b'>' {
            self.pos += 1;
        }
        let seq_end = self.pos;
        // Trim trailing newlines from seq slice
        let mut se = seq_end;
        while se > seq_start && (self.src[se-1] == b'\n' || self.src[se-1] == b'\r' || self.src[se-1] == b' ') {
            se -= 1;
        }
        let header = std::str::from_utf8(&self.src[hdr_start..hdr_end])
            .map_err(|_| PrimerError::InvalidFastaHeader(hdr_start))?
            .trim();
        Ok(Some(FastaRecord {
            header,
            seq: &self.src[seq_start..se],
            seq_offset: seq_start,
        }))
    }

    pub fn collect_all(&mut self) -> Result<Vec<FastaRecord<'a>>> {
        let mut v = Vec::new();
        while let Some(r) = self.next_record()? { v.push(r); }
        Ok(v)
    }
}

/// Strip whitespace/newlines from a FASTA sequence slice into a new Vec<u8>
/// (upper-cased). Useful for index building.
pub fn pack_seq(raw: &[u8]) -> Vec<u8> {
    let mut v = Vec::with_capacity(raw.len());
    for &b in raw {
        if b == b'\n' || b == b'\r' || b == b' ' || b == b'\t' { continue; }
        v.push(b.to_ascii_uppercase());
    }
    v
}

// ---------------------------------------------------------------------------
// Sliding GC windows (used for promoter/CDS quality plots)
// ---------------------------------------------------------------------------

/// Compute GC fraction in sliding windows of `window` nt, stepping `step` nt.
/// Returns Vec of (center_0based, gc_fraction). Uses a simple rolling sum so
/// it's O(n) instead of O(n*w).
pub fn gc_sliding(seq: &[u8], window: usize, step: usize) -> Vec<(usize, f64)> {
    if window == 0 || step == 0 || seq.len() < window { return vec![]; }
    let is_gc: Vec<u8> = seq.iter().map(|&b| match b.to_ascii_uppercase() {
        b'G' | b'C' => 1,
        b'A' | b'T' | b'U' => 0,
        _ => 255, // sentinel for ambiguous/unknown
    }).collect();

    // Window start offsets. The last window *starts* at `seq.len() - window`,
    // which is reachable by `step` from 0 only when `(len - window) % step == 0`.
    // The old loop condition `i + step <= seq.len()` required a full extra step
    // of sequence beyond the last window and therefore dropped that final
    // window whenever `(len - window) % step != 0` — i.e. for most inputs.
    let n_windows = (seq.len() - window) / step + 1;
    let mut out = Vec::with_capacity(n_windows);

    let mut gc = 0u64;
    let mut atgc = 0u64;
    let push_window = |start: usize, gc: u64, atgc: u64, out: &mut Vec<(usize, f64)>| {
        out.push((
            start + window / 2,
            if atgc == 0 { 0.0 } else { gc as f64 / atgc as f64 },
        ));
    };

    for &b in &is_gc[..window] {
        if b == 1 { gc += 1; atgc += 1; }
        else if b == 0 { atgc += 1; }
    }
    push_window(0, gc, atgc, &mut out);

    // Roll forward `step` bases at a time. The reported centre must follow the
    // window, so it advances by `step` per iteration; the old code added
    // `step / 2` to the absolute offset and so drifted as `i` grew.
    let mut start = 0usize;
    for w in 1..n_windows {
        let next = w * step;
        for j in start..next {
            let lb = is_gc[j];
            if lb == 1 { gc -= 1; atgc -= 1; }
            else if lb == 0 { atgc -= 1; }

            let rb = is_gc[j + window];
            if rb == 1 { gc += 1; atgc += 1; }
            else if rb == 0 { atgc += 1; }
        }
        start = next;
        push_window(start, gc, atgc, &mut out);
    }
    out
}


// ---------------------------------------------------------------------------
// Melting temperature (nearest-neighbor approximation, quick filter)
// ---------------------------------------------------------------------------

/// Quick Wallace-rule Tm estimate (for primer pre-sort only — the real
/// thermodynamic calculation is done by Primer3's C library / thermoanalysis).
/// Tm = 4*(G+C) + 2*(A+T).
#[inline]
pub fn tm_wallace(seq: &[u8]) -> f64 {
    let mut gc = 0u32;
    let mut at = 0u32;
    for &b in seq {
        match b.to_ascii_uppercase() {
            b'G' | b'C' => gc += 1,
            b'A' | b'T' | b'U' => at += 1,
            _ => {}
        }
    }
    4.0 * gc as f64 + 2.0 * at as f64
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn revcomp_palindrome() {
        assert_eq!(reverse_complement(b"ACGT"), b"ACGT");
    }

    #[test]
    fn revcomp_uppercases() {
        // `seq::reverse_complement` normalises to uppercase (see the module docs
        // in `seq.rs`). The placeholder implementation that used to live in this
        // file preserved case, and the two disagreed.
        assert_eq!(reverse_complement(b"aCgT"), b"ACGT");
        assert_eq!(reverse_complement(b"AaCc"), b"GGTT");
        assert_eq!(reverse_complement(b"acgt"), b"ACGT");
    }

    #[test]
    fn revcomp_recovers_reverse_copy() {
        // The point of the uppercase normalisation: take an uppercase sequence,
        // synthesize its reverse copy the way the k-mer index does, and check we
        // get the original back.
        let original = b"ACGTGGTACCTAGCTAGCTA";
        let rc = reverse_complement(original);
        assert_eq!(reverse_complement(&rc), original);
        assert_eq!(complement(b'A'), b'T');
        assert_eq!(complement(b'N'), b'N');
    }

    #[test]
    fn gc_cases() {
        assert!((gc_content(b"ACGT") - 0.5).abs() < 1e-9);
        assert!((gc_content(b"GGCC") - 1.0).abs() < 1e-9);
        assert!((gc_content(b"AAAA") - 0.0).abs() < 1e-9);
        assert!((gc_content(b"") - 0.0).abs() < 1e-9);
    }

    #[test]
    fn hamming_known() {
        assert_eq!(hamming(b"ACGT", b"ACGT").unwrap(), 0);
        assert_eq!(hamming(b"ACGT", b"ACGA").unwrap(), 1);
        assert_eq!(hamming(b"acgt", b"ACGT").unwrap(), 0);
        assert!(hamming(b"A", b"AA").is_err());
    }

    #[test]
    fn kmer_counts_basic() {
        let c = kmer_counts(b"AAAAA", 2);
        assert_eq!(c.get(b"AA".as_ref()), Some(&4));
    }

    #[test]
    fn orfs_finds_atg_stop() {
        let seq = b"NNNATGAAACCCTAANNN";
        let orfs = find_orfs(seq, 1);
        assert!(!orfs.is_empty());
        assert_eq!(orfs[0].length, 9); // 3 codons *3 nt
    }

    #[test]
    fn fasta_parser_two_records() {
        let data = b">seq1 alpha\nACGTACGT\nGGCC\n>seq2 beta\nTTTT\n";
        let mut p = FastaParser::new(data);
        let r1 = p.next_record().unwrap().unwrap();
        assert_eq!(r1.header, "seq1 alpha");
        assert!(r1.seq.starts_with(b"ACGTACGT"));
        let r2 = p.next_record().unwrap().unwrap();
        assert_eq!(r2.header, "seq2 beta");
        assert!(p.next_record().unwrap().is_none());
    }

    #[test]
    fn pack_seq_strips_ws() {
        assert_eq!(pack_seq(b"AC GT\nGG\rCC"), b"ACGTGGCC");
    }

    #[test]
    fn gc_sliding_known() {
        let v = gc_sliding(b"GGCCAAAA", 4, 4);
        assert_eq!(v.len(), 2);
        assert!((v[0].1 - 1.0).abs() < 1e-9);
        assert!((v[1].1 - 0.0).abs() < 1e-9);
    }

    /// Regression: with `step > 1` the center must advance by exactly `step`
    /// (never drift) and the final window whose start is the largest multiple of
    /// `step` not exceeding `len - window` is emitted, matching the Python
    /// fallback in `primer3/_rust.py`.
    #[test]
    fn gc_sliding_centers_and_tail_match_python() {
        let seq = b"ATGCATGCATGC"; // len 12

        // step=1, window=4: starts 0..=8, centers 2,3,...,10 (11 windows).
        let v = gc_sliding(seq, 4, 1);
        assert_eq!(v.len(), 12 - 4 + 1);
        let centers: Vec<usize> = v.iter().map(|x| x.0).collect();
        assert_eq!(centers, (2..=10).collect::<Vec<_>>());

        // step=5, window=5 on len 12: n=7, starts 0,5 -> centers 2,7
        // (matching Python's range(0, len-window+1, step)).
        let v = gc_sliding(b"ATGCATGCATGC", 5, 5);
        let centers: Vec<usize> = v.iter().map(|x| x.0).collect();
        assert_eq!(centers, vec![2, 7]);

        // step=3, window=4 on len 12: n=8, starts 0,3,6 -> centers 2,5,8.
        let v = gc_sliding(seq, 4, 3);
        let centers: Vec<usize> = v.iter().map(|x| x.0).collect();
        assert_eq!(centers, vec![2, 5, 8]);
    }

    /// Regression: GC fraction values must equal a naive per-window recomputation.
    #[test]
    fn gc_sliding_values_match_naive() {
        let seq = b"ATGCATGCATGC";
        for window in 1..=6usize {
            for step in 1..=7usize {
                let got = gc_sliding(seq, window, step);
                let mut expect = Vec::new();
                let mut i = 0usize;
                while i + window <= seq.len() {
                    let mut gc = 0u64;
                    let mut atgc = 0u64;
                    for &b in &seq[i..i + window] {
                        match b.to_ascii_uppercase() {
                            b'G' | b'C' => { gc += 1; atgc += 1; }
                            b'A' | b'T' | b'U' => { atgc += 1; }
                            _ => {}
                        }
                    }
                    expect.push((i + window / 2, if atgc == 0 { 0.0 } else { gc as f64 / atgc as f64 }));
                    i += step;
                }
                assert_eq!(got, expect, "window={window} step={step}");
            }
        }
    }

    #[test]
    fn gc_sliding_covers_the_last_window() {
        // 10 nt, window 4, step 3 -> starts 0, 3, 6; the last one *is* reachable
        // and the old `i + step <= len` loop condition dropped it.
        let seq = b"GGCCAAAAAA";
        let v = gc_sliding(seq, 4, 3);
        assert_eq!(v.len(), 3, "windows at starts 0, 3, 6: {v:?}");
        assert_eq!(v.iter().map(|(c, _)| *c).collect::<Vec<_>>(), vec![2, 5, 8]);
    }

    #[test]
    fn gc_sliding_centres_advance_by_step() {
        // The centre must move by exactly `step` per window; the old code added
        // `step / 2` to an absolute offset, so the spacing drifted.
        let seq = b"GGCCGGCCGGCCGGCCGGCC";
        for step in 1..=4usize {
            let v = gc_sliding(seq, 6, step);
            let centres: Vec<usize> = v.iter().map(|(c, _)| *c).collect();
            for pair in centres.windows(2) {
                assert_eq!(
                    pair[1] - pair[0], step,
                    "step={step} produced drifted centres {centres:?}"
                );
            }
            assert_eq!(centres[0], 3, "first centre is window/2");
        }
    }

    #[test]
    fn gc_sliding_matches_naive_definition() {
        // Reference: for every start in 0..=(len-window), emit the GC fraction of
        // `seq[start..start+window]` restricted to A/C/G/T/U, keyed by the window
        // centre `start + window/2`.
        let seq = b"ACGTNNGGCCTAAGGCCTTAC";
        let naive = |window: usize, step: usize| -> Vec<(usize, f64)> {
            let mut out = Vec::new();
            let mut start = 0usize;
            while start + window <= seq.len() {
                let win = &seq[start..start + window];
                let gc = win.iter().filter(|b| matches!(b.to_ascii_uppercase(), b'G' | b'C')).count();
                let atgc = win.iter()
                    .filter(|b| matches!(b.to_ascii_uppercase(), b'A' | b'C' | b'G' | b'T' | b'U'))
                    .count();
                out.push((start + window / 2, if atgc == 0 { 0.0 } else { gc as f64 / atgc as f64 }));
                start += step;
            }
            out
        };
        for window in 1..=6usize {
            for step in 1..=5usize {
                let got = gc_sliding(seq, window, step);
                let want = naive(window, step);
                assert_eq!(got.len(), want.len(), "window={window} step={step}");
                for (g, w) in got.iter().zip(want.iter()) {
                    assert_eq!(g.0, w.0, "centre window={window} step={step}");
                    assert!((g.1 - w.1).abs() < 1e-12, "value {g:?} != {w:?}");
                }
            }
        }
    }

    #[test]
    fn gc_sliding_handles_degenerate_inputs() {
        assert!(gc_sliding(b"ACGT", 4, 0).is_empty(), "step 0 is rejected");
        assert!(gc_sliding(b"ACGT", 0, 1).is_empty(), "window 0 is rejected");
        assert!(gc_sliding(b"ACG", 4, 1).is_empty(), "window longer than seq");
        // Exact-fit single window.
        assert_eq!(gc_sliding(b"GGCC", 4, 1).len(), 1);
        assert_eq!(gc_sliding(b"GGCC", 4, 7).len(), 1);
        // All-ambiguous window reports 0.0 rather than dividing by zero.
        assert_eq!(gc_sliding(b"NNNN", 2, 1)[0].1, 0.0);
    }

    #[test]
    fn tm_wallace_known() {
        assert!((tm_wallace(b"ACGT") - 12.0).abs() < 1e-9); // 2GC*4 + 2AT*2 = 8+4=12
    }
}
