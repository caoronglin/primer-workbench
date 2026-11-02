"""Regression tests for spreadsheet formula escaping in CSV/TSV/XLSX export.

A cell holding exactly one character cannot be evaluated as a spreadsheet
formula.  Escaping such cells corrupted the primer ``left_strand``/``right_strand``
columns, whose values are exactly ``"+"`` and ``"-"``.
"""
from __future__ import annotations

import csv
import io

import pytest

from primer3.web.services.export_service import get_export_service


def _strand_pair() -> dict:
    return {
        "pair_id": 0,
        "left_seq": "ACGTACGTACGT",
        "right_seq": "TGCATGCATGCA",
        "left_strand": "+",
        "right_strand": "-",
    }


def _design(pair: dict) -> dict:
    return {"pair_count": 1, "pairs": [pair]}


def _rows(content: bytes, delimiter: str = ",") -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(content.decode("utf-8")), delimiter=delimiter))


def _xlsx_row(content: bytes) -> dict[str, object]:
    from openpyxl import load_workbook

    sheet = load_workbook(io.BytesIO(content)).active
    headers = [cell.value for cell in sheet[1]]
    return {header: cell for header, cell in zip(headers, sheet[2])}


@pytest.mark.parametrize(("fmt", "delimiter"), [("csv", ","), ("tsv", "\t")])
def test_strand_columns_are_not_escaped(fmt: str, delimiter: str) -> None:
    content, _media_type, _filename = get_export_service().export(
        _design(_strand_pair()), fmt, "strands"
    )
    row = _rows(content, delimiter)[0]
    assert row["left_strand"] == "+"
    assert row["right_strand"] == "-"


def test_xlsx_strand_cells_equal_plus_and_minus() -> None:
    content, _media_type, _filename = get_export_service().export(
        _design(_strand_pair()), "xlsx", "strands"
    )
    row = _xlsx_row(content)
    assert row["left_strand"].data_type == "s"
    assert row["left_strand"].value == "+"
    assert row["right_strand"].data_type == "s"
    assert row["right_strand"].value == "-"


@pytest.mark.parametrize(
    "payload",
    ["=1+1", "@SUM(1)", "-1+2", "+SUM(A1)", "\tcmd", "\r=1+1"],
)
@pytest.mark.parametrize("fmt", ["csv", "tsv"])
def test_formula_like_names_are_still_escaped(payload: str, fmt: str) -> None:
    content, _media_type, _filename = get_export_service().export(
        {
            "pair_count": 1,
            "sequence_name": payload,
            "pairs": [{"pair_id": 0, "left_seq": "ACGTACGTACGT"}],
        },
        fmt,
        "formula",
    )
    delimiter = "," if fmt == "csv" else "\t"
    assert _rows(content, delimiter)[0]["name"] == "'" + payload


@pytest.mark.parametrize(
    "payload",
    ["=1+1", "@SUM(1)", "-1+2", "+SUM(A1)"],
)
def test_formula_like_xlsx_cells_are_escaped(payload: str) -> None:
    content, _media_type, _filename = get_export_service().export(
        {
            "pair_count": 1,
            "sequence_name": payload,
            "pairs": [{"pair_id": 0, "left_seq": "ACGTACGTACGT"}],
        },
        "xlsx",
        "formula",
    )
    cell = _xlsx_row(content)["name"]
    assert cell.data_type == "s"
    assert cell.value == "'" + payload


def test_single_at_sign_is_not_escaped() -> None:
    """A lone ``@`` has no operand and cannot be a formula."""
    content, _media_type, _filename = get_export_service().export(
        {
            "pair_count": 1,
            "sequence_name": "@",
            "pairs": [{"pair_id": 0, "left_seq": "ACGTACGTACGT"}],
        },
        "xlsx",
        "at-sign",
    )
    assert _xlsx_row(content)["name"].value == "@"


def test_existing_plain_and_formula_name_behaviour_is_preserved() -> None:
    import pandas as pd

    frame = pd.DataFrame(
        [
            {"name": "sample-1", "left_seq": "ACGT", "left_tm": 58.5},
            {"name": "=1+1", "left_seq": "ACGT", "left_tm": 59.0},
        ]
    )
    rows = _rows(get_export_service().to_csv(frame))
    assert rows[0]["name"] == "sample-1"
    assert rows[0]["left_tm"] == "58.5"
    assert rows[1]["name"] == "'=1+1"


def test_xlsx_structure_and_row_styling_survive_bulk_rows():
    """批量写出的优化不得改变工作表结构、表头样式、冻结窗格、筛选、列宽与隔行底色。"""
    from openpyxl import load_workbook

    pairs = []
    for index in range(200):
        pair = _strand_pair()
        pair["pair_id"] = index
        pair["left_seq"] = "ACGT" * 5
        pair["right_seq"] = "TGCA" * 5
        pair["template_name"] = "=formula-name" if index % 10 == 0 else f"sample-{index}"
        pair["left_genomic_start"] = index
        pairs.append(pair)
    service = get_export_service()
    df = service.pairs_to_dataframe(pairs)
    blob = service.to_xlsx(df)

    workbook = load_workbook(io.BytesIO(blob))
    sheet = workbook["Primers"]
    assert sheet.freeze_panes == "A2"
    assert sheet.auto_filter.ref == sheet.dimensions
    assert sheet.row_dimensions[1].height == 30
    header = sheet["A1"]
    assert header.fill.fill_type == "solid"
    assert str(header.fill.fgColor.rgb).endswith("0F766E")
    assert header.font.bold is True
    # Even data rows keep the band fill; odd rows are not filled.
    assert sheet["A2"].fill.fill_type == "solid"
    assert str(sheet["A2"].fill.fgColor.rgb).endswith("F0FDFA")
    assert sheet["A3"].fill.fill_type is None
    # Sequence columns keep their top-aligned wrapped style.
    sequence_column = list(df.columns).index("left_seq") + 1
    assert sheet.cell(row=2, column=sequence_column).alignment.wrap_text is True
    assert sheet.column_dimensions[sheet.cell(row=1, column=sequence_column).column_letter].width == 34
    # Content and escaping are unchanged by the styling optimization.
    header_row = [cell.value for cell in sheet[1]]
    name_column = header_row.index("template_name") + 1
    assert sheet.cell(row=2, column=name_column).value == "'=formula-name"
    assert sheet.cell(row=3, column=name_column).value == "sample-1"
    strand_column = header_row.index("left_strand") + 1
    assert sheet.cell(row=2, column=strand_column).value == "+"
