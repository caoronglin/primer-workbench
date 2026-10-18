"""Outward amplification geometry on a circular template.

Deletion PCR and linearisation both start from the same move: put the cut where
the retained backbone begins, read the circle from there, and design an ordinary
F/R pair on what is left. That turns a circular problem into a linear one, and
it is the linear Primer3 path — unchanged, no second design engine.

The part that has to be exactly right is the way back. A primer picked near the
end of the backbone corresponds to bases near the start of the original circle,
and any interval that crosses the rotation origin is genuinely two intervals on
the circle. Reporting it as one interval would put a primer at a coordinate
that does not exist in the user's plasmid, so the split is explicit here rather
than something the UI has to reconstruct.

Everything is 0-based half-open. The circle's own legal cut range is canonical
0..L-1, so a half-open end of L appears on the backbone (where the rotation put
the origin at the far end) and never on the circle itself.
"""
from dataclasses import dataclass
from typing import Literal

# A retained backbone shorter than this cannot host a primer pair with any room
# to move, so the request is rejected instead of returning an empty result that
# reads like "no primers found". This is a usability floor for the retained
# *template*, not a scientific criterion and not a Primer3 default: Primer3's own
# `PRIMER_MIN_SIZE` still decides the oligo lengths.
MIN_RETAINED_LENGTH = 40


class AmbiguousDeletionError(ValueError):
    """Raised when a delete request could mean "nothing" or "everything".

    A full-length delete and a zero-length delete share the same endpoints on a
    circle. Opening a plasmid end to end is a real operation, but it goes
    through `linearize` with an explicit breakpoint so the intent is written
    down rather than inferred.
    """


@dataclass(frozen=True)
class BackbonePlan:
    """The retained backbone and everything needed to map back onto the circle."""

    operation: Literal["delete", "linearize"]
    sequence_length: int
    rotation_origin: int
    deleted_length: int
    retained_length: int
    rotation: str
    backbone: str

    def map_to_original(self, start: int, end: int) -> list[tuple[int, int]]:
        """Map a half-open backbone interval back to the original circle.

        Returns one segment, or two when the interval crosses the circle's
        origin. A two-segment answer is not a failure; it is the truth about a
        circle, and the caller must present it as segments rather than as one
        chromosome_start/chromosome_end pair.
        """
        if not 0 <= start <= end <= self.retained_length:
            raise ValueError(
                f"Backbone interval [{start}, {end}) is outside the retained length {self.retained_length}."
            )
        span = end - start
        mapped_start = (self.rotation_origin + start) % self.sequence_length
        if mapped_start + span <= self.sequence_length:
            return [(mapped_start, mapped_start + span)]
        return [(mapped_start, self.sequence_length), (0, mapped_start + span - self.sequence_length)]


def rotate(sequence: str, origin: int) -> str:
    """Return the sequence read from `origin` onwards, wrapping at the end."""
    length = len(sequence)
    if not 0 <= origin <= length:
        raise ValueError(f"Rotation origin {origin} is outside 0..{length}.")
    if origin == 0:
        return sequence
    return sequence[origin:] + sequence[:origin]


def right_binding_to_half_open(right_start: int, length: int) -> tuple[int, int]:
    """Convert Primer3's right-primer position to a half-open span.

    Primer3 reports the right primer as an inclusive 3' end position; the binding
    span is the last `length` bases up to and including it, so it opens one base
    before that position and closes one past it.
    """
    if length < 1:
        raise ValueError(f"Right primer length must be at least 1, got {length}.")
    start = right_start - length + 1
    if start < 0:
        raise ValueError(
            f"Right primer at {right_start} with length {length} runs off the 5' end of the template."
        )
    return start, right_start + 1


def plan_backbone(
    sequence: str,
    *,
    operation: Literal["delete", "linearize"],
    start: int,
    end: int | None = None,
) -> BackbonePlan:
    """Build the retained backbone for a deletion or a linearisation.

    `delete` removes the clockwise interval `[start, end)`; the backbone begins
    where the deletion ends, so the rotation origin is `end`. `linearize` opens
    the circle at `start` and keeps everything.
    """
    length = len(sequence)
    if length < MIN_RETAINED_LENGTH:
        raise ValueError(f"Circular template must be at least {MIN_RETAINED_LENGTH} bases, got {length}.")
    if not 0 <= start < length:
        raise ValueError(f"Circular coordinate {start} is outside the canonical range 0..{length - 1}.")

    if operation == "linearize":
        if end is not None:
            raise ValueError("linearize takes a single breakpoint; it does not take an interval.")
        rotation = rotate(sequence, start)
        return BackbonePlan(
            operation="linearize",
            sequence_length=length,
            rotation_origin=start,
            deleted_length=0,
            retained_length=length,
            rotation=rotation,
            backbone=rotation,
        )

    if operation != "delete":
        raise ValueError(f"Unsupported circular operation: {operation!r}")
    if end is None:
        raise ValueError("delete requires both start and end.")
    if end < 0:
        raise ValueError(f"Circular coordinate {end} must not be negative.")
    if end > length:
        # `end` is the half-open far end of the deleted run on the linear
        # spelling, so it may sit exactly at the template length (the end of the
        # circle, rotation origin 0) but never past it. Folding a multi-lap
        # request through `(end - start) % length` would silently delete a
        # different interval and echo back an end that is not on the circle.
        raise ValueError(
            f"Circular coordinate {end} is outside the canonical range 0..{length - 1}; "
            f"the half-open end may equal the template length {length} to mean the end of the circle."
        )

    # Within the canonical range, coincident endpoints are compared modulo L:
    # `start == end` means either nothing or the whole molecule.
    deleted = (end - start) % length
    if deleted == 0:
        raise AmbiguousDeletionError(
            "Deletion endpoints coincide on the circle: this could mean deleting nothing or the whole "
            "molecule. Use operation=linearize with a breakpoint to open the circle."
        )
    retained = length - deleted
    if retained < MIN_RETAINED_LENGTH:
        raise ValueError(
            f"Deletion leaves {retained} bases, too short to host a primer pair; nothing to design on."
        )
    rotation = rotate(sequence, end % length)
    return BackbonePlan(
        operation="delete",
        sequence_length=length,
        rotation_origin=end % length,
        deleted_length=deleted,
        retained_length=retained,
        rotation=rotation,
        backbone=rotation[:retained],
    )
