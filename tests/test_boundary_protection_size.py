"""Boundary protection must not silently cap the requested PCR product size."""
from __future__ import annotations

from primer3.web.services.design_service import _apply_boundary_protection as _apply_v1


def _seq_args(target_start, target_len):
    return {"SEQUENCE_TARGET": [target_start, target_len]}


def test_boundary_widens_without_explicit_size():
    # No explicit size: the window should widen to ceil(product_max/2) so a
    # 300-1000 bp product stays reachable instead of being capped near 200 bp.
    summary = _apply_v1(_seq_args(500, 1), {"enabled": True}, 5000, product_max=1000)
    assert summary["size"] == 500
    # left 500 bp, target 1 bp, right 500 bp -> max reachable ~1001 bp
    left_start, left_len, right_start, right_len = summary["pair_ok_regions"][0]
    assert left_len == 500
    assert right_len == 500
    assert right_start == 501


def test_boundary_keeps_explicit_size():
    summary = _apply_v1(_seq_args(500, 1), {"enabled": True, "size": 120}, 5000, product_max=1000)
    assert summary["size"] == 120


def test_boundary_default_when_no_product_range():
    summary = _apply_v1(_seq_args(500, 1), {"enabled": True}, 5000, product_max=None)
    assert summary["size"] == 100
