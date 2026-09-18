"""Sequence operation endpoints."""

from fastapi import APIRouter, File, UploadFile

from ...errors import ValidationError
from ...input_limits import enforce_text_length
from ...services.sequence_service import get_sequence_service
from ...upload_limits import read_upload_limited

router = APIRouter(tags=["sequence"])


def _required_sequence(body: dict, key: str = "sequence") -> str:
    """Return a bounded sequence value or reject the request before service work."""
    sequence = body.get(key, "")
    if not sequence:
        raise ValidationError("Sequence is required")
    enforce_text_length(sequence, "sequence")
    return sequence


@router.post("/sequence/analyze")
def analyze_sequence(body: dict):
    """Analyze a sequence (GC%, length, N count, windowed GC)."""
    sequence = _required_sequence(body)
    window_size = body.get("window_size", 60)
    return get_sequence_service().analyze(sequence, window_size=window_size)


@router.post("/sequence/reverse-complement")
def reverse_complement(body: dict):
    """Get reverse complement of a sequence."""
    sequence = _required_sequence(body)
    seq = get_sequence_service().reverse_complement(sequence)
    return {"sequence": seq, "length": len(seq)}


@router.post("/sequence/extract")
def extract_subsequence(body: dict):
    """Extract a subsequence by coordinates."""
    sequence = _required_sequence(body)
    start = body.get("start", 0)
    end = body.get("end", len(sequence))
    subseq = get_sequence_service().subsequence(sequence, start, end)
    return {"sequence": subseq, "start": start, "end": end, "length": len(subseq)}


@router.post("/sequence/upload")
async def upload_sequence(file: UploadFile = File(...)):
    """Upload and parse a sequence file (FASTA/FASTQ/plain)."""
    data = await read_upload_limited(file)
    filename = file.filename or "sequence.txt"
    records = get_sequence_service().parse_uploaded_file(data, filename)
    return {"records": records, "count": len(records)}


@router.post("/sequence/filter")
def filter_sequence(body: dict):
    """Preview strict base filtering (ACGTN only).

    This endpoint intentionally accepts non-DNA characters so users can inspect
    what would be removed; only the text length is bounded.
    """
    sequence = _required_sequence(body)
    cleaned, removed = get_sequence_service().clean_strict(sequence)
    return {"filtered_sequence": cleaned, "removed_characters": removed, "original_length": len(sequence),
            "filtered_length": len(cleaned)}
