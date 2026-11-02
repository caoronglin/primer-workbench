"""Export service - CSV/TSV/XLSX/Boulder-IO serialization."""
from __future__ import annotations

import io
import json
import logging
from typing import Any

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..errors import ValidationError

logger = logging.getLogger(__name__)

# A spreadsheet treats these leading characters as the start of a formula.
# Prefixing the cell with an apostrophe keeps user text inert in Excel and
# LibreOffice while remaining readable (plan.md 2026-09-16 P2-2).
_SPREADSHEET_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

# A one-character cell cannot be a formula: a lone "+" or "-" has no operand,
# and a lone "@" (Excel's implicit-intersection operator) has no expression to
# apply to.  Escaping them would corrupt the strand columns, whose values are
# exactly "+"/"-".  "=", tab and carriage return are still escaped at any
# length, and "+"/"-"/"@" are still escaped when they begin longer text.
_SAFE_SINGLE_CHAR_VALUES = frozenset({"+", "-", "@"})


def _escape_spreadsheet_formula(value: Any) -> Any:
    """Neutralize spreadsheet formulas without touching numeric cells."""
    if not isinstance(value, str):
        return value
    if value in _SAFE_SINGLE_CHAR_VALUES:
        return value
    if value.startswith(_SPREADSHEET_FORMULA_PREFIXES):
        return "'" + value
    return value


def _escape_spreadsheet_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of ``df`` with formula-like text cells made inert."""
    if df.empty:
        return df
    escaped = df.copy()
    for position in range(escaped.shape[1]):
        series = escaped.iloc[:, position]
        if series.dtype == object or isinstance(series.dtype, pd.StringDtype):
            # Positional assignment keeps duplicate column labels unambiguous.
            escaped.isetitem(position, series.map(_escape_spreadsheet_formula))
    return escaped

PRIMER_PAIR_EXPORT_COLUMNS = [
    "pair_id", "name", "left_seq", "right_seq",
    "left_genomic_start", "left_genomic_end", "right_genomic_start", "right_genomic_end", "product_size", "product_sequence", "template_sequence",
    "left_strand", "right_strand", "genome_seqid", "coordinate_system", "template_id", "template_name",
    "left_length", "right_length", "left_tm", "right_tm", "left_gc", "right_gc", "internal_seq", "internal_start", "internal_length", "internal_tm", "internal_gc",
    "penalty", "quality", "rank", "quality_score", "primer3_score", "validation_score", "validation_status", "candidate_rank", "mismatch_count", "mismatch_rate", "left_mismatch_count", "right_mismatch_count", "left_mismatch_rate", "right_mismatch_rate",
    "compl_any", "compl_end", "left_tm_thermo", "right_tm_thermo", "left_hairpin_dg", "right_hairpin_dg", "left_hairpin_risk", "right_hairpin_risk",
    "left_homodimer_dg", "right_homodimer_dg", "left_homodimer_risk", "right_homodimer_risk", "heterodimer_dg", "heterodimer_risk", "tm_diff", "tm_diff_risk", "end_stability_left", "end_stability_right",
]


class ExportService:
    """Serializes primer design results to various export formats."""

    def pairs_to_dataframe(self, pairs: list[dict[str, Any]], row_id: str | None = None, name: str | None = None, template_sequence: str | None = None) -> pd.DataFrame:
        """Convert a list of PrimerPair dicts to a flat DataFrame."""
        rows = []
        for pair in pairs:
            row_name = name if name is not None else row_id
            left_local_start = pair.get("left_start")
            left_length = pair.get("left_length") or 0
            right_three_prime = pair.get("right_start")
            right_length = pair.get("right_length") or 0
            left_end = pair.get("left_end")
            if left_end is None and left_local_start is not None:
                left_end = int(left_local_start) + int(left_length)
            right_binding_start = pair.get("right_binding_start")
            if right_binding_start is None and right_three_prime is not None:
                right_binding_start = int(right_three_prime) - int(right_length) + 1
            right_end = pair.get("right_end")
            if right_end is None and right_three_prime is not None:
                right_end = int(right_three_prime) + 1
            row: dict[str, Any] = {
                # Keep the historical first four columns unchanged.
                "pair_id": pair.get("pair_id"),
                "name": row_name,
                "left_seq": pair.get("left_seq"),
                "right_seq": pair.get("right_seq"),
                # Coordinates are 1-based inclusive for spreadsheet users.
                "left_genomic_start": pair.get("left_genomic_start", (int(left_local_start) + 1 if left_local_start is not None else None)),
                "left_genomic_end": pair.get("left_genomic_end", left_end),
                "right_genomic_start": pair.get("right_genomic_start", (int(right_binding_start) + 1 if right_binding_start is not None else None)),
                "right_genomic_end": pair.get("right_genomic_end", right_end),
                "product_size": pair.get("product_size"),
                "product_sequence": pair.get("product_sequence", ""),
                "template_sequence": template_sequence or pair.get("template_sequence") or pair.get("product_sequence", ""),
                "left_strand": pair.get("left_strand", "+"),
                "right_strand": pair.get("right_strand", "-"),
                "genome_seqid": pair.get("genome_seqid", ""),
                "coordinate_system": pair.get("coordinate_system", "template"),
                "template_id": pair.get("template_id", row_id or ""),
                "template_name": pair.get("template_name", row_name or ""),
                "left_length": left_length,
                "right_length": right_length,
                "left_tm": pair.get("left_tm"),
                "right_tm": pair.get("right_tm"),
                "left_gc": pair.get("left_gc"),
                "right_gc": pair.get("right_gc"),
                "internal_seq": pair.get("internal_seq", ""),
                "internal_start": pair.get("internal_start"),
                "internal_length": pair.get("internal_length"),
                "internal_tm": pair.get("internal_tm"),
                "internal_gc": pair.get("internal_gc"),
                "penalty": pair.get("pair_penalty"),
                "quality": pair.get("quality"),
                "rank": pair.get("rank"),
                "quality_score": pair.get("quality_score"),
                "primer3_score": pair.get("primer3_score"),
                "validation_score": pair.get("validation_score"),
                "validation_status": pair.get("validation_status"),
                "candidate_rank": pair.get("candidate_rank"),
                "mismatch_count": pair.get("mismatch_count", 0),
                "mismatch_rate": pair.get("mismatch_rate", 0.0),
                "left_mismatch_count": pair.get("left_mismatch_count", 0),
                "right_mismatch_count": pair.get("right_mismatch_count", 0),
                "left_mismatch_rate": pair.get("left_mismatch_rate", 0.0),
                "right_mismatch_rate": pair.get("right_mismatch_rate", 0.0),
                "compl_any": pair.get("compl_any", 0),
                "compl_end": pair.get("compl_end", 0),
            }

            # Add thermo columns if available
            lt = pair.get("left_thermo")
            rt = pair.get("right_thermo")
            pt = pair.get("pair_thermo")
            if lt:
                row["left_tm_thermo"] = lt.get("tm")
                row["left_hairpin_dg"] = lt.get("hairpin_dg")
                row["left_hairpin_risk"] = lt.get("hairpin_risk")
                row["left_homodimer_dg"] = lt.get("homodimer_dg")
                row["left_homodimer_risk"] = lt.get("homodimer_risk")
            if rt:
                row["right_tm_thermo"] = rt.get("tm")
                row["right_hairpin_dg"] = rt.get("hairpin_dg")
                row["right_hairpin_risk"] = rt.get("hairpin_risk")
                row["right_homodimer_dg"] = rt.get("homodimer_dg")
                row["right_homodimer_risk"] = rt.get("homodimer_risk")
            if pt:
                row["heterodimer_dg"] = pt.get("heterodimer_dg")
                row["heterodimer_risk"] = pt.get("heterodimer_risk")
                row["tm_diff"] = pt.get("tm_diff")
                row["tm_diff_risk"] = pt.get("tm_diff_risk")
                row["end_stability_left"] = pt.get("end_stability_left")
                row["end_stability_right"] = pt.get("end_stability_right")

            rows.append(row)
        frame = pd.DataFrame(rows)
        extra_columns = [column for column in frame.columns if column not in PRIMER_PAIR_EXPORT_COLUMNS]
        return frame.reindex(columns=PRIMER_PAIR_EXPORT_COLUMNS + extra_columns)

    def primers_to_dataframe(self, result: dict[str, Any]) -> pd.DataFrame:
        """Flatten each left/right oligo into its own spreadsheet row."""
        rows: list[dict[str, Any]] = []
        for pair in result.get("pairs", []):
            for role, prefix in (("left", "left"), ("right", "right")):
                sequence = pair.get(f"{prefix}_seq")
                if not sequence:
                    continue
                rows.append({
                    "pair_id": pair.get("pair_id"),
                    "primer": role,
                    "sequence": sequence,
                    "start": pair.get(f"{prefix}_start"),
                    "length": pair.get(f"{prefix}_length"),
                    "tm": pair.get(f"{prefix}_tm"),
                    "gc": pair.get(f"{prefix}_gc"),
                    "product_size": pair.get("product_size"),
                    "pair_penalty": pair.get("pair_penalty"),
                    "quality": pair.get("quality"),
                })
        return pd.DataFrame(rows)

    def design_result_to_dataframe(self, result: dict[str, Any]) -> pd.DataFrame:
        """Flatten a PrimerDesignResponse dict into a DataFrame."""
        return self.pairs_to_dataframe(
            result.get("pairs", []),
            row_id=result.get("sequence_id"),
            name=result.get("sequence_name") or result.get("sequence_id"),
            template_sequence=result.get("template_sequence"),
        )

    def batch_result_to_dataframe(self, batch_result: dict[str, Any]) -> pd.DataFrame:
        """Flatten a batch design result into a DataFrame."""
        all_rows: list[dict[str, Any]] = []
        for row in batch_result.get("rows", []):
            row_id = row.get("row_id", "")
            row_name = row.get("name") or row_id
            if row.get("status") != "ok":
                all_rows.append({
                    "pair_id": "",
                    "name": row_name,
                    "left_seq": "",
                    "right_seq": "",
                    "left_tm": None,
                    "right_tm": None,
                    "left_gc": None,
                    "right_gc": None,
                    "product_size": None,
                    "penalty": None,
                    "quality": "error",
                    "status": row.get("status", "error"),
                    "error": row.get("error", ""),
                })
                continue
            df = self.pairs_to_dataframe(
                row.get("pairs", []),
                row_id=row_id,
                name=row_name,
                template_sequence=row.get("template_sequence"),
            )
            all_rows.extend(df.to_dict(orient="records"))
        if not all_rows:
            return pd.DataFrame(columns=PRIMER_PAIR_EXPORT_COLUMNS)
        frame = pd.DataFrame(all_rows)
        extra_columns = [column for column in frame.columns if column not in PRIMER_PAIR_EXPORT_COLUMNS]
        return frame.reindex(columns=PRIMER_PAIR_EXPORT_COLUMNS + extra_columns)

    def to_csv(self, df: pd.DataFrame) -> bytes:
        return _escape_spreadsheet_frame(df).to_csv(index=False).encode("utf-8")

    def to_tsv(self, df: pd.DataFrame) -> bytes:
        return _escape_spreadsheet_frame(df).to_csv(index=False, sep="\t").encode("utf-8")

    def to_xlsx(self, df: pd.DataFrame) -> bytes:
        """Create a readable workbook for both review and downstream analysis.

        Style objects are created once and reused: a 1,000-pair export is
        ~60k cells, and constructing a fresh ``PatternFill``/``Alignment`` per
        cell (plus a second openpyxl row lookup per row) was the measured
        bottleneck (~2.5 s P50 for 1,000 pairs).  Cell values, header styling,
        freeze panes, autofilter, column widths and row banding are unchanged.
        """
        df = _escape_spreadsheet_frame(df)
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Primers")
            sheet = writer.sheets["Primers"]
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
            header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            header_fill = PatternFill("solid", fgColor="0F766E")
            header_font = Font(color="FFFFFF", bold=True)
            for cell in sheet[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = header_alignment
            sheet.row_dimensions[1].height = 30
            sequence_headers = {"left_seq", "right_seq", "internal_seq", "product_sequence", "template_sequence"}
            sequence_columns: list[int] = []
            head = df.head(100)
            for column_index, column in enumerate(df.columns, start=1):
                values = [str(column)] + [str(value) for value in head.iloc[:, column_index - 1].tolist()]
                width = min(52, max(12, max((len(value) for value in values), default=12) + 2))
                if column in sequence_headers:
                    width = 34
                sheet.column_dimensions[get_column_letter(column_index)].width = width
                if column in sequence_headers:
                    sequence_columns.append(column_index - 1)
            sequence_alignment = Alignment(vertical="top", wrap_text=True) if sequence_columns else None
            band_fill = PatternFill("solid", fgColor="F0FDFA")
            for row_index, row in enumerate(sheet.iter_rows(min_row=2), start=2):
                if row_index % 2 == 0:
                    for cell in row:
                        cell.fill = band_fill
                if sequence_alignment is not None:
                    for offset in sequence_columns:
                        row[offset].alignment = sequence_alignment
        return buf.getvalue()

    def to_boulder_io(self, pairs: list[dict[str, Any]], seq_args: dict[str, Any] | None = None,
                      global_args: dict[str, Any] | None = None) -> bytes:
        """Export primer pairs in Boulder-IO format (Primer3 input format)."""
        lines: list[str] = []
        if seq_args:
            for k, v in seq_args.items():
                lines.append(f"{k}={self._boulder_value(v)}")
        if global_args:
            for k, v in global_args.items():
                lines.append(f"{k}={self._boulder_value(v)}")
        if pairs:
            lines.append(f"PRIMER_NUM_RETURN={len(pairs)}")
            for i, pair in enumerate(pairs):
                if pair.get("left_seq"):
                    lines.append(f"PRIMER_LEFT_{i}_SEQUENCE={pair['left_seq']}")
                if pair.get("right_seq"):
                    lines.append(f"PRIMER_RIGHT_{i}_SEQUENCE={pair['right_seq']}")
                if pair.get("left_start") is not None and pair.get("left_length") is not None:
                    lines.append(f"PRIMER_LEFT_{i}={pair['left_start']},{pair['left_length']}")
                if pair.get("right_start") is not None and pair.get("right_length") is not None:
                    lines.append(f"PRIMER_RIGHT_{i}={pair['right_start']},{pair['right_length']}")
        lines.append("=")
        return ("\n".join(lines) + "\n").encode("utf-8")

    def _boulder_value(self, v: Any) -> str:
        if isinstance(v, bool):
            return "1" if v else "0"
        if isinstance(v, (list, tuple)):
            return " ".join(self._boulder_value(x) for x in v)
        if v is None:
            return ""
        return str(v)

    def export(
        self,
        data: dict[str, Any] | list[dict[str, Any]] | pd.DataFrame,
        fmt: str = "csv",
        filename: str = "primer3-results",
    ) -> tuple[bytes, str, str]:
        """Export data in the requested format.

        Args:
            data: A design response dict, batch result dict, list of pairs, or DataFrame.
            fmt: csv, tsv, xlsx, or boulder.
            filename: Base filename (without extension).

        Returns:
            (bytes, media_type, full_filename)
        """
        fmt_lower = fmt.lower()
        base = filename.rsplit(".", 1)[0] if "." in filename else filename

        if fmt_lower == "boulder":
            if isinstance(data, pd.DataFrame):
                raise ValidationError("Cannot export DataFrame to Boulder-IO; provide a design result dict.")
            if isinstance(data, list):
                pairs = data
                content = self.to_boulder_io(pairs)
            else:
                pairs = data.get("pairs", [])
                content = self.to_boulder_io(pairs)
            return content, "text/plain", f"{base}.boulder"

        # Convert to DataFrame
        if isinstance(data, pd.DataFrame):
            df = data
        elif isinstance(data, list):
            df = self.pairs_to_dataframe(data)
        elif isinstance(data, dict):
            if "pairs" in data and "pair_count" in data:
                df = self.design_result_to_dataframe(data)
            elif "rows" in data:
                df = self.batch_result_to_dataframe(data)
            else:
                df = pd.DataFrame([data])
        else:
            df = pd.DataFrame()

        if fmt_lower == "csv":
            return self.to_csv(df), "text/csv", f"{base}.csv"
        elif fmt_lower == "tsv":
            return self.to_tsv(df), "text/tab-separated-values", f"{base}.tsv"
        elif fmt_lower in ("xlsx", "excel"):
            return self.to_xlsx(df), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{base}.xlsx"
        elif fmt_lower == "json":
            content = json.dumps(data, default=str, indent=2, ensure_ascii=False).encode("utf-8")
            return content, "application/json", f"{base}.json"
        else:
            raise ValidationError(f"Unsupported export format: {fmt}. Supported: csv, tsv, xlsx, json, boulder")


# Singleton
_service: ExportService | None = None


def get_export_service() -> ExportService:
    global _service
    if _service is None:
        _service = ExportService()
    return _service
