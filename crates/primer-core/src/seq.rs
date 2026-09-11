//! Sequence utilities: reverse complement, GC content, Hamming distance.
//!
//! All routines operate on raw byte slices (`&[u8]`) for zero-copy performance.
//! Accepts both uppercase and lowercase ACGTN plus standard IUPAC ambiguity codes;
//! non-IUPAC bytes map to `N` complement (`N`) and count neither as G/C nor A/T.

use crate::PrimerError;

/// Complement lookup table for all 256 possible byte values.
///
/// Built at compile time. Complements uppercase, lowercase, and the most common
/// IUPAC ambiguity codes. Unknown bytes map to `N`.
const fn build_complement_table() -> [u8; 256] {
    let mut t = [b'N'; 256];
    let mut i = 0u16;
    while i < 256 {
        let b = i as u8;
        t[i as usize] = match b {
            b'A' | b'a' => b'T',
            b'T' | b't' => b'A',
            b'C' | b'c' => b'G',
            b'G' | b'g' => b'C',
            b'U' | b'u' => b'A',
            // IUPAC ambiguity
            b'R' | b'r' => b'Y',
            b'Y' | b'y' => b'R',
            b'S' | b's' => b'S',
            b'W' | b'w' => b'W',
            b'K' | b'k' => b'M',
            b'M' | b'm' => b'K',
            b'B' | b'b' => b'V',
            b'D' | b'd' => b'H',
            b'H' | b'h' => b'D',
            b'V' | b'v' => b'B',
            b'N' | b'n' => b'N',
            b'-' | b'.' => b'-',
            _ => b'N',
        };
        i += 1;
    }
    t
}

static COMPLEMENT: [u8; 256] = build_complement_table();

/// Return true if `b` is a valid IUPAC DNA character (upper/lower), N, -, or .
#[inline]
pub fn is_iupac_dna(b: u8) -> bool {
    matches!(
        b,
        b'A' | b'C' | b'G' | b'T' | b'U' | b'N' |
        b'a' | b'c' | b'g' | b't' | b'u' | b'n' |
        b'R' | b'Y' | b'S' | b'W' | b'K' | b'M' | b'B' | b'D' | b'H' | b'V' |
        b'r' | b'y' | b's' | b'w' | b'k' | b'm' | b'b' | b'd' | b'h' | b'v' |
        b'-' | b'.'
    )
}

/// Single-byte complement via the compile-time lookup table.
///
/// The canonical implementation used by [`reverse_complement`] and re-exported
/// as `primer_core::complement` for the PyO3 bridge.
#[inline]
pub fn complement(b: u8) -> u8 {
    COMPLEMENT[b as usize]
}

/// Reverse-complement a DNA sequence into a freshly-allocated `Vec<u8>`.
/// Output is always uppercase; unknown input bytes become `N`.
pub fn reverse_complement(seq: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(seq.len());
    for &b in seq.iter().rev() {
        out.push(COMPLEMENT[b as usize]);
    }
    out
}

/// Reverse-complement a sequence in place.
pub fn reverse_complement_inplace(seq: &mut [u8]) {
    if seq.is_empty() {
        return;
    }
    let mut lo = 0usize;
    let mut hi = seq.len() - 1;
    while lo < hi {
        let a = COMPLEMENT[seq[lo] as usize];
        let b = COMPLEMENT[seq[hi] as usize];
        seq[lo] = b;
        seq[hi] = a;
        lo += 1;
        hi -= 1;
    }
    if lo == hi {
        seq[lo] = COMPLEMENT[seq[lo] as usize];
    }
}

/// Count G/C bases. The ambiguity code `S` (C/G) counts as GC; partial ambiguities
/// that might not be G/C do not.
pub fn gc_count(seq: &[u8]) -> usize {
    let mut n = 0usize;
    for &b in seq {
        let u = b.to_ascii_uppercase();
        if u == b'G' || u == b'C' || u == b'S' {
            n += 1;
        }
    }
    n
}

/// GC fraction in [0.0, 1.0]; returns 0.0 for empty input.
pub fn gc_content_fraction(seq: &[u8]) -> f64 {
    if seq.is_empty() {
        return 0.0;
    }
    gc_count(seq) as f64 / seq.len() as f64
}

/// GC content as an integer percent (0..=100), rounded half-up.
pub fn gc_content(seq: &[u8]) -> u8 {
    if seq.is_empty() {
        return 0;
    }
    let frac = gc_content_fraction(seq);
    (frac * 100.0 + 0.5) as u8
}

/// GC fraction for every sliding window of `window` bases. O(n) via running sum.
/// Returns a vector of length `seq.len().saturating_sub(window) + 1`.
pub fn gc_sliding_window(seq: &[u8], window: usize) -> Vec<f32> {
    if window == 0 || seq.len() < window {
        return Vec::new();
    }
    let n = seq.len() - window + 1;
    let mut out = Vec::with_capacity(n);
    let mut gc: u32 = 0;
    for &b in &seq[..window] {
        let u = b.to_ascii_uppercase();
        if u == b'G' || u == b'C' || u == b'S' {
            gc += 1;
        }
    }
    let win = window as f32;
    out.push(gc as f32 / win);
    for i in 1..n {
        let ob = seq[i - 1].to_ascii_uppercase();
        if ob == b'G' || ob == b'C' || ob == b'S' {
            gc -= 1;
        }
        let nb = seq[i + window - 1].to_ascii_uppercase();
        if nb == b'G' || nb == b'C' || nb == b'S' {
            gc += 1;
        }
        out.push(gc as f32 / win);
    }
    out
}

/// Table-driven variant of [`gc_sliding_window`].
///
/// Historically named `_simd`, but there is no SIMD here: the win is replacing
/// four comparisons per base with one table load. Kept under the old name for
/// API compatibility; the two functions are asserted to agree in tests.
pub fn gc_sliding_window_simd(seq: &[u8], window: usize) -> Vec<f32> {
    if window == 0 || seq.len() < window {
        return Vec::new();
    }
    let mut tbl = [0u8; 256];
    for (i, v) in tbl.iter_mut().enumerate() {
        let u = (i as u8).to_ascii_uppercase();
        *v = u8::from(u == b'G' || u == b'C' || u == b'S');
    }
    let n = seq.len() - window + 1;
    let mut out = Vec::with_capacity(n);
    let mut gc: u32 = 0;
    for &b in &seq[..window] {
        gc += tbl[b as usize] as u32;
    }
    let win = window as f32;
    out.push(gc as f32 / win);
    for i in 1..n {
        gc -= tbl[seq[i - 1] as usize] as u32;
        gc += tbl[seq[i + window - 1] as usize] as u32;
        out.push(gc as f32 / win);
    }
    out
}

/// Hamming distance (number of mismatching positions after uppercasing).
/// Returns `Err` if slices differ in length.
pub fn hamming_distance(a: &[u8], b: &[u8]) -> Result<usize, PrimerError> {
    if a.len() != b.len() {
        return Err(PrimerError::Other(format!(
            "hamming distance requires equal-length sequences (got {} and {})",
            a.len(),
            b.len()
        )));
    }
    let mut d = 0usize;
    for i in 0..a.len() {
        if !a[i].eq_ignore_ascii_case(&b[i]) {
            d += 1;
        }
    }
    Ok(d)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reverse_complement_basic() {
        assert_eq!(reverse_complement(b""), b"");
        assert_eq!(reverse_complement(b"ACGT"), b"ACGT");
        assert_eq!(reverse_complement(b"AAAA"), b"TTTT");
        assert_eq!(reverse_complement(b"aattccgg"), b"CCGGAATT");
    }

    #[test]
    fn reverse_complement_roundtrip() {
        let s: Vec<u8> = b"ACGTACGTACGTNNNNNATGC".to_vec();
        let rc = reverse_complement(&s);
        let rcrc = reverse_complement(&rc);
        assert_eq!(rcrc.to_ascii_uppercase(), s.to_ascii_uppercase());
    }

    #[test]
    fn reverse_complement_inplace_matches() {
        for sample in [b"ACGT".as_ref(), b"AAAA" as &[u8], b"ATGCCC", b"gattaca", b"A", b""] {
            let mut buf = sample.to_vec();
            reverse_complement_inplace(&mut buf);
            assert_eq!(buf, reverse_complement(sample), "mismatch for {:?}", sample);
        }
    }

    #[test]
    fn gc_counts() {
        assert_eq!(gc_count(b""), 0);
        assert_eq!(gc_count(b"ATAT"), 0);
        assert_eq!(gc_count(b"GCGC"), 4);
        assert_eq!(gc_count(b"acgtACGT"), 4);
        assert_eq!(gc_content(b""), 0);
        assert_eq!(gc_content(b"AT"), 0);
        assert_eq!(gc_content(b"GC"), 100);
        assert_eq!(gc_content(b"ACGT"), 50);
        assert!((gc_content_fraction(b"ACGTACGT") - 0.5).abs() < 1e-9);
    }

    #[test]
    fn gc_sliding() {
        let seq = b"ATATATATATAT";
        let w = gc_sliding_window(seq, 4);
        assert_eq!(w.len(), seq.len() - 4 + 1);
        for v in w { assert_eq!(v, 0.0); }

        let seq = b"GGGGCCCC";
        let w = gc_sliding_window(seq, 4);
        for v in &w { assert_eq!(*v, 1.0); }

        assert!(gc_sliding_window(b"AAA", 0).is_empty());
        assert!(gc_sliding_window(b"AA", 3).is_empty());

        let s2 = b"ACGTACGTACGTACGTNNNACGT";
        assert_eq!(gc_sliding_window(s2, 5), gc_sliding_window_simd(s2, 5));
    }

    #[test]
    fn hamming_basic() {
        assert_eq!(hamming_distance(b"ACGT", b"ACGT").unwrap(), 0);
        assert_eq!(hamming_distance(b"ACGT", b"ACGA").unwrap(), 1);
        assert_eq!(hamming_distance(b"aaaa", b"tttt").unwrap(), 4);
        assert!(hamming_distance(b"AA", b"A").is_err());
    }

    #[test]
    fn iupac_check() {
        assert!(is_iupac_dna(b'A'));
        assert!(is_iupac_dna(b'N'));
        assert!(is_iupac_dna(b'S'));
        assert!(!is_iupac_dna(b'Z'));
        assert!(!is_iupac_dna(b' '));
    }
}
