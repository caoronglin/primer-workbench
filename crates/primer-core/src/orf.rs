//! ORF scanning and codon translation for the standard genetic code.
//!
//! For each of the 3 forward (and optionally 3 reverse) reading frames, scans
//! from a start codon (default ATG) to the next in-frame stop (TAA/TAG/TGA),
//! reporting ORFs above a minimum nucleotide length. Positions are 1-based
//! inclusive, matching the Python reference implementation.

use crate::PrimerError;
use crate::seq::reverse_complement;

/// Genetic code table: entry i is a one-letter amino acid byte for the codon
/// encoded by the 2-bit-packed value i (A=0, C=1, G=2, T=3). `b'*'` is a stop,
/// `b'X'` is a placeholder for codons with ambiguous bases.
pub type GeneticCode = [u8; 64];

pub const STANDARD_CODE: GeneticCode = build_standard_code();

const fn build_standard_code() -> GeneticCode {
    let mut t = [b'X'; 64];
    macro_rules! put {
        ($($a:tt $b:tt $c:tt => $aa:expr),+ $(,)?) => {{
            $(
                let idx = ((bval!($a) << 4) | (bval!($b) << 2) | bval!($c)) as usize;
                t[idx] = $aa;
            )+
        }};
    }
    macro_rules! bval {
        (A) => { 0u8 }; (C) => { 1u8 }; (G) => { 2u8 }; (T) => { 3u8 };
    }
    put!(
        T T T => b'F', T T C => b'F', T T A => b'L', T T G => b'L',
        C T T => b'L', C T C => b'L', C T A => b'L', C T G => b'L',
        A T T => b'I', A T C => b'I', A T A => b'I', A T G => b'M',
        G T T => b'V', G T C => b'V', G T A => b'V', G T G => b'V',
        T C T => b'S', T C C => b'S', T C A => b'S', T C G => b'S',
        C C T => b'P', C C C => b'P', C C A => b'P', C C G => b'P',
        A C T => b'T', A C C => b'T', A C A => b'T', A C G => b'T',
        G C T => b'A', G C C => b'A', G C A => b'A', G C G => b'A',
        T A T => b'Y', T A C => b'Y', T A A => b'*', T A G => b'*',
        C A T => b'H', C A C => b'H', C A A => b'Q', C A G => b'Q',
        A A T => b'N', A A C => b'N', A A A => b'K', A A G => b'K',
        G A T => b'D', G A C => b'D', G A A => b'E', G A G => b'E',
        T G T => b'C', T G C => b'C', T G A => b'*', T G G => b'W',
        C G T => b'R', C G C => b'R', C G A => b'R', C G G => b'R',
        A G T => b'S', A G C => b'S', A G A => b'R', A G G => b'R',
        G G T => b'G', G G C => b'G', G G A => b'G', G G G => b'G',
    );
    t
}

#[inline(always)]
fn codon_index(seq: &[u8], i: usize) -> Option<u8> {
    if i + 3 > seq.len() { return None; }
    let mut idx = 0u8;
    for j in 0..3 {
        let b = seq[i + j].to_ascii_uppercase();
        let v = match b {
            b'A' => 0, b'C' => 1, b'G' => 2, b'T' | b'U' => 3,
            _ => return None,
        };
        idx = (idx << 2) | v;
    }
    Some(idx)
}

/// Translate in frame 0..=2, stopping at the first in-frame stop.
pub fn translate_codons(seq: &[u8], frame: usize) -> Vec<u8> {
    translate_codons_with(&STANDARD_CODE, seq, frame)
}

pub fn translate_codons_with(code: &GeneticCode, seq: &[u8], frame: usize) -> Vec<u8> {
    let mut out = Vec::with_capacity(seq.len().saturating_sub(frame) / 3);
    if frame >= 3 { return out; }
    let mut i = frame;
    while i + 3 <= seq.len() {
        let aa = match codon_index(seq, i) {
            Some(idx) => code[idx as usize],
            None => b'X',
        };
        // The stop codon terminates translation and is not an amino acid in the
        // product, so break *before* appending it.
        if aa == b'*' { break; }
        out.push(aa);
        i += 3;
    }
    out
}

/// One ORF hit.
#[derive(Debug, Clone, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(serde::Serialize, serde::Deserialize))]
pub struct Orf {
    pub feature_id: String,
    pub seqid: String,
    pub start: u64,
    pub end: u64,
    /// '+' or '-'
    pub strand: char,
    pub frame: u8,
    pub length_nt: u64,
    pub length_aa: u64,
    pub protein_seq: String,
    pub start_codon: String,
}

#[derive(Debug, Clone)]
pub struct OrfConfig {
    pub min_length_nt: u64,
    pub start_codons: Vec<[u8; 3]>,
    pub stop_codons: Vec<[u8; 3]>,
    pub both_strands: bool,
    /// If true, only report the longest (leftmost-start) ORF per stop codon.
    pub longest_per_stop: bool,
}

impl Default for OrfConfig {
    fn default() -> Self {
        Self {
            min_length_nt: 150,
            start_codons: vec![*b"ATG"],
            stop_codons: vec![*b"TAA", *b"TAG", *b"TGA"],
            both_strands: true,
            longest_per_stop: true,
        }
    }
}

/// Find all ORFs in `seq` and return them sorted by `(seqid, start)`.
pub fn find_orfs(seq: &[u8], seqid: &str, cfg: &OrfConfig) -> Result<Vec<Orf>, PrimerError> {
    let mut clean = Vec::with_capacity(seq.len());
    for &b in seq {
        if matches!(b, b' ' | b'\n' | b'\r' | b'\t') { continue; }
        clean.push(b.to_ascii_uppercase());
    }
    let mut out = Vec::new();
    scan_strand(&clean, seqid, '+', cfg, &mut out);
    if cfg.both_strands {
        let rc = reverse_complement(&clean);
        scan_strand(&rc, seqid, '-', cfg, &mut out);
    }
    out.sort_by(|a, b| a.seqid.cmp(&b.seqid).then(a.start.cmp(&b.start)));
    Ok(out)
}

fn scan_strand(seq: &[u8], seqid: &str, strand: char, cfg: &OrfConfig, out: &mut Vec<Orf>) {
    let n = seq.len() as u64;
    let start_vals: Vec<Option<u8>> = cfg.start_codons.iter().map(|c| codon_index(c, 0)).collect();
    let stop_vals:  Vec<Option<u8>> = cfg.stop_codons.iter().map(|c| codon_index(c, 0)).collect();
    let is_start = |idx: Option<u8>| idx.is_some_and(|v| start_vals.contains(&Some(v)));
    let is_stop  = |idx: Option<u8>| idx.is_some_and(|v| stop_vals.contains(&Some(v)));

    for frame in 0u8..3 {
        let mut i = frame as usize;
        while i + 3 <= seq.len() {
            let idx = codon_index(seq, i);
            if is_start(idx) {
                let mut protein = Vec::new();
                let mut j = i;
                let mut found_stop = false;
                while j + 3 <= seq.len() {
                    let cidx = codon_index(seq, j);
                    if is_stop(cidx) { found_stop = true; j += 3; break; }
                    protein.push(match cidx {
                        Some(ci) => STANDARD_CODE[ci as usize],
                        None => b'X',
                    });
                    j += 3;
                }
                let orf_len = (j - i) as u64;
                if found_stop && orf_len >= cfg.min_length_nt {
                    let (start_pos, end_pos) = if strand == '+' {
                        (i as u64 + 1, j as u64)
                    } else {
                        (n - j as u64 + 1, n - i as u64)
                    };
                    let start_codon = String::from_utf8_lossy(&seq[i..i + 3]).into_owned();
                    let protein_str = String::from_utf8_lossy(&protein).into_owned();
                    out.push(Orf {
                        feature_id: format!("{}:{}{}", seqid, strand, i / 3 + 1),
                        seqid: seqid.to_string(),
                        start: start_pos,
                        end: end_pos,
                        strand,
                        frame,
                        length_nt: orf_len,
                        length_aa: protein.len() as u64,
                        protein_seq: protein_str,
                        start_codon,
                    });
                    if cfg.longest_per_stop { i = j; continue; }
                }
                i += 3;
            } else {
                i += 3;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn standard_code_smoke() {
        assert_eq!(STANDARD_CODE[codon_index(b"ATG", 0).unwrap() as usize], b'M');
        assert_eq!(STANDARD_CODE[codon_index(b"TAA", 0).unwrap() as usize], b'*');
        assert_eq!(STANDARD_CODE[codon_index(b"TAG", 0).unwrap() as usize], b'*');
        assert_eq!(STANDARD_CODE[codon_index(b"TGA", 0).unwrap() as usize], b'*');
        assert_eq!(STANDARD_CODE[codon_index(b"GGG", 0).unwrap() as usize], b'G');
    }

    #[test]
    fn translate_simple() {
        let p = translate_codons(b"ATGAAATTTGGGTAACCC", 0);
        assert_eq!(&p, b"MKFG");
    }

    #[test]
    fn finds_orf_forward() {
        let mut s: Vec<u8> = b"ATG".to_vec();
        for _ in 0..49 { s.extend_from_slice(b"AAA"); }
        s.extend_from_slice(b"TAA");
        let cfg = OrfConfig { min_length_nt: 150, ..Default::default() };
        let orfs = find_orfs(&s, "test", &cfg).unwrap();
        assert_eq!(orfs.len(), 1);
        let o = &orfs[0];
        assert_eq!(o.start, 1);
        assert_eq!(o.end, s.len() as u64);
        assert_eq!(o.strand, '+');
        assert_eq!(o.length_nt, s.len() as u64);
        // 1 start (ATG) + 49 AAA codons before the stop.
        assert_eq!(o.length_aa, 50);
        // Protein is the start codon's M followed by the 49 AAA codons' K.
        assert_eq!(o.protein_seq, format!("M{}", "K".repeat(49)));
        assert_eq!(o.start_codon, "ATG");
    }

    #[test]
    fn finds_orfs_both_strands() {
        let mut s: Vec<u8> = b"CCCCCCCCCC".to_vec(); // 10 bp padding
        s.extend_from_slice(b"ATG");
        for _ in 0..49 { s.extend_from_slice(b"AAA"); }
        s.extend_from_slice(b"TAA");
        // The reverse complement of this construct is
        // TTA + TTT*49 + CAT + GGGGGGGGGG, which contains no ATG followed by an
        // in-frame stop, so only the forward ORF exists. Assert the forward hit
        // and that no spurious reverse hit is reported.
        let cfg = OrfConfig { min_length_nt: 150, both_strands: true, ..Default::default() };
        let orfs = find_orfs(&s, "x", &cfg).unwrap();
        assert!(orfs.iter().any(|o| o.strand == '+'), "forward ORF missing: {orfs:?}");
        assert!(!orfs.iter().any(|o| o.strand == '-'), "unexpected reverse ORF: {orfs:?}");

        // A construct with a real reverse-strand ORF must be detected on '-'.
        // reverse complement of (ATG + AAA*49 + TAA) is placed on the minus strand.
        let mut rev: Vec<u8> = b"CCCCCCCCCC".to_vec();
        rev.extend_from_slice(&reverse_complement(
            &[b"ATG".to_vec(), b"AAA".repeat(49), b"TAA".to_vec()].concat(),
        ));
        let orfs2 = find_orfs(&rev, "y", &cfg).unwrap();
        assert!(orfs2.iter().any(|o| o.strand == '-'), "reverse ORF missing: {orfs2:?}");
    }

    #[test]
    fn min_length_filters() {
        let s = b"ATGAAATAG";
        let cfg = OrfConfig { min_length_nt: 100, ..Default::default() };
        assert!(find_orfs(s, "t", &cfg).unwrap().is_empty());
    }
}
