"""Target 7b — is the XLSX cost openpyxl's uncached max_column/min_col property?

export_service.to_xlsx fills banded rows with `for cell in sheet[row_index]`.
openpyxl's Worksheet.__getitem__ resolves min_col/max_col through properties
that scan every cell in the sheet (worksheet.py:358-374), so the banded fill is
O(rows x cells) = O(N^2).  This script re-implements the same workbook twice --
once with the product's row-slice fill, once with a direct sheet.cell() fill
that never touches max_column per row -- to measure the difference.

Read-only: product code is not modified; both variants live here.
Run:  .venv/bin/python .tool-tmp/perf-profile/t7b_xlsx_hypothesis.py
"""
from __future__ import annotations

import io
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
os.environ["PRIMER_DATA_DIR"] = str(C.SCRATCH / "t7" / "data")

import pandas as pd  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

from primer3.web.services.export_service import ExportService, _escape_spreadsheet_frame  # noqa: E402
from t7_export import make_pairs  # noqa: E402

REPEATS = 3


def build_workbook(df: pd.DataFrame, fill_mode: str) -> bytes:
    df = _escape_spreadsheet_frame(df)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Primers")
        sheet = writer.sheets["Primers"]
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        header_fill = PatternFill("solid", fgColor="0F766E")
        header_font = Font(color="FFFFFF", bold=True)
        for cell in sheet[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        sheet.row_dimensions[1].height = 30
        sequence_headers = {"left_seq", "right_seq", "internal_seq", "product_sequence", "template_sequence"}
        for column_index, column in enumerate(df.columns, start=1):
            values = [str(column)] + [str(v) for v in df.iloc[:, column_index - 1].head(100).tolist()]
            width = min(52, max(12, max((len(v) for v in values), default=12) + 2))
            if column in sequence_headers:
                width = 34
            sheet.column_dimensions[get_column_letter(column_index)].width = width
            if column in sequence_headers:
                for cell_group in sheet.iter_cols(min_col=column_index, max_col=column_index, min_row=2):
                    for value_cell in cell_group:
                        value_cell.alignment = Alignment(vertical="top", wrap_text=True)
        if fill_mode == "product_row_slice":
            # Exactly what export_service.to_xlsx does today.
            for row_index in range(2, sheet.max_row + 1):
                if row_index % 2 == 0:
                    for cell in sheet[row_index]:
                        cell.fill = PatternFill("solid", fgColor="F0FDFA")
        else:
            # Same visual result, no per-row max_column scan.
            band_fill = PatternFill("solid", fgColor="F0FDFA")
            last_col = len(df.columns)
            for row_index in range(2, sheet.max_row + 1):
                if row_index % 2 == 0:
                    for column_index in range(1, last_col + 1):
                        sheet.cell(row=row_index, column=column_index).fill = band_fill
    return buf.getvalue()


def timed(fn, repeats: int) -> tuple[dict, bytes]:
    wall = []
    out = b""
    for _ in range(repeats):
        t0 = time.perf_counter()
        out = fn()
        wall.append((time.perf_counter() - t0) * 1000)
    return C.summarize(wall), out


def main() -> None:
    service = ExportService()
    df = service.pairs_to_dataframe(make_pairs(), template_sequence="ACGT" * 500)
    service.to_xlsx(df)  # warm openpyxl/pandas

    product_stats, product_bytes = timed(lambda: build_workbook(df, "product_row_slice"), REPEATS)
    direct_stats, direct_bytes = timed(lambda: build_workbook(df, "direct_cell_fill"), REPEATS)
    baseline_stats, baseline_bytes = timed(lambda: service.to_xlsx(df), REPEATS)

    C.save("t7b_xlsx_hypothesis", {
        "target": "7b_xlsx_banded_fill_cost", "synthetic": True,
        "rows": int(df.shape[0]), "columns": int(df.shape[1]),
        "hypothesis": "openpyxl Worksheet.__getitem__ resolves min_col/max_col by scanning every cell "
                      "(worksheet.py:358-374), so `for cell in sheet[row_index]` over N/2 rows is O(N^2)",
        "replica_product_row_slice_ms": product_stats,
        "replica_direct_cell_fill_ms": direct_stats,
        "product_service_to_xlsx_ms": baseline_stats,
        "product_bytes": len(product_bytes),
        "direct_bytes": len(direct_bytes),
        "identical_size": len(product_bytes) == len(direct_bytes),
        "speedup_x": round(baseline_stats["p50"] / max(direct_stats["p50"], 1e-9), 1),
    })
    print(f"product to_xlsx P50 {baseline_stats['p50']:.0f} ms | replica row-slice P50 {product_stats['p50']:.0f} ms "
          f"| replica direct-cell P50 {direct_stats['p50']:.0f} ms | same size: {len(product_bytes)==len(direct_bytes)}")


if __name__ == "__main__":
    main()
