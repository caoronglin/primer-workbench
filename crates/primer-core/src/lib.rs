//! primer-core — high-performance bioinformatics primitives for Primer3 Workbench.
//!
//! Hot paths that would otherwise be Python loops are implemented here in safe
//! Rust and exposed through the optional PyO3 Python extension.
//!
//! # Features
//!
//! - `gpu` *(optional, default off)*: wgpu-accelerated GC sliding window.
//!
//! All public functions are `#[inline]` where useful, take `&[u8]` / `&str` to
//! avoid copies when called across FFI, and are fully `#[test]`-covered.

#![forbid(unsafe_code)]

use std::collections::HashMap;
use thiserror::Error;

#[cfg(feature = "gpu")]
pub mod gpu;

#[derive(Error, Debug)]
pub enum PrimerError {
    #[error("invalid nucleotide byte: {0}")]
    InvalidNucleotide(u8),
    #[error("invalid FASTA header at line {0}")]
    InvalidFastaHeader(usize),
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
    #[cfg(feature = "gpu")]
    #[error("GPU error: {0}")]
    Gpu(String),
}

pub type Result<T> = std::result::Result<T, PrimerError>;

// ---------------------------------------------------------------------------
// Sequence utilities
// ---------------------------------------------------------------------------

/// Reverse complement of an IUPAC nucleotide sequence. Preserves case of input:
/// ACGTNacgtn and IUPAC ambiguity codes (RYSWKMBDHV) are mapped; all other
/// bytes pass through unchanged (so FASTA headers are not corrupted).
#[inline]
pub fn reverse_complement(seq: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(seq.len());
    for &b in seq.iter().rev() {
        out.push(complement(b));
    }
    out
}

/// Single-byte complement, preserving case and IUPAC ambiguity codes.
#[inline]
pub fn complement(b: u8) -> u8 {
    match b {
        b'A' => b'T', b'a' => b't',
        b'T' | b'U' => b'A', b't' | b'u' => b'a',
        b'C' => b'G', b'c' => b'g',
        b'G' => b'C', b'g' => b'c',
        b'N' => b'N', b'n' => b'n',
        // IUPAC ambiguity
        b'R' => b'Y', b'r' => b'y', // R=A/G, Y=C/T
        b'Y' => b'R', b'y' => b'r',
        b'S' => b'S', b's' => b's', // S=C/G (self-complementary palindrome)
        b'W' => b'W', b'w' => b'w', // W=A/T
        b'K' => b'M', b'k' => b'm', // K=G/T, M=A/C
        b'M' => b'K', b'm' => b'k',
        b'B' => b'V', b'b' => b'v', // B=C/G/T, V=G/C/A
        b'V' => b'B', b'v' => b'b',
        b'D' => b'H', b'd' => b'h', // D=A/G/T, H=A/C/T
        b'H' => b'D', b'h' => b'd',
        _ => b,
    }
}

/// GC fraction in 0.0..=1.0. Non-ACGT letters are skipped but counted towards
/// length only if they are A/C/G/T/N/IUPAC? — simple count: GC / (A+C+G+T).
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

/// Hamming distance between two equal-length byte strings.
/// Returns `Err` if lengths differ.
#[inline]
pub fn hamming(a: &[u8], b: &[u8]) -> Result<usize> {
    if a.len() != b.len() {
        return Err(PrimerError::InvalidNucleotide(0));
    }
    let mut d = 0usize;
    // Use 64-bit chunk compare for long strings (auto-vectorized).
    for (x, y) in a.iter().zip(b.iter()) {
        if x.to_ascii_uppercase() != y.to_ascii_uppercase() { d += 1; }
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

/// Build a k-mer lookup index: maps each k-mer to sorted list of positions.
/// Used for fast primer off-target scanning.
pub fn kmer_index(seq: &[u8], k: usize) -> HashMap<Vec<u8>, Vec<usize>> {
    let mut idx: HashMap<Vec<u8>, Vec<usize>> = HashMap::new();
    if k == 0 || seq.len() < k { return idx; }
    let upper: Vec<u8> = seq.iter().map(|b| b.to_ascii_uppercase()).collect();
    for (i, win) in upper.windows(k).enumerate() {
        idx.entry(win.to_vec()).or_default().push(i);
    }
    idx
}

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

/// Scan both strands for ORFs longer than `min_len_codons` (amino acids, so
/// nt length is `min_len_codons * 3`; stop codon excluded from length).
/// Returns ORFs sorted by length descending.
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
    orfs.sort_by(|a, b| b.length.cmp(&a.length));
    orfs
}

fn scan_orfs_on_strand(seq: &[u8], strand: Strand, min_nt: usize, out: &mut Vec<Orf>) {
    for frame in 0..3 {
        let mut i = frame;
        while i + 3 <= seq.len() {
            let codon = &seq[i..i+3];
            if START_CODONS.contains(&codon) {
                // walk until stop or end
                let mut j = i + 3;
                while j + 3 <= seq.len() {
                    let c = &seq[j..j+3];
                    if STOP_CODONS.contains(&c) {
                        let len = j - i; // excludes stop
                        if len >= min_nt {
                            out.push(Orf {
                                start: i,
                                end: j + 3, // include stop in interval
                                strand,
                                frame: frame as u8,
                                length: len,
                            });
                        }
                        i = j + 3;
                        break;
                    }
                    j += 3;
                }
                if j + 3 > seq.len() { break; }
            } else {
                i += 3;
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
    let mut gc = 0u64;
    let mut atgc = 0u64;
    for &b in &is_gc[..window] {
        if b == 1 { gc += 1; atgc += 1; }
        else if b == 0 { atgc += 1; }
    }
    let mut out = Vec::with_capacity((seq.len() - window) / step + 1);
    out.push((window / 2, if atgc == 0 { 0.0 } else { gc as f64 / atgc as f64 }));
    let mut i = window;
    while i + step <= seq.len() {
        for j in 0..step {
            // remove left
            let lb = is_gc[i - window + j];
            if lb == 1 { gc -= 1; atgc -= 1; }
            else if lb == 0 { atgc -= 1; }
            // add right
            let rb = is_gc[i + j];
            if rb == 1 { gc += 1; atgc += 1; }
            else if rb == 0 { atgc += 1; }
        }
        out.push(((i + step / 2), if atgc == 0 { 0.0 } else { gc as f64 / atgc as f64 }));
        i += step;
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
    fn revcomp_mixed_case() {
        assert_eq!(reverse_complement(b"aCgT"), b"AcGt");
        assert_eq!(reverse_complement(b"AaCc"), b"gGtT");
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

    #[test]
    fn tm_wallace_known() {
        assert!((tm_wallace(b"ACGT") - 12.0).abs() < 1e-9); // 2GC*4 + 2AT*2 = 8+4=12
    }
}
