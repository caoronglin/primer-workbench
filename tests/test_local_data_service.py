"""Regression tests for bounded local dataset discovery."""
from __future__ import annotations

import pytest

from primer3.web.services import local_data_service as catalog


def test_catalog_limit_only_marks_truncated_when_another_file_exists(tmp_path, monkeypatch):
    root = tmp_path / "references"
    root.mkdir()
    (root / "a.fa").write_text(">a\\nACGT\\n", encoding="utf-8")
    (root / "b.gff3").write_text("##gff-version 3\\n", encoding="utf-8")
    monkeypatch.setattr(catalog, "_resolve_allowed", lambda _directory: (root, root))
    monkeypatch.setattr(catalog, "MAX_CATALOG_FILES", 2)

    complete = catalog.catalog_local_data()
    assert [row["name"] for row in complete["files"]] == ["a.fa", "b.gff3"]
    assert complete["counts"] == {"genome": 1, "cds-reference": 1}
    assert complete["truncated"] is False

    nested = root / "nested"
    nested.mkdir()
    (nested / "c.csv").write_text("x,y\\n1,2\\n", encoding="utf-8")
    limited = catalog.catalog_local_data()
    assert [row["name"] for row in limited["files"]] == ["a.fa", "b.gff3"]
    assert limited["truncated"] is True


def test_catalog_walks_nested_files_deterministically(tmp_path, monkeypatch):
    root = tmp_path / "references"
    (root / "b").mkdir(parents=True)
    (root / "a").mkdir()
    (root / "b" / "z.fasta.gz").write_bytes(b"unused")
    (root / "a" / "k.bed").write_text("", encoding="utf-8")
    (root / "top.tsv").write_text("", encoding="utf-8")
    monkeypatch.setattr(catalog, "_resolve_allowed", lambda _directory: (root, root))

    result = catalog.catalog_local_data()
    assert [row["relative_path"] for row in result["files"]] == [
        "top.tsv", "a/k.bed", "b/z.fasta.gz",
    ]
    assert result["counts"] == {"table": 1, "cds-reference": 1, "genome": 1}
    assert result["truncated"] is False


def test_catalog_does_not_follow_file_or_directory_symlinks(tmp_path, monkeypatch):
    root = tmp_path / "references"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "visible.fa").write_text(">ok\\nACGT\\n", encoding="utf-8")
    (outside / "secret.fa").write_text(">secret\\nACGT\\n", encoding="utf-8")
    try:
        (root / "linked-file.fa").symlink_to(outside / "secret.fa")
        (root / "linked-folder").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation unavailable on this filesystem")
    monkeypatch.setattr(catalog, "_resolve_allowed", lambda _directory: (root, root))

    result = catalog.catalog_local_data()
    assert [row["relative_path"] for row in result["files"]] == ["visible.fa"]
    assert result["truncated"] is False
