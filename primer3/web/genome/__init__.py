"""Genome module - FASTA parsing, indexing, ORF/CDS detection, promoter extraction."""
from .fasta_stream import (
    FastaIndex, FastaIndexEntry, index_fasta, save_index, load_index, read_sequence,
)
from .orf import find_orfs, reverse_complement, translate
from .gff_parser import parse_annotation_file, parse_gff3, parse_gtf, parse_bed, build_interval_index, query_overlaps
from .promoter import PromoterRegion, compute_promoter_region, build_primer_design_args

__all__ = [
    "FastaIndex", "FastaIndexEntry", "index_fasta", "save_index", "load_index", "read_sequence",
    "find_orfs", "reverse_complement", "translate",
    "parse_annotation_file", "parse_gff3", "parse_gtf", "parse_bed",
    "build_interval_index", "query_overlaps",
    "PromoterRegion", "compute_promoter_region", "build_primer_design_args",
]
