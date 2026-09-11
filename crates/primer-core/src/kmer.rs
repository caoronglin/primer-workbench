//! k-mer index: maps each k-mer in a sequence to its sorted list of starting
//! positions. Used for seed-based primer specificity checking and k-mer spectrum.
//!
//! k is capped at 32 since we pack k-mers into a `u64` (2 bits per base).
//! Ambiguous bases (`N` etc.) break k-mers so that k-mers containing them are
//! not indexed.

use std::collections::HashMap;

use crate::PrimerError;
use crate::seq::reverse_complement;

/// Configuration for k-mer index construction.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct KmerBuildConfig {
    /// k-mer length, 1..=32.
    pub k: u8,
    /// Treat lowercase letters as valid (if false, they break k-mers).
    pub include_lowercase: bool,
    /// Also index the reverse complement strand.
    pub both_strands: bool,
}

impl Default for KmerBuildConfig {
    fn default() -> Self {
        Self { k: 21, include_lowercase: true, both_strands: false }
    }
}

/// A k-mer index.
///
/// Positions are stored as `i64`: non-negative = forward strand 0-based start,
/// negative = reverse strand encoded via [`pos_encode_minus`].
#[derive(Debug, Clone)]
pub struct KmerIndex {
    pub k: u8,
    pub seq_len: u64,
    pub map: HashMap<u64, Vec<i64>>,
}

// ---- 2-bit packing ----

#[inline(always)]
pub fn base2(c: u8) -> Option<u64> {
    match c {
        b'A' | b'a' => Some(0),
        b'C' | b'c' => Some(1),
        b'G' | b'g' => Some(2),
        b'T' | b't' | b'U' | b'u' => Some(3),
        _ => None,
    }
}

/// Pack k-mer at `seq[i..i+k]` into a u64; returns None if any base is non-ACGT.
pub fn kmer_to_u64(seq: &[u8], i: usize, k: u8) -> Option<u64> {
    let k = k as usize;
    debug_assert!(i + k <= seq.len());
    let mut v = 0u64;
    for j in 0..k {
        v = (v << 2) | base2(seq[i + j])?;
    }
    Some(v)
}

/// Unpack a packed k-mer to uppercase ACGT bytes.
pub fn u64_to_kmer(mut v: u64, k: u8) -> Vec<u8> {
    let k = k as usize;
    let mut out = vec![b'N'; k];
    for j in 0..k {
        let b = v & 3;
        out[k - 1 - j] = match b {
            0 => b'A', 1 => b'C', 2 => b'G', 3 => b'T', _ => b'N',
        };
        v >>= 2;
    }
    out
}

#[inline] pub fn pos_encode_plus(p: u64) -> i64 { p as i64 }
#[inline] pub fn pos_encode_minus(p: u64) -> i64 { -1 - (p as i64) }
#[inline] pub fn pos_decode(x: i64) -> (u64, bool) {
    if x >= 0 { (x as u64, false) } else { ((-1 - x) as u64, true) }
}

/// Build a k-mer index over the given sequence.
pub fn build_kmer_index(seq: &[u8], cfg: &KmerBuildConfig) -> Result<KmerIndex, PrimerError> {
    let k = cfg.k as usize;
    if k == 0 || k > 32 {
        return Err(PrimerError::InvalidKmerSize(cfg.k as usize));
    }
    if seq.len() < k {
        return Ok(KmerIndex { k: cfg.k, seq_len: seq.len() as u64, map: HashMap::new() });
    }

    let cap_hint = (seq.len() - k + 1).min(1 << 20);
    let mut map: HashMap<u64, Vec<i64>> = HashMap::with_capacity_and_hasher(
        cap_hint, Default::default());

    let mask = if k == 32 { !0u64 } else { (1u64 << (2 * k)) - 1 };

    // Forward pass with a rolling k-mer value and an ambiguity counter.
    let mut v: u64 = 0;
    let mut bad: u32 = 0;
    for i in 0..seq.len() {
        let c = if cfg.include_lowercase { seq[i].to_ascii_uppercase() } else { seq[i] };
        match base2(c) {
            Some(bits) => { v = ((v << 2) | bits) & mask; }
            None => { bad += 1; v = (v << 2) & mask; }
        }
        if i >= k {
            let out_c = if cfg.include_lowercase { seq[i - k].to_ascii_uppercase() } else { seq[i - k] };
            if base2(out_c).is_none() { bad -= 1; }
        }
        if i + 1 >= k && bad == 0 {
            // `i + 1 - k` encodes `i - k + 1` without a `usize` underflow: at
            // `i == k - 1` (the first full k-mer) `i - k` would wrap around and
            // panic in debug builds / silently wrap in release ones.
            let pos = (i + 1 - k) as u64;
            map.entry(v).or_default().push(pos_encode_plus(pos));
        }
    }

    if cfg.both_strands {
        let rc = reverse_complement(seq);
        let mut v2: u64 = 0;
        let mut bad2: u32 = 0;
        for i in 0..rc.len() {
            match base2(rc[i]) {
                Some(bits) => { v2 = ((v2 << 2) | bits) & mask; }
                None => { bad2 += 1; v2 = (v2 << 2) & mask; }
            }
            if i >= k
                && base2(rc[i - k]).is_none() { bad2 -= 1; }
            if i + 1 >= k && bad2 == 0 {
                // `v2` is the k-mer read on the reverse-complement strand.
                // Canonicalise it to the *forward* k-mer it corresponds to
                // (its own reverse complement) before storing, so one lookup
                // key covers both strands — that is the documented contract of
                // `both_strands` and what `kmer_lookup` callers rely on.
                // Storing `v2` directly (as before) filed reverse hits under a
                // key that no forward query could ever produce.
                let fwd_kmer = reverse_complement(&u64_to_kmer(v2, cfg.k));
                let v_fwd = match kmer_to_u64(&fwd_kmer, 0, cfg.k) {
                    Some(v) => v,
                    // Cannot happen for a well-formed rc window; skip rather
                    // than silently filing the hit under the wrong key.
                    None => continue,
                };
                // The rc k-mer starts at `i - k + 1`; the forward interval it
                // reverse-complements starts at `seq.len() - i - 1`.
                let fwd = (seq.len() - i - 1) as u64;
                map.entry(v_fwd).or_default().push(pos_encode_minus(fwd));
            }
        }
    }

    for hits in map.values_mut() {
        hits.sort_unstable();
    }

    Ok(KmerIndex { k: cfg.k, seq_len: seq.len() as u64, map })
}

/// Look up a k-mer in the index, returning its sorted signed-position slice.
pub fn kmer_lookup<'a>(idx: &'a KmerIndex, kmer: &[u8]) -> Result<&'a [i64], PrimerError> {
    let k = idx.k as usize;
    if kmer.len() != k {
        return Err(PrimerError::InvalidKmerSize(kmer.len()));
    }
    match kmer_to_u64(kmer, 0, idx.k) {
        Some(v) => Ok(idx.map.get(&v).map(|v| v.as_slice()).unwrap_or(&[])),
        None => Ok(&[]),
    }
}

impl KmerIndex {
    pub fn total_hits(&self) -> u64 { self.map.values().map(|v| v.len() as u64).sum() }
    pub fn distinct_kmers(&self) -> usize { self.map.len() }
    pub fn decode_kmer(&self, v: u64) -> Vec<u8> { u64_to_kmer(v, self.k) }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn base2_roundtrip() {
        assert_eq!(base2(b'A'), Some(0));
        assert_eq!(base2(b'C'), Some(1));
        assert_eq!(base2(b'G'), Some(2));
        assert_eq!(base2(b'T'), Some(3));
        assert_eq!(base2(b'N'), None);
    }

    #[test]
    fn pack_unpack() {
        let s = b"ACGTACGT";
        let v = kmer_to_u64(s, 0, 8).unwrap();
        assert_eq!(u64_to_kmer(v, 8), s);
    }

    #[test]
    fn builds_and_looks_up() {
        let s = b"ACGTACGTACGTACGT";
        let cfg = KmerBuildConfig { k: 6, include_lowercase: true, both_strands: false };
        let idx = build_kmer_index(s, &cfg).unwrap();
        let hits = kmer_lookup(&idx, b"ACGTAC").unwrap();
        assert_eq!(hits, &[0i64, 4, 8]);
        assert!(kmer_lookup(&idx, b"NNNNNN").unwrap().is_empty());
        assert!(kmer_lookup(&idx, b"AAA").is_err());
    }

    #[test]
    fn both_strands_hits() {
        let s = b"AAAAAA";
        let cfg = KmerBuildConfig { k: 4, include_lowercase: true, both_strands: true };
        let idx = build_kmer_index(s, &cfg).unwrap();
        // 3 forward AAAA + 3 reverse (where reverse strand has TTTT which reverse-complements
        // to AAAA, so 6 hits for "AAAA")
        let fwd_hits = kmer_lookup(&idx, b"AAAA").unwrap();
        assert_eq!(fwd_hits.len(), 6);
    }

    #[test]
    fn ambiguous_bases_break_kmers() {
        let s = b"ACGTNNNACGT";
        let cfg = KmerBuildConfig { k: 4, ..Default::default() };
        let idx = build_kmer_index(s, &cfg).unwrap();
        assert_eq!(kmer_lookup(&idx, b"ACGT").unwrap(), &[0i64, 7]);
    }

    #[test]
    fn pos_encode_decode() {
        assert_eq!(pos_decode(pos_encode_plus(0)), (0, false));
        assert_eq!(pos_decode(pos_encode_plus(123)), (123, false));
        assert_eq!(pos_decode(pos_encode_minus(0)), (0, true));
        assert_eq!(pos_decode(pos_encode_minus(123)), (123, true));
    }

    #[test]
    fn rejects_bad_k() {
        assert!(build_kmer_index(b"AAA", &KmerBuildConfig { k: 0, ..Default::default() }).is_err());
        assert!(build_kmer_index(b"AAA", &KmerBuildConfig { k: 33, ..Default::default() }).is_err());
    }

    #[test]
    fn short_sequence_returns_empty() {
        let idx = build_kmer_index(b"AA", &KmerBuildConfig { k: 4, ..Default::default() }).unwrap();
        assert_eq!(idx.distinct_kmers(), 0);
    }
}
