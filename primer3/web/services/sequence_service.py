"""Sequence operations service."""
from __future__ import annotations

import io
import logging
from typing import Any

from ..errors import ValidationError

logger = logging.getLogger(__name__)

VALID_BASES = set("ACGTN")
IUPAC_COMPLEMENT = str.maketrans({
    "A": "T", "T": "A", "G": "C", "C": "G", "N": "N",
    "R": "Y", "Y": "R", "S": "S", "W": "W", "K": "M", "M": "K",
    "B": "V", "V": "B", "D": "H", "H": "D",
    "a": "t", "t": "a", "g": "c", "c": "g", "n": "n",
    "r": "y", "y": "r", "s": "s", "w": "w", "k": "m", "m": "k",
    "b": "v", "v": "b", "d": "h", "h": "d",
})


def clean_sequence(sequence: str) -> str:
    """Normalize FASTA/plain DNA input to uppercase, no whitespace, no FASTA headers."""
    lines = []
    for line in str(sequence).splitlines():
        if line.lstrip().startswith(">"):
            continue
        lines.append(line)
    return "".join("".join(lines).split()).upper()


def reverse_complement(sequence: str) -> str:
    """Return reverse complement of a DNA/IUPAC sequence."""
    cleaned = clean_sequence(sequence)
    return cleaned.translate(IUPAC_COMPLEMENT)[::-1].upper()


def subsequence(sequence: str, start: int, end: int) -> str:
    """Return a 0-based half-open subsequence from cleaned sequence.

    Args:
        sequence: Raw sequence input (FASTA headers allowed).
        start: 0-based start (inclusive).
        end: 0-based end (exclusive).

    Raises:
        ValidationError: If range is invalid.
    """
    cleaned = clean_sequence(sequence)
    if start < 0 or end < start or end > len(cleaned):
        raise ValidationError(
            f"Invalid subsequence range: start={start}, end={end}, length={len(cleaned)}"
        )
    return cleaned[start:end]


def analyze_sequence(seq: str, window_size: int = 60) -> dict[str, Any]:
    """Compute sequence metrics.

    Returns dict with: length, gc_percent, n_count, invalid_count, invalid_characters,
    windows (list of {start, end, gc_percent}), sequence (cleaned).
    """
    cleaned = clean_sequence(seq)
    length = len(cleaned)
    gc_count = cleaned.count("G") + cleaned.count("C")
    n_count = cleaned.count("N")
    invalid_chars = sorted(set(cleaned) - VALID_BASES)
    invalid_count = sum(1 for b in cleaned if b not in VALID_BASES)
    safe_seq = "".join(b for b in cleaned if b in VALID_BASES)

    if window_size < 1:
        window_size = 60

    windows = []
    if cleaned:
        for start in range(0, length, window_size):
            window = cleaned[start:start + window_size]
            w_gc = window.count("G") + window.count("C")
            w_len = len(window)
            windows.append({
                "start": start,
                "end": start + w_len,
                "gc_percent": round(w_gc / w_len * 100, 2) if w_len > 0 else 0.0,
            })

    return {
        "sequence": cleaned,
        "primer3_sequence": safe_seq,
        "length": length,
        "primer3_length": len(safe_seq),
        "gc_count": gc_count,
        "gc_percent": round(gc_count / length * 100, 2) if length > 0 else 0.0,
        "n_count": n_count,
        "invalid_count": invalid_count,
        "invalid_characters": invalid_chars,
        "windows": windows,
    }


def parse_uploaded_file(data: bytes, filename: str) -> list[dict[str, str]]:
    """Parse uploaded file bytes as FASTA/FASTQ/plain sequence.

    Args:
        data: Raw file bytes.
        filename: Original filename (used for format detection).

    Returns:
        List of {id, sequence} dicts.
    """
    text = data.decode("utf-8-sig", errors="replace")
    lower_name = filename.lower() if filename else ""
    stripped = text.lstrip()

    # FASTQ detection
    if lower_name.endswith((".fastq", ".fq")) or stripped.startswith("@"):
        return _parse_fastq(text)

    # FASTA detection
    if lower_name.endswith((".fasta", ".fa", ".fna")) or stripped.startswith(">"):
        return _parse_fasta(text)

    # Plain sequence
    seq = clean_sequence(text)
    if not seq:
        raise ValidationError("Sequence file is empty or contains no valid bases.")
    base_id = filename.rsplit(".", 1)[0] if filename else "sequence"
    return [{"id": base_id or "sequence", "sequence": seq}]


def _parse_fasta(text: str) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    current_id: str | None = None
    current_lines: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith(">"):
            if current_id is not None:
                seq = clean_sequence("\n".join(current_lines))
                if seq:
                    records.append({"id": current_id, "sequence": seq})
            current_id = s[1:].split()[0] if len(s) > 1 else f"seq{len(records) + 1}"
            current_lines = []
        else:
            current_lines.append(s)
    if current_id is not None:
        seq = clean_sequence("\n".join(current_lines))
        if seq:
            records.append({"id": current_id, "sequence": seq})
    if not records:
        raise ValidationError("No valid FASTA records found in file.")
    return records


def _parse_fastq(text: str) -> list[dict[str, str]]:
    lines = [line.rstrip("\n\r") for line in text.splitlines() if line.strip()]
    if len(lines) % 4 != 0:
        raise ValidationError("FASTQ file must contain complete 4-line records.")
    records = []
    for i in range(0, len(lines), 4):
        header, seq_line, plus, _qual = lines[i:i + 4]
        if not header.startswith("@") or not plus.startswith("+"):
            raise ValidationError(f"Invalid FASTQ record at line {i + 1}.")
        rid = header[1:].split()[0] if len(header) > 1 else f"read{i // 4 + 1}"
        seq = clean_sequence(seq_line)
        if seq:
            records.append({"id": rid, "sequence": seq})
    if not records:
        raise ValidationError("No valid FASTQ records found.")
    return records


def clean_strict(sequence: str) -> tuple[str, int]:
    """Filter sequence to strict bases (ACGTN only, uppercase), removing all others.

    Returns (cleaned_sequence, number_of_chars_removed).
    """
    cleaned = clean_sequence(sequence)
    result = []
    removed = 0
    for ch in cleaned:
        if ch in VALID_BASES:
            result.append(ch)
        else:
            removed += 1
    return "".join(result), removed


class SequenceService:
    """Provides sequence analysis and manipulation operations."""

    def clean_sequence(self, seq: str) -> str:
        return clean_sequence(seq)

    def clean_strict(self, seq: str) -> tuple[str, int]:
        return clean_strict(seq)

    def reverse_complement(self, seq: str) -> str:
        return reverse_complement(seq)

    def subsequence(self, seq: str, start: int, end: int) -> str:
        return subsequence(seq, start, end)

    def analyze(self, seq: str, window_size: int = 60) -> dict[str, Any]:
        return analyze_sequence(seq, window_size=window_size)

    def parse_file(self, data: bytes, filename: str) -> list[dict[str, str]]:
        return parse_uploaded_file(data, filename)

    def parse_uploaded_file(self, data: bytes, filename: str) -> list[dict[str, str]]:
        return parse_uploaded_file(data, filename)


# Singleton
_service: SequenceService | None = None


def get_sequence_service() -> SequenceService:
    global _service
    if _service is None:
        _service = SequenceService()
    return _service
