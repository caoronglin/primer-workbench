"""Batch primer design service."""
from __future__ import annotations

import io
import json
import logging
from pathlib import Path
from typing import Any

import pandas as pd

from ..errors import AppError, NotFoundError, ValidationError
from ..primer3_adapter import get_runner
from ..repositories.job_repository import JobRepository, get_job_repository
from ..repositories.preset_repository import PresetRepository, get_preset_repository
from ..settings import get_settings
from .design_service import (
    DEFAULT_GLOBAL_ARGS,
    _primer_results_to_pairs,
    clean_sequence as _clean_seq,
    clean_sequence_strict,
)

logger = logging.getLogger(__name__)


def _progress(job, **kwargs):
    if job is not None and hasattr(job, "progress"):
        job.progress.update(**kwargs)
    if job is not None and hasattr(job, "cancellation_token"):
        job.cancellation_token.check()


class BatchService:
    """Handles batch primer design from table input (CSV/TSV/XLSX)."""

    def __init__(
        self,
        preset_repo: PresetRepository | None = None,
        job_repo: JobRepository | None = None,
    ):
        self._presets = preset_repo or get_preset_repository()
        self._jobs = job_repo or get_job_repository()

    def process_batch(
        self,
        table_data: bytes | pd.DataFrame,
        params: dict[str, Any] | None = None,
        job=None,
    ) -> dict[str, Any]:
        """Run batch primer design.

        Args:
            table_data: Raw bytes (CSV/TSV/XLSX) or a pandas DataFrame.
            params: Dict with keys:
                - sequence_column (str): column name containing sequences
                - id_column (str, optional): column with row identifiers
                - included_region_column (str, optional)
                - product_size_range_column (str, optional)
                - global_args (dict): additional Primer3 global args
                - preset_id (str): preset to use as base
                - filename (str): original filename for format detection
            job: Job for progress/cancellation.

        Returns:
            Dict with total_rows, successful_rows, failed_rows, rows (list of results).
        """
        params = params or {}
        sequence_column = params.get("sequence_column", "sequence")
        name_column = params.get("name_column") or params.get("id_column") or "name"
        id_column = params.get("id_column") or name_column
        included_region_column = params.get("included_region_column") or None
        product_size_range_column = params.get("product_size_range_column")
        preset_id_column = params.get("preset_id_column", "preset_id")
        global_args_in = params.get("global_args") or {}
        default_preset_id = params.get("preset_id", "qpcr")
        filename = params.get("filename", "input.csv")

        # Load table
        if isinstance(table_data, pd.DataFrame):
            table = table_data
        else:
            table = self._read_table(table_data, filename)

        if sequence_column not in table.columns:
            raise ValidationError(
                f"Missing sequence column '{sequence_column}'. Available columns: {list(table.columns)}"
            )
        if included_region_column and included_region_column not in table.columns:
            raise ValidationError(f"Missing included region column '{included_region_column}'")
        if product_size_range_column and product_size_range_column not in table.columns:
            raise ValidationError(f"Missing product size range column '{product_size_range_column}'")

        # Build default global args from default preset
        preset_args = self._presets.get_preset_global_args(default_preset_id)
        default_global_args: dict[str, Any] = {}
        default_global_args.update(DEFAULT_GLOBAL_ARGS)
        default_global_args.update(preset_args)
        default_global_args.update(global_args_in)

        runner = get_runner()
        total_rows = len(table)
        rows: list[dict[str, Any]] = []
        successful = 0

        _progress(job, percent=0, message=f"Processing {total_rows} sequences...", stage="batch",
                  items_total=total_rows, items_processed=0)

        for row_idx, (_, row) in enumerate(table.iterrows()):
            # Determine name / row_id
            row_name = None
            if name_column and name_column in table.columns:
                val = row.get(name_column)
                if val is not None and pd.notna(val):
                    row_name = str(val)
            row_id = row_name if row_name else str(row_idx + 1)

            # Determine per-row preset
            row_preset_id = default_preset_id
            if preset_id_column and preset_id_column in table.columns:
                val = row.get(preset_id_column)
                if val is not None and pd.notna(val) and str(val).strip():
                    row_preset_id = str(val).strip()

            original_seq = ""
            safe_seq = ""
            removed_invalid: list[str] = []
            try:
                raw_seq = str(row[sequence_column])
                original_seq = _clean_seq(raw_seq)
                safe_seq, removed_invalid = clean_sequence_strict(raw_seq)
                if not safe_seq:
                    raise ValidationError("Sequence is empty after cleaning")

                seq_args: dict[str, Any] = {
                    "SEQUENCE_ID": row_id,
                    "SEQUENCE_TEMPLATE": safe_seq,
                }
                if included_region_column:
                    val = row.get(included_region_column)
                    if val is not None and pd.notna(val):
                        parsed = self._parse_region(str(val))
                        if parsed:
                            seq_args["SEQUENCE_INCLUDED_REGION"] = parsed

                # Build global args for this row (preset may differ)
                row_preset_args = self._presets.get_preset_global_args(row_preset_id)
                row_global_args: dict[str, Any] = {}
                row_global_args.update(DEFAULT_GLOBAL_ARGS)
                row_global_args.update(row_preset_args)
                row_global_args.update(global_args_in)

                if product_size_range_column:
                    val = row.get(product_size_range_column)
                    if val is not None and pd.notna(val):
                        ranges = self._parse_product_size_range(str(val))
                        if ranges:
                            row_global_args["PRIMER_PRODUCT_SIZE_RANGE"] = ranges

                # Check for per-row product_min/product_max columns (from JSON input)
                pmin = row.get("product_min")
                pmax = row.get("product_max")
                if pmin is not None and pmax is not None and pd.notna(pmin) and pd.notna(pmax):
                    try:
                        row_global_args["PRIMER_PRODUCT_SIZE_RANGE"] = [[int(pmin), int(pmax)]]
                    except (ValueError, TypeError):
                        pass

                result = runner.design_primers(seq_args, row_global_args)
                pairs = _primer_results_to_pairs(runner, result)
                rows.append({
                    "row_id": row_id,
                    "name": row_name,
                    "preset_id": row_preset_id,
                    "status": "ok",
                    "original_length": len(original_seq),
                    "cleaned_length": len(safe_seq),
                    "removed_invalid_count": max(0, len(original_seq) - len(safe_seq)),
                    "removed_invalid_characters": removed_invalid,
                    "pair_count": len(pairs),
                    "pairs": pairs,
                    "raw": result,
                })
                successful += 1
            except Exception as exc:
                rows.append({
                    "row_id": row_id,
                    "name": row_name,
                    "preset_id": row_preset_id,
                    "status": "error",
                    "error": str(exc),
                    "original_length": len(original_seq),
                    "cleaned_length": len(safe_seq),
                    "removed_invalid_count": max(0, len(original_seq) - len(safe_seq)),
                    "removed_invalid_characters": removed_invalid,
                    "pair_count": 0,
                    "pairs": [],
                })

            pct = (row_idx + 1) / total_rows * 100 if total_rows > 0 else 100
            _progress(job, percent=pct,
                      message=f"Processed {row_idx + 1}/{total_rows} ({successful} successful)",
                      stage="batch", items_processed=row_idx + 1, items_total=total_rows)

        result = {
            "batch_id": job.job_id if job else None,
            "total_rows": total_rows,
            "successful_rows": successful,
            "failed_rows": total_rows - successful,
            "columns": list(table.columns),
            "rows": rows,
        }

        # JobExecutor persists the returned result atomically. Do not retain a second,
        # unbounded in-process copy here; retrieval is resolved through JobRepository.
        _progress(job, percent=100, message=f"Batch complete: {successful}/{total_rows} successful",
                  stage="batch", items_processed=total_rows, items_total=total_rows)
        return result

    def get_result(self, job_id: str) -> dict[str, Any] | None:
        """Load a completed batch result from the persisted job repository."""
        job = self._jobs.get(job_id)
        if not job or job.get("job_type") != "batch_design":
            return None
        result = job.get("result")
        if not isinstance(result, dict):
            return None
        wrapped = result.get("data")
        if isinstance(wrapped, dict) and "rows" in wrapped:
            return wrapped
        return result if "rows" in result else None

    def export_results(self, job_id: str, fmt: str = "csv") -> tuple[bytes, str, str]:
        """Export batch results to CSV/TSV/XLSX.

        Returns:
            (data_bytes, media_type, filename)
        """
        result = self.get_result(job_id)
        if result is None:
            raise NotFoundError("Batch result", job_id)
        return self.export_result_dict(result, fmt)

    def export_result_dict(self, result: dict[str, Any], fmt: str = "csv",
                           filename: str = "primer3-batch-results") -> tuple[bytes, str, str]:
        """Export a result dict to the requested format."""
        # Delegate to export service for consistency
        from .export_service import get_export_service
        return get_export_service().export(result, fmt, filename)

    def _read_table(self, data: bytes, filename: str) -> pd.DataFrame:
        lower = filename.lower()
        try:
            if lower.endswith(".csv"):
                return pd.read_csv(io.BytesIO(data))
            elif lower.endswith((".tsv", ".tab")):
                return pd.read_csv(io.BytesIO(data), sep="\t")
            elif lower.endswith((".xlsx", ".xlsm")):
                return pd.read_excel(io.BytesIO(data))
            else:
                # Try CSV first, then TSV
                try:
                    return pd.read_csv(io.BytesIO(data))
                except Exception:
                    return pd.read_csv(io.BytesIO(data), sep="\t")
        except Exception as e:
            raise ValidationError(f"Failed to read table file: {e}") from e

    def _parse_region(self, value: str) -> list[int] | None:
        value = value.strip()
        if not value:
            return None
        try:
            if value[0] == "[":
                parsed = json.loads(value)
                if isinstance(parsed, (list, tuple)) and len(parsed) == 2:
                    return [int(parsed[0]), int(parsed[1])]
            if "-" in value:
                parts = value.split("-", 1)
                return [int(parts[0].strip()), int(parts[1].strip()) - int(parts[0].strip())]
            if "," in value:
                parts = value.split(",", 1)
                return [int(parts[0].strip()), int(parts[1].strip())]
        except (ValueError, json.JSONDecodeError):
            return None
        return None

    def _parse_product_size_range(self, value: str) -> list[list[int]] | None:
        value = value.strip()
        if not value:
            return None
        try:
            if value[0] == "[":
                parsed = json.loads(value)
                if isinstance(parsed, (list, tuple)) and len(parsed) == 2:
                    if all(isinstance(x, (int, float)) for x in parsed):
                        return [[int(parsed[0]), int(parsed[1])]]
                if isinstance(parsed, list):
                    result = []
                    for item in parsed:
                        if isinstance(item, (list, tuple)) and len(item) == 2:
                            result.append([int(item[0]), int(item[1])])
                    if result:
                        return result
            if "-" in value:
                parts = value.split("-", 1)
                return [[int(parts[0].strip()), int(parts[1].strip())]]
            if "," in value:
                parts = value.split(",", 1)
                return [[int(parts[0].strip()), int(parts[1].strip())]]
        except (ValueError, json.JSONDecodeError):
            return None
        return None


# Singleton
_service: BatchService | None = None


def get_batch_service() -> BatchService:
    global _service
    if _service is None:
        _service = BatchService()
    return _service
