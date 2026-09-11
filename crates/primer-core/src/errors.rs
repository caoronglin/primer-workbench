//! The single error type shared by every primer-core module.
//!
//! Historically this crate declared `PrimerError` twice — once here and once in
//! `lib.rs` — with disjoint variant sets. Because `fasta`/`kmer`/`orf`/`seq`
//! were never declared as modules, the duplication stayed invisible until the
//! modules were wired up, at which point the crate stopped compiling. There is
//! now exactly one definition, and it is this one.

use thiserror::Error;

/// Error type returned by fallible primer-core operations.
#[derive(Error, Debug)]
pub enum PrimerError {
    #[error("i/o error: {0}")]
    Io(#[from] std::io::Error),

    #[error("invalid FASTA at byte {offset}: {message}")]
    InvalidFasta { offset: u64, message: &'static str },

    #[error("invalid FASTA header at byte {0}")]
    InvalidFastaHeader(usize),

    /// A raw byte that is not a valid nucleotide/ambiguity code.
    ///
    /// Kept as a distinct variant from [`PrimerError::InvalidBase`] because the
    /// two are raised at different layers: this one rejects an input byte before
    /// any strand handling, while `InvalidBase` is raised by the sequence
    /// primitives once a base has been read.
    #[error("invalid nucleotide byte: {0}")]
    InvalidNucleotide(u8),

    #[error("region out of range on {seqid}: requested {requested} of length {length}")]
    OutOfRange { seqid: String, requested: u64, length: u64 },

    #[error("invalid k-mer size {0} (supported 1..=32)")]
    InvalidKmerSize(usize),

    #[error("invalid DNA base: 0x{0:02x}")]
    InvalidBase(u8),

    #[error("length mismatch: {left} vs {right}")]
    LengthMismatch { left: usize, right: usize },

    #[cfg(feature = "gpu")]
    #[error("GPU init failed: {0}")]
    GpuInit(String),

    #[cfg(feature = "gpu")]
    #[error("GPU error: {0}")]
    Gpu(String),

    #[error("{0}")]
    Other(String),
}

/// Convenience alias used throughout the crate.
pub type Result<T> = std::result::Result<T, PrimerError>;
