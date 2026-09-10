"""Genome module - FASTA parsing, indexing, ORF/CDS detection, promoter extraction."""
from .fasta_indexer import FastaIndexBackendError, index_fasta_with_backend
from .fasta_stream import (
    FastaIndex,
    FastaIndexEntry,
    index_fasta,
    index_source_matches,
    load_index,
    read_sequence,
    save_index,
    stream_sequences,
)
from .gff_parser import (
    build_interval_index,
    iter_annotation_file,
    parse_annotation_file,
    parse_bed,
    parse_gff3,
    parse_gtf,
    query_overlaps,
)
from .orf import reverse_complement, translate
from .promoter import PromoterRegion, build_primer_design_args, compute_promoter_region

__all__ = [
    "FastaIndex", "FastaIndexEntry", "index_fasta", "index_fasta_with_backend", "FastaIndexBackendError", "save_index", "load_index", "index_source_matches", "read_sequence", "stream_sequences",
    "reverse_complement", "translate",
    "iter_annotation_file", "parse_annotation_file", "parse_gff3", "parse_gtf", "parse_bed",
    "build_interval_index", "query_overlaps",
    "PromoterRegion", "compute_promoter_region", "build_primer_design_args",
]
