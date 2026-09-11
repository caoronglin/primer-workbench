//! Streaming FASTA parser and `.fai`-style random-access index.
//!
//! The index stores per reference: name/description, length, byte offset of
//! sequence data (right after header newline), line width (bases per line
//! excluding newline) and line bytes (bases per line including newline).
//! This matches samtools `.fai` and allows random access to subregions without
//! loading the full file into memory.

use std::collections::HashMap;
use std::fs::File;
use std::io::{BufReader, Read, Seek, SeekFrom};
use std::path::Path;

use crate::PrimerError;

/// One entry in a FASTA index.
#[derive(Debug, Clone, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(serde::Serialize, serde::Deserialize))]
pub struct FastaIndexEntry {
    pub seqid: String,
    pub description: String,
    pub length: u64,
    /// Byte offset of the start of the first sequence line (after header nl).
    pub offset: u64,
    pub line_width: u64,
    pub line_bytes: u64,
    /// True when every full line of this record carries exactly `line_width`
    /// bases, i.e. the stored geometry can be trusted for O(1) random access.
    ///
    /// A valid FASTA record may start with a short sequence line followed by
    /// longer ones. Deriving offsets from the *first* line then reads the wrong
    /// bases (and can run past the record into the next one), so such records are
    /// flagged here and read through the sequential fallback instead.
    #[cfg_attr(feature = "serde", serde(default = "default_true"))]
    pub uniform_line_width: bool,
}

/// serde default for [`FastaIndexEntry::uniform_line_width`].
///
/// Older `fasta_index.json` sidecars predate the field; their geometry was
/// produced by the same first-line rule, so `true` preserves the previous
/// behaviour for already-indexed files.
#[cfg(feature = "serde")]
fn default_true() -> bool { true }
#[cfg(not(feature = "serde"))]
#[allow(dead_code)]
fn default_true() -> bool { true }

/// Full FASTA index.
#[derive(Debug, Clone, Default)]
#[cfg_attr(feature = "serde", derive(serde::Serialize, serde::Deserialize))]
pub struct FastaIndex {
    pub entries: HashMap<String, FastaIndexEntry>,
    #[cfg_attr(feature = "serde", serde(default))]
    pub path: Option<String>,
}

impl FastaIndex {
    pub fn new() -> Self { Self::default() }
    pub fn sequence_count(&self) -> usize { self.entries.len() }
    pub fn total_length(&self) -> u64 { self.entries.values().map(|e| e.length).sum() }
    pub fn seqids(&self) -> Vec<String> { self.entries.keys().cloned().collect() }
    pub fn get_entry(&self, seqid: &str) -> Option<&FastaIndexEntry> { self.entries.get(seqid) }
}

/// A parsed FASTA record (views into the source buffer).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FastaRecord<'a> {
    pub seqid: &'a str,
    pub description: &'a str,
    pub seq: &'a [u8],
}

/// Parse a FASTA-formatted byte buffer into records.
pub fn parse_fasta(data: &[u8]) -> Result<Vec<FastaRecord<'_>>, PrimerError> {
    let mut records = Vec::new();
    let mut pos = 0usize;
    let len = data.len();

    // Skip leading blanks.
    while pos < len {
        match data[pos] {
            b'>' => break,
            b'\n' | b'\r' => pos += 1,
            _ => return Err(PrimerError::InvalidFasta {
                offset: pos as u64, message: "expected '>' to start a FASTA record",
            }),
        }
    }
    while pos < len {
        if data[pos] != b'>' {
            return Err(PrimerError::InvalidFasta {
                offset: pos as u64, message: "expected '>' at start of record",
            });
        }
        pos += 1; // consume '>'
        let header_start = pos;
        while pos < len && data[pos] != b'\n' && data[pos] != b'\r' { pos += 1; }
        let header_end = pos;
        if pos < len && data[pos] == b'\r' { pos += 1; }
        if pos < len && data[pos] == b'\n' { pos += 1; }

        let header = trim_ascii_end(&data[header_start..header_end]);
        let (seqid_b, desc_b) = split_first_whitespace(header);
        let seqid = std::str::from_utf8(seqid_b).map_err(|_| PrimerError::InvalidFasta {
            offset: header_start as u64, message: "seqid is not valid UTF-8",
        })?;
        let description = std::str::from_utf8(desc_b).map_err(|_| PrimerError::InvalidFasta {
            offset: header_start as u64, message: "description is not valid UTF-8",
        })?;

        let seq_start = pos;
        while pos < len && data[pos] != b'>' { pos += 1; }
        let seq = &data[seq_start..pos];
        records.push(FastaRecord { seqid, description, seq });
    }
    Ok(records)
}

/// Strip whitespace/newlines from a sequence slice and uppercase ACGT.
pub fn clean_sequence(seq: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(seq.len());
    for &b in seq {
        if b == b' ' || b == b'\t' || b == b'\n' || b == b'\r' { continue; }
        out.push(b.to_ascii_uppercase());
    }
    out
}

/// Count non-whitespace bases.
#[inline]
pub fn seq_len_ignoring_ws(seq: &[u8]) -> u64 {
    let mut n = 0u64;
    for &b in seq {
        if b != b' ' && b != b'\t' && b != b'\n' && b != b'\r' { n += 1; }
    }
    n
}

/// Build an index from an in-memory FASTA buffer.
pub fn build_index_from_bytes(data: &[u8], source_path: Option<String>) -> Result<FastaIndex, PrimerError> {
    let mut index = FastaIndex { entries: HashMap::new(), path: source_path };
    let mut pos = 0usize;
    let len = data.len();

    while pos < len {
        while pos < len && (data[pos] == b'\n' || data[pos] == b'\r') { pos += 1; }
        if pos >= len { break; }
        if data[pos] != b'>' {
            return Err(PrimerError::InvalidFasta {
                offset: pos as u64, message: "expected '>' at start of record",
            });
        }
        pos += 1;
        let header_start = pos;
        while pos < len && data[pos] != b'\n' && data[pos] != b'\r' { pos += 1; }
        let header = trim_ascii_end(&data[header_start..pos]);
        if pos < len && data[pos] == b'\r' { pos += 1; }
        if pos < len && data[pos] == b'\n' { pos += 1; }

        let (seqid_b, desc_b) = split_first_whitespace(header);
        let seqid = std::str::from_utf8(seqid_b)
            .map_err(|_| PrimerError::InvalidFasta { offset: header_start as u64, message: "seqid not UTF-8" })?
            .to_string();
        let description = std::str::from_utf8(desc_b)
            .map_err(|_| PrimerError::InvalidFasta { offset: header_start as u64, message: "description not UTF-8" })?
            .to_string();

        let seq_offset = pos as u64;
        let mut length: u64 = 0;
        let mut line_width: u64 = 0;
        let mut line_bytes: u64 = 0;
        let mut first_line = true;
        let mut uniform_line_width = true;
        let mut prev_bases: Option<u64> = None;

        while pos < len && data[pos] != b'>' {
            let line_start = pos;
            let mut bases_in_line: u64 = 0;
            while pos < len && data[pos] != b'\n' && data[pos] != b'\r' {
                if data[pos] != b' ' && data[pos] != b'\t' {
                    length += 1;
                    bases_in_line += 1;
                }
                pos += 1;
            }
            if pos < len && data[pos] == b'\r' { pos += 1; }
            if pos < len && data[pos] == b'\n' { pos += 1; }
            if first_line {
                line_width = bases_in_line;
                line_bytes = (pos - line_start) as u64;
                first_line = false;
            } else if let Some(prev) = prev_bases {
                // Every line except the final one must be full width for the
                // single-line geometry to hold.
                if prev != line_width {
                    uniform_line_width = false;
                }
            }
            prev_bases = Some(bases_in_line);
        }
        // A record whose first sequence line is empty while the sequence is not
        // cannot be indexed by line geometry either.
        if line_width == 0 && length > 0 {
            uniform_line_width = false;
        }

        index.entries.insert(seqid.clone(), FastaIndexEntry {
            seqid, description, length, offset: seq_offset, line_width, line_bytes,
            uniform_line_width,
        });
    }
    Ok(index)
}

/// Build a FASTA index from a file on disk.
pub fn index_fasta<P: AsRef<Path>>(path: P) -> Result<FastaIndex, PrimerError> {
    let p = path.as_ref();
    let data = std::fs::read(p)?;
    build_index_from_bytes(&data, Some(p.to_string_lossy().into_owned()))
}

/// Read `[start..end)` (0-based, end-exclusive, *base coordinates*) from a FASTA
/// file using its index entry. Output is whitespace-stripped and uppercase.
pub fn read_sequence_region<P: AsRef<Path>>(
    path: P,
    entry: &FastaIndexEntry,
    start: u64,
    end: u64,
) -> Result<Vec<u8>, PrimerError> {
    let end = if end == 0 || end > entry.length { entry.length } else { end };
    let start = start.min(entry.length);
    if start >= end { return Ok(Vec::new()); }

    let f = File::open(path.as_ref())?;
    let mut rdr = BufReader::new(f);

    if !(entry.uniform_line_width && entry.line_width > 0 && entry.line_bytes > 0) {
        return read_region_sequential(&mut rdr, entry, start, end);
    }

    let start_line = start / entry.line_width;
    let start_in_line = start % entry.line_width;
    let end_line = (end - 1) / entry.line_width;
    let end_in_line = (end - 1) % entry.line_width + 1;
    // Checked arithmetic: a stale/inconsistent index must not panic (debug) or
    // wrap (release) into a bogus seek offset.
    let (Some(start_byte), Some(end_byte)) = (
        start_line
            .checked_mul(entry.line_bytes)
            .and_then(|v| v.checked_add(entry.offset))
            .and_then(|v| v.checked_add(start_in_line)),
        end_line
            .checked_mul(entry.line_bytes)
            .and_then(|v| v.checked_add(entry.offset))
            .and_then(|v| v.checked_add(end_in_line)),
    ) else {
        return read_region_sequential(&mut rdr, entry, start, end);
    };
    let Some(n) = end_byte.checked_sub(start_byte) else {
        return read_region_sequential(&mut rdr, entry, start, end);
    };

    rdr.seek(SeekFrom::Start(start_byte))?;
    let mut buf = vec![0u8; n as usize];
    if rdr.read_exact(&mut buf).is_err() {
        // The file changed (or was truncated) since it was indexed. Returning
        // short/garbage data here would be silent corruption.
        return Err(PrimerError::OutOfRange {
            seqid: entry.seqid.clone(),
            requested: end,
            length: entry.length,
        });
    }
    let cleaned: Vec<u8> = buf.into_iter()
        .filter(|b| !matches!(b, b'\r' | b'\n' | b' ' | b'\t'))
        .map(|b| b.to_ascii_uppercase())
        .collect();
    Ok(cleaned)
}

/// Sequential fallback for records whose line geometry cannot be trusted
/// (non-uniform line widths) or whose fast-path offsets would be inconsistent.
fn read_region_sequential<R: Read + Seek>(
    rdr: &mut R,
    entry: &FastaIndexEntry,
    start: u64,
    end: u64,
) -> Result<Vec<u8>, PrimerError> {
    rdr.seek(SeekFrom::Start(entry.offset))?;
    let mut out = Vec::with_capacity((end - start) as usize);
    let mut pos: u64 = 0;
    let mut line = Vec::with_capacity(4096);
    loop {
        line.clear();
        let n = read_until_newline(rdr, &mut line)?;
        if n == 0 { break; }
        if line.first() == Some(&b'>') { break; }
        if line.last() == Some(&b'\n') { line.pop(); }
        if line.last() == Some(&b'\r') { line.pop(); }
        let clean: Vec<u8> = line.iter().copied()
            .filter(|b| !matches!(b, b' ' | b'\t'))
            .map(|b| b.to_ascii_uppercase())
            .collect();
        let ll = clean.len() as u64;
        if pos + ll > start {
            let s = start.saturating_sub(pos) as usize;
            let e = (end - pos).min(ll) as usize;
            if s < e { out.extend_from_slice(&clean[s..e]); }
        }
        pos += ll;
        // Stop once the requested interval is covered, and never read past the
        // indexed record length (guards against a file that grew since indexing).
        if pos >= end || pos >= entry.length { break; }
    }
    Ok(out)
}

fn read_until_newline<R: Read>(r: &mut R, buf: &mut Vec<u8>) -> Result<usize, PrimerError> {
    let mut total = 0usize;
    let mut byte = [0u8; 1];
    loop {
        let n = r.read(&mut byte)?;
        if n == 0 { break; }
        buf.push(byte[0]);
        total += 1;
        if byte[0] == b'\n' { break; }
    }
    Ok(total)
}

fn trim_ascii_end(b: &[u8]) -> &[u8] {
    let mut end = b.len();
    while end > 0 {
        let c = b[end - 1];
        if c == b' ' || c == b'\t' { end -= 1; } else { break; }
    }
    &b[..end]
}

fn split_first_whitespace(b: &[u8]) -> (&[u8], &[u8]) {
    for (i, &c) in b.iter().enumerate() {
        if c == b' ' || c == b'\t' {
            let mut j = i + 1;
            while j < b.len() && (b[j] == b' ' || b[j] == b'\t') { j += 1; }
            return (&b[..i], &b[j..]);
        }
    }
    (b, &b[b.len()..])
}

#[cfg(test)]
mod tests {
    use super::*;

    const SAMPLE: &[u8] = br#">seq1 first sequence
ACGTACGT
ACGTACGT
ACGT
>seq2
GGGG
CCCC
>seq3 with spaces GAGT TTTC
AAAAAAAAAAAAAAAAAAAA
"#;

    #[test]
    fn parses_records() {
        let recs = parse_fasta(SAMPLE).unwrap();
        assert_eq!(recs.len(), 3);
        assert_eq!(recs[0].seqid, "seq1");
        assert_eq!(recs[0].description, "first sequence");
        assert_eq!(recs[1].seqid, "seq2");
        assert_eq!(recs[1].description, "");
        assert_eq!(recs[2].seqid, "seq3");
    }

    #[test]
    fn clean_seq() {
        assert_eq!(clean_sequence(b"ACG T\r\nACGT\n"), b"ACGTACGT");
    }

    #[test]
    fn builds_index() {
        let idx = build_index_from_bytes(SAMPLE, None).unwrap();
        assert_eq!(idx.sequence_count(), 3);
        assert_eq!(idx.get_entry("seq1").unwrap().length, 20);
        assert_eq!(idx.get_entry("seq2").unwrap().length, 8);
        assert_eq!(idx.get_entry("seq3").unwrap().length, 20);
        assert_eq!(idx.get_entry("seq1").unwrap().line_width, 8);
    }

    #[test]
    fn file_backed_region() {
        let dir = std::env::temp_dir();
        let p = dir.join("primer_core_fasta_test.fa");
        std::fs::write(&p, SAMPLE).unwrap();
        let idx = build_index_from_bytes(SAMPLE, None).unwrap();
        let s1 = idx.get_entry("seq1").unwrap();
        assert_eq!(
            read_sequence_region(&p, s1, 0, 0).unwrap(),
            b"ACGTACGTACGTACGTACGT"
        );
        // `[start..end)` is end-exclusive, so 4..12 is exactly 8 bases.
        assert_eq!(read_sequence_region(&p, s1, 4, 12).unwrap(), b"ACGTACGT");
        let s2 = idx.get_entry("seq2").unwrap();
        assert_eq!(read_sequence_region(&p, s2, 0, 0).unwrap(), b"GGGGCCCC");
        assert_eq!(read_sequence_region(&p, s2, 2, 6).unwrap(), b"GGCC");
        let s3 = idx.get_entry("seq3").unwrap();
        assert_eq!(read_sequence_region(&p, s3, 0, 0).unwrap().len(), 20);
        let _ = std::fs::remove_file(&p);
    }

    #[test]
    fn handles_crlf() {
        let data = b"\r\n\r\n>X\r\nACGT\r\nGGGG\r\n>Y desc\r\nAA\n";
        let idx = build_index_from_bytes(data, None).unwrap();
        assert_eq!(idx.get_entry("X").unwrap().length, 8);
        assert_eq!(idx.get_entry("Y").unwrap().length, 2);
    }

    #[test]
    fn detects_non_uniform_line_width() {
        // First sequence line shorter than the wrapped body: valid FASTA, but the
        // single-line-width geometry would read the wrong bases, so the builder
        // must flag the record and the reader must fall back to sequential scan.
        let data = b">s
AC
GTACGT
ACGTACGT
";
        let idx = build_index_from_bytes(data, None).unwrap();
        let e = idx.get_entry("s").unwrap();
        assert_eq!(e.length, 16); // 2 + 6 + 8
        assert!(!e.uniform_line_width, "non-uniform record must be flagged");

        let p = std::env::temp_dir().join("primer_core_nonuniform.fa");
        std::fs::write(&p, data).unwrap();
        assert_eq!(read_sequence_region(&p, e, 0, 0).unwrap(), b"ACGTACGTACGTACGT");
        assert_eq!(read_sequence_region(&p, e, 2, 10).unwrap(), b"GTACGTAC");
        let _ = std::fs::remove_file(&p);

        // A record with only a short *final* line stays indexable.
        let uniform = b">u
ACGT
ACGT
AC
";
        let idx2 = build_index_from_bytes(uniform, None).unwrap();
        assert!(idx2.get_entry("u").unwrap().uniform_line_width);
    }

    #[test]
    fn rejects_junk() {
        assert!(parse_fasta(b"not a fasta\n>X\nA").is_err());
    }

    #[test]
    fn split_ws() {
        assert_eq!(split_first_whitespace(b"abc def"), (&b"abc"[..], &b"def"[..]));
        assert_eq!(split_first_whitespace(b"abc   def"), (&b"abc"[..], &b"def"[..]));
        assert_eq!(split_first_whitespace(b"abc"), (&b"abc"[..], &b""[..]));
    }
}
