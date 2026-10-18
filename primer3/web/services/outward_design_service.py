"""Outward amplification on a circular template (deletion PCR / linearisation).

The geometry is `primer3/web/genome/circular.py`; this module is the part that
hands the retained backbone to the existing Primer3 runner and reports the pair
back on the original circle.

Three things this deliberately does not do:

* It does not infer circularity. The caller declares `operation`, and a linear
  template simply has no meaningful `[start, end)` to delete.
* It does not report the whole retained backbone as the product. Primer3 may
  place a binding site away from the window edge, so the amplicon is computed
  from where the oligos actually sit, and `covers_whole_backbone` says whether
  that happens to be everything.
* It does not reverse-complement the right oligo. Primer3's right primer is
  already reported 5'->3' in the orientation it should be ordered in, and a
  second flip would silently produce the wrong strand.

Primer3 is constrained with `SEQUENCE_PRIMER_PAIR_OK_REGION_LIST` rather than by
filtering its output afterwards. Post-filtering would report a "successful"
design that had thrown away most of the candidates, and a caller could not tell
the difference from one that genuinely had few options.
"""
from __future__ import annotations

import re
from typing import Any

from ..errors import ValidationError
from ..genome.circular import (
    AmbiguousDeletionError,
    plan_backbone,
    right_binding_to_half_open,
)
from ..schemas.cloning import (
    MAX_OUTWARD_SEQUENCE_LENGTH,
    OriginalSegment,
    OutwardDesignRequest,
    OutwardDesignResponse,
    OutwardPair,
    OutwardPrimer,
    OutwardTransformation,
)

_AMBIGUOUS_RE = re.compile(r"[NRYKMSWBDHVX]", re.IGNORECASE)
_COORDINATE_CONTRACT = (
    "backbone and segment coordinates are 0-based half-open; the circle's own cut range is "
    "canonical 0..L-1, and a wrapped amplicon is returned as two segments"
)

# The binding requires a list of four-value regions: left start/length,
# right start/length. Two separate two-value regions are not equivalent.
POSITION_CONSTRAINT_NOTE = "SEQUENCE_PRIMER_PAIR_OK_REGION_LIST (four-value windows); coordinates independently verified."


# The smallest product worth asking for. Below this the two windows cannot both
# hold an oligo, and a request for it is a geometry mistake rather than a search.
MIN_PRODUCT_LENGTH = 60


class OutwardDesignError(RuntimeError):
    """Primer3 could not produce a pair within the declared windows."""


def _clean_sequence(raw: str) -> str:
    cleaned = "".join(raw.split()).upper()
    if not cleaned:
        raise ValidationError("Sequence is empty after removing whitespace.")
    unexpected = sorted({base for base in cleaned if base not in "ACGTN"})
    if unexpected:
        raise ValidationError(f"Sequence contains bases outside ACGTN: {''.join(unexpected)}")
    return cleaned


def _reverse_complement(sequence: str) -> str:
    return sequence.translate(str.maketrans("ACGTN", "TGCAN"))[::-1]


def _left_binding_to_half_open(left_start: int, length: int) -> tuple[int, int]:
    """Convert the left primer's reported position to a half-open span.

    The two sides do not share a convention, and the difference is invisible
    until a design is checked against the template. Measured on a 540 bp
    backbone (seed 7), LEFT COORDS [275, 20]:
    `backbone[275:295] == PRIMER_LEFT_0.SEQUENCE` while `backbone[256:276]`
    does not — so the left coordinate is the 5' end and the span opens there.
    The same run shows RIGHT COORDS [390, 20] matching `backbone[371:391]` after
    reverse complement, so the right coordinate is the 3' end and needs the
    one-base adjustment `right_binding_to_half_open` makes.
    """
    if length < 1:
        raise OutwardDesignError(f"Primer length must be at least 1, got {length}.")
    return left_start, left_start + length


class OutwardDesignService:
    def __init__(self, runner_factory=None):
        # Injected so the geometry can be tested without a Primer3 process; the
        # production path uses the same pool the rest of the app designs with.
        self._runner_factory = runner_factory

    def _runner(self):
        if self._runner_factory is not None:
            return self._runner_factory()
        from ..primer3_adapter import get_runner

        return get_runner()
    def _resolve_sequence(self, request: OutwardDesignRequest, job=None) -> tuple[str, dict[str, Any]]:
        if request.sequence:
            return _clean_sequence(request.sequence), {"source": "pasted", "template_id": None, "seqid": None}

        from ..genome.fasta_stream import stream_sequences
        from ..repositories.upload_repository import get_upload_repository
        from .genome_service import get_genome_service

        genome_id = request.template_id
        info = get_genome_service().get_genome_info(genome_id)
        path = get_upload_repository().get_path(info.get("file_hash") or genome_id)
        if path is None:
            from ..errors import NotFoundError

            raise NotFoundError("Genome", genome_id)
        seqids = list(info.get("seqids") or [])
        wanted = request.seqid
        if wanted and seqids and wanted not in seqids:
            from ..errors import NotFoundError

            raise NotFoundError("Sequence", wanted)
        if not wanted and len(seqids) > 1:
            raise ValidationError(
                f"Template {genome_id} holds {len(seqids)} sequences ({', '.join(seqids[:5])}"
                f"{'...' if len(seqids) > 5 else ''}); pass seqid to choose one."
            )
        records = stream_sequences(path)
        try:
            for seqid, _description, chunks in records:
                if wanted and seqid != wanted:
                    # All records share the parser's file handle; drain skipped
                    # records before advancing, without retaining their sequence.
                    for _chunk in chunks:
                        if job:
                            job.cancellation_token.check()
                    continue
                parts = []
                length = 0
                for chunk in chunks:
                    if job:
                        job.cancellation_token.check()
                    length += len(chunk)
                    if length > MAX_OUTWARD_SEQUENCE_LENGTH:
                        raise ValidationError(f"Circular template exceeds {MAX_OUTWARD_SEQUENCE_LENGTH} bases.")
                    parts.append(chunk)
                if not wanted and not seqids:
                    # Metadata without `seqids` cannot prove the file holds one
                    # record. Peek at the next one: a second record means the
                    # caller must choose rather than silently get record #1.
                    second = next(records, None)
                    if second is not None:
                        second_seqid, _second_description, second_chunks = second
                        # Shared file handle: drain before raising so the record
                        # is consumed and the iterator is left consistent.
                        for _chunk in second_chunks:
                            if job:
                                job.cancellation_token.check()
                        raise ValidationError(
                            f"Template {genome_id} holds more than one sequence ({seqid}, {second_seqid}); "
                            "pass seqid to choose one."
                        )
                return _clean_sequence(b"".join(parts).decode("ascii", errors="replace")), {
                    "source": "template",
                    "template_id": genome_id,
                    "seqid": seqid,
                }
            from ..errors import NotFoundError

            raise NotFoundError("Sequence", wanted or genome_id)
        finally:
            # The record iterator owns the FASTA handle; close it on every path,
            # including the validation error raised while peeking.
            records.close()

    def design(self, request: OutwardDesignRequest, job=None) -> OutwardDesignResponse:
        if job:
            job.cancellation_token.check()
        sequence, source = self._resolve_sequence(request, job)
        try:
            plan = plan_backbone(
                sequence,
                operation=request.operation,
                start=request.start,
                end=request.end,
            )
        except AmbiguousDeletionError as exc:
            raise ValidationError(str(exc)) from exc
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        retained = plan.retained_length
        forward_window = min(request.forward_window, retained)
        reverse_window = min(request.reverse_window, retained)
        warnings: list[str] = []
        if _AMBIGUOUS_RE.search(sequence):
            warnings.append(
                "Template contains non-ACGT bases; binding sites that overlap them are not guaranteed."
            )

        if job:
            job.cancellation_token.check()
        pairs, rejected, product_range = self._design_pairs(request, plan, forward_window, reverse_window)
        if job:
            job.cancellation_token.check()
        covers = bool(pairs) and all(pair.amplicon_length == retained for pair in pairs)
        if not pairs:
            warnings.append(
                "No candidate pair fell inside the declared binding windows. Widen the windows or "
                "reconsider the cut position."
            )
        return OutwardDesignResponse(
            coordinate_system="0-based-half-open",
            source=source,
            transformation=OutwardTransformation(
                operation=plan.operation,
                rotation_origin=plan.rotation_origin,
                sequence_length=plan.sequence_length,
                deleted_length=plan.deleted_length,
                retained_length=retained,
                deleted_start=request.start,
                deleted_end=request.end if request.end is not None else request.start,
            ),
            pairs=pairs,
            rejected_candidates=rejected,
            position_constraint_enforced=True,
            position_constraint_note=POSITION_CONSTRAINT_NOTE,
            amplicon_covers_backbone=covers,
            product_size_range=f"{product_range[0]}-{product_range[1]}",
            warnings=warnings,
        )

    def _design_pairs(self, request: OutwardDesignRequest, plan, forward_window: int, reverse_window: int) -> tuple[list[OutwardPair], list[dict[str, Any]]]:
        retained = plan.retained_length
        # The product has to reach both ends of the backbone or it is not an
        # outward amplification of this circle. Primer3's own default size
        # range is an absolute window chosen for ordinary PCR, and on a 720 bp
        # backbone it happily returns a pair from the middle, which is a
        # different experiment. Narrowing the range to what the two declared
        # windows can cover is what puts the oligos at the ends; the caller can
        # still override it.
        if request.product_size_range.strip():
            # An explicit range stays the caller's decision; the engine reports
            # whether it can satisfy it.
            product_range = _parse_product_range(request.product_size_range)
        else:
            if retained < MIN_PRODUCT_LENGTH:
                # `max(retained - windows, MIN_PRODUCT_LENGTH)` would exceed the
                # retained length here, producing an inverted range that Primer3
                # rejects with an opaque syntax error. Reject it as a request
                # problem with the two remedies before the engine is asked.
                raise ValidationError(
                    f"Retained backbone is {retained} bp, shorter than the {MIN_PRODUCT_LENGTH} bp minimum "
                    "product length, so the default product-size range would be inverted. Shorten the "
                    "deletion to retain at least "
                    f"{MIN_PRODUCT_LENGTH} bp, or supply an explicit product_size_range."
                )
            product_range = [max(retained - forward_window - reverse_window, MIN_PRODUCT_LENGTH), retained]
        runner = self._runner()
        seq_args: dict[str, Any] = {
            "SEQUENCE_ID": "circular_outward",
            "SEQUENCE_TEMPLATE": plan.backbone,
            "PRIMER_TASK": "generic",
            "PRIMER_NUM_RETURN": request.num_return,
        }
        seq_args["PRIMER_PRODUCT_SIZE_RANGE"] = [product_range]
        for key, value in request.extra_args.items():
            seq_args[key] = value
        seq_args["SEQUENCE_PRIMER_PAIR_OK_REGION_LIST"] = [
            [0, forward_window, retained - reverse_window, reverse_window]
        ]
        try:
            result = runner.design_primers(seq_args, {})
        except Exception as exc:  # pragma: no cover - adapter failures are opaque by design
            raise OutwardDesignError(f"Primer3 could not design on the retained backbone: {exc}") from exc

        return self._read_pairs(request, plan, result, forward_window, reverse_window) + (product_range,)

    def _read_pairs(
        self,
        request: OutwardDesignRequest,
        plan,
        result: dict[str, Any],
        forward_window: int,
        reverse_window: int,
    ) -> tuple[list[OutwardPair], list[dict[str, Any]]]:
        backbone = plan.backbone
        retained = plan.retained_length
        lefts = result.get("PRIMER_LEFT") or []
        rights = result.get("PRIMER_RIGHT") or []
        pairs: list[OutwardPair] = []
        outside: list[dict[str, Any]] = []
        for index in range(min(len(lefts), len(rights), request.num_return)):
            left = lefts[index]
            right = rights[index]
            forward_start, forward_end = _left_binding_to_half_open(int(left["COORDS"][0]), int(left["COORDS"][1]))
            reverse_start, reverse_end = right_binding_to_half_open(int(right["COORDS"][0]), int(right["COORDS"][1]))
            forward_ok = _within(forward_start, forward_end, 0, forward_window)
            reverse_ok = _within(reverse_start, reverse_end, retained - reverse_window, retained)
            if not (forward_ok and reverse_ok) or forward_start < 0 or reverse_end > retained:
                raise OutwardDesignError("Primer3 returned a pair outside the declared binding windows.")

            forward_seq = backbone[forward_start:forward_end]
            reverse_seq = _reverse_complement(backbone[reverse_start:reverse_end])
            if (left.get("SEQUENCE") and left["SEQUENCE"] != forward_seq) or (
                right.get("SEQUENCE") and right["SEQUENCE"] != reverse_seq
            ):
                raise OutwardDesignError("Primer3 binding sequence does not match the reported coordinates.")
            forward = OutwardPrimer(
                strand="forward",
                backbone_start=forward_start,
                backbone_end=forward_end,
                original_segments=_segments(plan, forward_start, forward_end),
                annealing_seq=forward_seq,
                oligo=f"{request.forward_tail}{forward_seq}",
                tail=request.forward_tail,
                gc_percent=float(left.get("GC_PERCENT", 0.0)),
                tm=float(left.get("TM", 0.0)),
            )
            reverse = OutwardPrimer(
                strand="reverse",
                backbone_start=reverse_start,
                backbone_end=reverse_end,
                original_segments=_segments(plan, reverse_start, reverse_end),
                annealing_seq=reverse_seq,
                # Already 5'->3' as ordered: no second reverse complement.
                oligo=f"{request.reverse_tail}{reverse_seq}",
                tail=request.reverse_tail,
                gc_percent=float(right.get("GC_PERCENT", 0.0)),
                tm=float(right.get("TM", 0.0)),
            )
            pairs.append(
                OutwardPair(
                    pair_id=index,
                    forward=forward,
                    reverse=reverse,
                    amplicon_segments=_segments(plan, forward_start, reverse_end),
                    amplicon_length=reverse_end - forward_start,
                    retained_length=retained,
                    covers_whole_backbone=(reverse_end - forward_start) == retained,
                )
            )
        return pairs, outside


def _parse_product_range(raw: str) -> list[int]:
    """Parse a `min-max` product range into the pair of ints Primer3 wants.

    The engine takes `[[min, max]]`; passing the string through, or nesting a
    list inside a list, is rejected as a syntax error rather than coerced.
    """
    text = raw.strip()
    match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", text)
    if not match:
        raise OutwardDesignError(
            f"Product size range {text!r} is not a single min-max pair such as '400-600'."
        )
    low, high = int(match.group(1)), int(match.group(2))
    if low > high:
        raise OutwardDesignError(f"Product size range {text!r} is inverted.")
    return [low, high]


def _within(start: int, end: int, low: int, high: int) -> bool:
    return low <= start and end <= high


def _segments(plan, start: int, end: int) -> list[OriginalSegment]:
    return [
        OriginalSegment(start=left, end=right, length=right - left)
        for left, right in plan.map_to_original(start, end)
    ]
