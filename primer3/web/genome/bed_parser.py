"""BED parser alias - delegates to gff_parser."""
from .gff_parser import parse_bed, parse_annotation_file

__all__ = ["parse_bed", "parse_annotation_file"]
