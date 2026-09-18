"""Bounded text checks for JSON/dict request bodies.

File uploads are bounded separately by ``PRIMER_MAX_PARSE_SIZE``; this module
covers the endpoints that take sequence text directly in a JSON body so one
request cannot materialize unbounded text in memory (plan.md 2026-09-16 P2-3).
"""
from __future__ import annotations

from typing import Any

from .errors import ValidationError
from .schemas.common import MAX_REQUEST_SEQUENCE_LENGTH


def enforce_text_length(value: Any, label: str, limit: int | None = None) -> None:
    """Reject over-long string input before any service work happens.

    Non-string values are left alone: the sequence services historically accept
    them through ``str()`` coercion, and this check must not change that.
    """
    if not isinstance(value, str):
        return
    effective = MAX_REQUEST_SEQUENCE_LENGTH if limit is None else limit
    if len(value) > effective:
        raise ValidationError(
            f"{label} must not exceed {effective:,} characters (received {len(value):,})"
        )
