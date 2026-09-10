"""BED compatibility facade.

The shared parser lives in :mod:`gff_parser`; it converts BED 0-based
half-open intervals to the application's 1-based closed feature coordinates.
"""
from .gff_parser import parse_annotation_file, parse_bed

__all__ = ["parse_bed", "parse_annotation_file"]
