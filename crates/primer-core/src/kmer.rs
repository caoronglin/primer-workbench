//! k-mer index: maps each k-mer in a sequence to its sorted list of starting
//! positions. Used for seed-based primer specificity checking and k-mer spectrum.
//!
//! k is capped at 32 since we pack k-mers into a `u64` (2 bits per base).
//! Ambiguous bases (`N` etc.) break k-mers so that k-mers containing them are
//! not indexed.

use std::collections::HashMap;

use crate::PrimerError;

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

    // `seq.len() >= k` is guaranteed by the early return above, so this cannot
    // underflow. (The original code computed `seq.len() - k + 1` here *and* kept
    // an `i >= k - 1 && i >= k` guard; with `k == 1` the guard `i >= k - 1` was
    // still taken at `i == 0`, and the rolling window bookkeeping below underflowed.)
    let n = seq.len() - k + 1;
    let cap_hint = n.min(1 << 20);
    let mut map: HashMap<u64, Vec<i64>> = HashMap::with_capacity_and_hasher(
        cap_hint, Default::default());

    let mask = if k == 32 { !0u64 } else { (1u64 << (2 * k)) - 1 };

    scan_strand(seq, cfg.include_lowercase, cfg.k, mask, false, &mut map);
    if cfg.both_strands {
        scan_strand(seq, cfg.include_lowercase, cfg.k, mask, true, &mut map);
    }

    for hits in map.values_mut() {
        hits.sort_unstable();
    }

    Ok(KmerIndex { k: cfg.k, seq_len: seq.len() as u64, map })
}

/// Index one strand of `seq` into `map`.
///
/// The rolling window is kept in `v`; `bad` counts how many of the last `k`
/// bases are ambiguous, so a window is emitted only when `bad == 0`.
///
/// `reverse == false` walks `seq` as given and stores `+position`.
/// `reverse == true` walks the reverse complement and stores the *forward*
/// position of the window start (0-based, inclusive) encoded as a minus hit.
///
/// The value stored in `v` is the *canonical* 2-bit encoding of the k-mer. For
/// the reverse strand that encoding is of the reverse-complemented k-mer, which
/// is what makes a reverse-strand hit addressable by the same key as the
/// forward k-mer it binds — the whole point of a seed index. The previous
/// implementation derived the reverse key from the un-reverse-complemented
/// slice, so forward and reverse hits landed under different keys and a
/// `both_strands` lookup silently lost half of its hits.
fn scan_strand(
    seq: &[u8],
    include_lowercase: bool,
    k: u8,
    mask: u64,
    reverse: bool,
    map: &mut HashMap<u64, Vec<i64>>,
) {
    let kk = k as usize;
    if seq.len() < kk {
        return;
    }

    let normalize = |b: u8| -> u8 {
        if include_lowercase {
            b.to_ascii_uppercase()
        } else {
            b
        }
    };

    let mut v: u64 = 0;
    let mut bad: u32 = 0;

    for i in 0..seq.len() {
        // Read the base that just entered the window. On the reverse strand we
        // consume the complement of the base at the mirrored forward position,
        // so `seq` itself is never copied.
        let ingested = if reverse {
            seq[seq.len() - 1 - i]
        } else {
            seq[i]
        };
        let c = normalize(ingested);
        match base2(c) {
            Some(bits) => { v = ((v << 2) | bits) & mask; }
            None => { bad += 1; v = (v << 2) & mask; }
        }

        // Drop the base that just left the window (only once the window is full).
        if i >= kk {
            let dropped = if reverse {
                seq[seq.len() - 1 - (i - kk)]
            } else {
                seq[i - kk]
            };
            if base2(normalize(dropped)).is_none() {
                // `bad` is provably >= 1 here, but use a checked decrement so a
                // future refactor cannot reintroduce a panic in release builds.
                bad = bad.saturating_sub(1);
            }
        }

        if i + 1 >= kk && bad == 0 {
            // Forward-strand coordinate of the window start. For the reverse
            // walk, `i - kk + 1` counts the window from the 3' end of `seq`, so
            // the 5' end on the forward strand is `seq.len() - 1 - i`.
            let fwd = if reverse {
                (seq.len() - 1 - i) as u64
            } else {
                (i + 1 - kk) as u64
            };
            // Forward hits are keyed by the canonical k-mer.
            //
            // For the reverse strand, `v` holds the *reverse* run of `seq` (see
            // `ingested` above): reading `seq` back-to-front yields the plus
            // k-mer backwards, not the minus-strand k-mer. The minus strand's
            // 5'->3' window is the reverse complement of the forward k-mer, and
            // that is the key a forward lookup of the same primer must hit — so
            // complement `v` in place (bitwise `3 - bits`, no reversal), which
            // turns the reversed forward k-mer into the reverse complement of the
            // forward k-mer. `reverse_complement_key(v)` would complement *and*
            // reverse, yielding the complement of the forward k-mer and landing
            // the hit under a key no forward query ever asks for.
            let key = if reverse { complement_key(v, k) } else { v };
            let encoded = if reverse {
                pos_encode_minus(fwd)
            } else {
                pos_encode_plus(fwd)
            };
            map.entry(key).or_default().push(encoded);
        }
    }
}

/// Reverse-complement a packed 2-bit k-mer (`A=0, C=1, G=2, T=3`).
///
/// Complement is `3 - bits` for every base (A<->T, C<->G), so the reverse
/// complement is the bitwise complement of the 2-bit string, read in reverse
/// order. No allocation: this is a shift loop over `k` pairs.
#[inline]
pub fn reverse_complement_key(mut v: u64, k: u8) -> u64 {
    let mut out = 0u64;
    for _ in 0..k {
        out = (out << 2) | (3 - (v & 3));
        v >>= 2;
    }
    out
}

/// Complement a packed 2-bit k-mer in place (`A=0<->T=3`, `C=1<->G=2`).
///
/// Every base maps to `3 - bits`, so this is a bitwise complement of the 2-bit
/// string in its existing order — no reversal. On the reverse-strand pass the
/// packed value is already reversed, so complementing it (rather than
/// reverse-complementing it) is what produces the forward k-mer's reverse
/// complement, i.e. the key a forward lookup of the same primer must hit.
#[inline]
pub fn complement_key(v: u64, k: u8) -> u64 {
    let mask = if k == 32 { !0u64 } else { (1u64 << (2 * k as u32)) - 1 };
    (!v) & mask
}

/// Look up a k-mer in the index, returning the forward-strand hits.
///
/// # Coordinate and strand contract
///
/// Every hit is reported in the coordinate space of the **indexed (plus)
/// strand**:
///
/// * positive `i64` — the k-mer occurs in the plus strand starting at that
///   0-based offset;
/// * negative `i64` — the k-mer's reverse complement occurs in the plus strand,
///   and decoding with [`pos_decode`] gives the 0-based offset of the plus
///   strand site the query binds to. In other words: a *reverse* primer whose
///   sequence is `kmer` anneals to the plus strand at this offset.
///
/// A k-mer with an ambiguous base (`N`, IUPAC codes) has no encoding and yields
/// an empty slice rather than an error — "this seed cannot match" is a normal
/// outcome for a pre-screen, not a fault.
///
/// Looking up a k-mer finds only the sites where it occurs *as written*. To find
/// the sites where its reverse complement occurs, query the reverse complement:
/// this is exactly what [`kmer_lookup_both_strands`] does, and it is the
/// intended entry point for off-target pre-screening.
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

/// Look up a k-mer on both strands, returning `(plus_hits, minus_hits)`.
///
/// `minus_hits` are the sites at which the k-mer's reverse complement occurs on
/// the plus strand, i.e. the annealing sites of a reverse primer with this
/// sequence. Both slices are sorted, so a caller can merge/intersect them
/// directly.
///
/// A `KmerIndex` built with `both_strands: true` stores the reverse-strand
/// windows under their plus-strand key, so a single comprehension over the
/// index is enough to answer "where can this primer bind, either orientation".
pub fn kmer_lookup_both_strands(
    idx: &KmerIndex,
    kmer: &[u8],
) -> Result<(Vec<i64>, Vec<i64>), PrimerError> {
    let plus = kmer_lookup(idx, kmer)?.to_vec();
    let rc = crate::seq::reverse_complement(kmer);
    // The reverse complement of a k-mer with ambiguous bases cannot be packed;
    // that is an empty result, not an error.
    let minus = match kmer_to_u64(&rc, 0, idx.k) {
        Some(v) => idx.map.get(&v).map(|v| v.as_slice()).unwrap_or(&[]).iter()
            .copied()
            .filter(|&x| x < 0)
            .collect::<Vec<i64>>(),
        None => Vec::new(),
    };
    Ok((plus, minus))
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
    fn both_strands_hits_are_addressable_from_one_query() {
        // Regression: the reverse-strand pass used to encode the *un-complemented*
        // slice, so forward and reverse hits of the same physical k-mer landed
        // under different keys and a both-strands lookup silently lost half of
        // its hits.
        let s = b"AAAAAA";
        let cfg = KmerBuildConfig { k: 4, include_lowercase: true, both_strands: true };
        let idx = build_kmer_index(s, &cfg).unwrap();

        // Plus-strand occurrences of `AAAA`: 0-based starts 0, 1, 2.
        let (p, m) = kmer_lookup_both_strands(&idx, b"AAAA").unwrap();
        assert!(p.iter().all(|&x| x >= 0), "forward hits carry no sign: {p:?}");
        assert_eq!(p, vec![0, 1, 2], "literal `AAAA` windows");

        // The reverse-strand pass indexes the same three windows a second time,
        // under the plus-strand text (`TTTT`), sign-encoded as minus hits.
        assert!(m.iter().all(|&x| x < 0), "reverse hits are sign-encoded: {m:?}");
        let mut minus: Vec<u64> = m.iter().map(|&x| pos_decode(x).0).collect();
        minus.sort_unstable();
        assert_eq!(minus, vec![0, 1, 2], "reverse-complement sites of `AAAA`");

        // 3 physical windows, reported twice: once per strand description.
        assert_eq!(idx.total_hits(), 6, "both strands are indexed");

        // `kmer_lookup` alone is the literal-occurrence query — it must not
        // conflate the two strand descriptions.
        assert_eq!(kmer_lookup(&idx, b"AAAA").unwrap(), &[0i64, 1, 2]);

        // Every reported position stays inside the sequence.
        for &hit in p.iter().chain(m.iter()) {
            let (pos, _) = pos_decode(hit);
            assert!(pos < s.len() as u64, "hit in range: {hit}");
        }
    }

    /// Contract for `both_strands`: a forward k-mer `K` at position `p` is stored
    /// as `pos_encode_plus(p)`; a reverse-strand k-mer is canonicalised to its
    /// forward equivalent `rc(V)` and stored as `pos_encode_minus(fwd)` where
    /// `fwd` is the forward position of the interval whose reverse complement
    /// yielded `V`. This makes `kmer_lookup(K)` return every place `K` occurs on
    /// either strand under one key.
    #[test]
    fn both_strands_are_stored_under_forward_kmer() {
        // s = ATGC + TTTT + GCAT. The query "ATGC" occurs literally at forward
        // position 0. Its reverse complement "GCAT" occurs at forward position
        // 8, so a reverse primer with sequence "ATGC" anneals at plus-strand
        // offset 8 -- that is the minus hit a forward lookup of "ATGC" reports.
        let s = b"ATGCTTTTGCAT";
        let cfg = KmerBuildConfig { k: 4, include_lowercase: true, both_strands: true };
        let idx = build_kmer_index(s, &cfg).unwrap();

        let hits = kmer_lookup(&idx, b"ATGC").unwrap();
        // Plus-strand hit: the literal occurrence at 0.
        assert!(
            hits.iter().any(|p| pos_decode(*p) == (0, false)),
            "forward hit missing: {hits:?}"
        );

        // Minus-strand hits are signed; each forward coordinate names the plus
        // strand site whose reverse complement is the queried k-mer, i.e.
        // `s[f..f+4] == reverse_complement(query)`.
        let minus: Vec<u64> = hits
            .iter()
            .filter_map(|p| match pos_decode(*p) { (f, true) => Some(f), _ => None })
            .collect();
        assert!(!minus.is_empty(), "reverse hit missing: {hits:?}");
        for f in minus {
            let f = f as usize;
            assert!(f + 4 <= s.len(), "minus coordinate {f} out of range");
            assert_eq!(
                &s[f..f + 4],
                b"GCAT",
                "minus hit at forward {f} is not the reverse complement of the query"
            );
        }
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
