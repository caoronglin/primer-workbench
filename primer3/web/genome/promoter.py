"""Promoter region extraction from CDS features."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from ..errors import ValidationError
from ..primer3_args import validate_raw_primer3_args

logger = logging.getLogger(__name__)


@dataclass
class PromoterRegion:
    """A promoter region to design primers in."""
    genome_id: str
    seqid: str
    start: int  # 1-based inclusive
    end: int    # 1-based inclusive
    strand: str
    cds_start: int  # Original CDS start
    cds_end: int    # Original CDS end
    upstream_bp: int
    downstream_bp: int
    sequence: str = ""
    actual_upstream: int | None = None
    actual_downstream: int | None = None
    truncated: bool = False

    @property
    def length(self) -> int:
        return self.end - self.start + 1


def compute_promoter_region(
    seqid: str,
    cds_start: int,
    cds_end: int,
    strand: str,
    upstream: int = 2000,
    downstream: int = 200,
    seq_length: int | None = None,
) -> PromoterRegion:
    """Compute promoter region coordinates based on CDS position and strand.

    For + strand: promoter is [cds_start - upstream, cds_start + downstream - 1]
    For - strand: promoter is [cds_end - downstream + 1, cds_end + upstream]

    Coordinates are 1-based inclusive, clamped to sequence bounds if seq_length provided.
    """
    if strand == "+":
        p_start = cds_start - upstream
        p_end = cds_start + downstream - 1
    elif strand == "-":
        p_start = cds_end - downstream + 1
        p_end = cds_end + upstream
    else:
        # Unknown strand, treat as +
        p_start = cds_start - upstream
        p_end = cds_start + downstream - 1

    requested_start, requested_end = p_start, p_end
    # Clamp to valid coordinates
    if seq_length is not None:
        p_start = max(1, p_start)
        p_end = min(seq_length, p_end)
    else:
        p_start = max(1, p_start)
        p_end = max(p_start, p_end)

    if p_start >= p_end:
        raise ValidationError(
            f"Invalid promoter region: start ({p_start}) >= end ({p_end}). "
            f"Check that CDS coordinates and upstream/downstream ranges are valid."
        )

    if strand == "-":
        actual_upstream = max(0, p_end - cds_end)
        actual_downstream = max(0, cds_end - p_start + 1)
    else:
        actual_upstream = max(0, cds_start - p_start)
        actual_downstream = max(0, p_end - cds_start + 1)
    return PromoterRegion(
        genome_id="",
        seqid=seqid,
        start=p_start,
        end=p_end,
        strand=strand,
        cds_start=cds_start,
        cds_end=cds_end,
        upstream_bp=actual_upstream,
        downstream_bp=actual_downstream,
        actual_upstream=actual_upstream,
        actual_downstream=actual_downstream,
        truncated=(requested_start != p_start or requested_end != p_end),
    )


def build_primer_design_args(region: PromoterRegion, design_params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build Primer3 SEQUENCE_* and PRIMER_* args for promoter primer design.

    The target region is placed at the 3' end of the extracted sequence so that
    primers are designed to flank/overlap the transcription start site appropriately.
    """
    seq_args = {
        "SEQUENCE_ID": f"promoter_{region.seqid}:{region.cds_start}-{region.cds_end}_{region.strand}",
        "SEQUENCE_TEMPLATE": region.sequence,
    }

    # Set included region to the full extracted region
    seq_args["SEQUENCE_INCLUDED_REGION"] = [0, region.length]

    # Target around the CDS start (where polymerase should bind)
    # Put target at position [upstream_bp - 50, upstream_bp + 50] relative to template
    if region.strand == "+":
        target_start = max(0, region.upstream_bp - 50)
        target_len = min(region.length - target_start, 100)
    else:
        # On - strand, the CDS end is the "start" in promoter terms
        target_start = max(0, region.downstream_bp - 50)
        target_len = min(region.length - target_start, 100)

    seq_args["SEQUENCE_TARGET"] = [target_start, target_len]

    # Default product size for promoter: 200-800 bp (covers proximal promoter)
    global_args = {
        "PRIMER_PRODUCT_SIZE_RANGE": [[150, 800]],
        "PRIMER_NUM_RETURN": 3,
        "PRIMER_OPT_SIZE": 22,
        "PRIMER_MIN_SIZE": 18,
        "PRIMER_MAX_SIZE": 28,
        "PRIMER_OPT_TM": 60.0,
        "PRIMER_MIN_TM": 57.0,
        "PRIMER_MAX_TM": 63.0,
        "PRIMER_MIN_GC": 30.0,
        "PRIMER_MAX_GC": 70.0,
    }

    if design_params:
        # Reuse the shared raw-argument guard so a promoter request rejects the
        # same caller-controlled keys (file paths/libraries, raw region tags,
        # lowercase typos) that /api/v1/design already rejects.
        try:
            validate_raw_primer3_args(design_params, context="global_args")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        global_args.update(design_params)

    return {"seq_args": seq_args, "global_args": global_args}
