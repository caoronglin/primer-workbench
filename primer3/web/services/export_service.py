"""Export service - CSV/TSV/XLSX/Boulder-IO serialization."""
from __future__ import annotations

import io
import json
import logging
from typing import Any

import pandas as pd

from ..errors import ValidationError

logger = logging.getLogger(__name__)


class ExportService:
    """Serializes primer design results to various export formats."""

    def pairs_to_dataframe(self, pairs: list[dict[str, Any]], row_id: str | None = None, name: str | None = None) -> pd.DataFrame:
        """Convert a list of PrimerPair dicts to a flat DataFrame."""
        rows = []
        for pair in pairs:
            row_name = name if name is not None else row_id
            row: dict[str, Any] = {
                "pair_id": pair.get("pair_id"),
                "name": row_name,
                "left_seq": pair.get("left_seq"),
                "right_seq": pair.get("right_seq"),
                "left_tm": pair.get("left_tm"),
                "right_tm": pair.get("right_tm"),
                "left_gc": pair.get("left_gc"),
                "right_gc": pair.get("right_gc"),
                "product_size": pair.get("product_size"),
                "penalty": pair.get("pair_penalty"),
                "quality": pair.get("quality"),
                "left_start": pair.get("left_start"),
                "left_length": pair.get("left_length"),
                "right_start": pair.get("right_start"),
                "right_length": pair.get("right_length"),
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
        return pd.DataFrame(rows)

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
        return self.pairs_to_dataframe(result.get("pairs", []))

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
            df = self.pairs_to_dataframe(row.get("pairs", []), row_id=row_id, name=row_name)
            all_rows.extend(df.to_dict(orient="records"))
        return pd.DataFrame(all_rows) if all_rows else pd.DataFrame()

    def to_csv(self, df: pd.DataFrame) -> bytes:
        return df.to_csv(index=False).encode("utf-8")

    def to_tsv(self, df: pd.DataFrame) -> bytes:
        return df.to_csv(index=False, sep="\t").encode("utf-8")

    def to_xlsx(self, df: pd.DataFrame) -> bytes:
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Primers")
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
