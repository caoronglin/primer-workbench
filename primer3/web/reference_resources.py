"""Packaged, explicitly labelled reference resources for local demos.

These are not hidden production genomes: each entry records its provenance and
whether an annotation file is bundled, so the UI can distinguish installed
user references from the small examples shipped with the workbench.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

_RESOURCE_DIR = Path(__file__).with_name("reference_data")

_RESOURCES: dict[str, dict[str, Any]] = {
    "demo_amplicon_v1": {
        "id": "demo_amplicon_v1",
        "name": "Primer3 demo amplicon (1,124 bp)",
        "name_zh": "Primer3 演示扩增子（1,124 bp）",
        "description": "A small synthetic reference for smoke tests and tutorials; not a biological reference genome.",
        "description_zh": "用于冒烟测试和教程的小型合成参考序列，不是生物物种的完整参考基因组。",
        "fasta": "demo_amplicon_v1.fasta",
        "annotation": "demo_amplicon_v1.gff3",
        "annotation_format": "gff3",
        "version": "1.0",
        "source": "Primer3 Web Workbench bundled demo",
        "is_demo": True,
    },
}


def _path(filename: str) -> Path:
    path = (_RESOURCE_DIR / filename).resolve()
    if _RESOURCE_DIR.resolve() not in path.parents:
        raise ValueError("Reference resource path escapes package data")
    return path


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def list_builtin_resources() -> list[dict[str, Any]]:
    """Return safe manifest metadata without exposing local absolute paths."""
    items = []
    for item in _RESOURCES.values():
        fasta_path = _path(item["fasta"])
        annotation_path = _path(item["annotation"]) if item.get("annotation") else None
        items.append({
            **item,
            "fasta_size": fasta_path.stat().st_size,
            "fasta_sha256": _digest(fasta_path),
            "annotation_size": annotation_path.stat().st_size if annotation_path else 0,
            "annotation_sha256": _digest(annotation_path) if annotation_path else None,
            "has_annotation": annotation_path is not None,
        })
    return items


def get_builtin_resource(resource_id: str) -> dict[str, Any]:
    try:
        item = _RESOURCES[resource_id]
    except KeyError as exc:
        raise KeyError(f"Unknown bundled reference resource: {resource_id}") from exc
    return {
        **item,
        "fasta_path": _path(item["fasta"]),
        "annotation_path": _path(item["annotation"]) if item.get("annotation") else None,
    }
