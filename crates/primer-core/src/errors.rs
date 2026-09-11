//! Error types for primer-core.

use thiserror::Error;

/// Error type returned by fallible primer-core operations.
#[derive(Error, Debug)]
pub enum PrimerError {
    #[error("i/o error: {0}")]
    Io(#[from] std::io::Error),

    #[error("invalid FASTA at byte {offset}: {message}")]
    InvalidFasta { offset: u64, message: &'static str },

    #[error("region out of range on {seqid}: requested {requested} of length {length}")]
    OutOfRange { seqid: String, requested: u64, length: u64 },

    #[error("invalid k-mer size {0} (supported 1..=32)")]
    InvalidKmerSize(usize),

    #[error("invalid DNA base: 0x{0:02x}")]
    InvalidBase(u8),

    #[error("invalid FASTA header at byte {0}")]
    InvalidFastaHeader(usize),

    #[error("invalid nucleotide byte: {0}")]
    InvalidNucleotide(u8),

    #[cfg(feature = "gpu")]
    #[error("GPU init failed: {0}")]
    GpuInit(String),

    #[cfg(feature = "gpu")]
    #[error("GPU error: {0}")]
    Gpu(String),

    #[error("{0}")]
    Other(String),
}
