"""Batch primer design service."""
from __future__ import annotations

import io
import json
import logging
from typing import Any

import numpy as np
import pandas as pd

from ..errors import NotFoundError, ValidationError
from ..input_limits import enforce_text_length
from ..primer3_adapter import get_runner
from ..primer3_args import validate_raw_primer3_args
from ..repositories.job_repository import JobRepository, get_job_repository
from ..repositories.preset_repository import PresetRepository, get_preset_repository
from .design_service import (
    CANDIDATE_MULTIPLIER,
    DEFAULT_GLOBAL_ARGS,
    MAX_CANDIDATES,
    DesignService,
    _apply_boundary_protection,
    _apply_pair_score,
    _attach_reference_interval,
    _primer_results_to_pairs,
    _rank_pairs,
    _terminal_gc_score,
    clean_sequence_strict,
)
from .design_service import (
    clean_sequence as _clean_seq,
)
from .specificity_service import get_specificity_service

logger = logging.getLogger(__name__)


def _progress(job, **kwargs):
    if job is not None and hasattr(job, "progress"):
        job.progress.update(**kwargs)
    if job is not None and hasattr(job, "cancellation_token"):
        job.cancellation_token.check()


def _cell_is_present(value: Any) -> bool:
    """Whether a table cell carries a usable scalar value.

    ``pd.notna`` raises ``ValueError`` on a container (its truth value is
    ambiguous) and on an ndarray, and every one of those call sites in
    :meth:`BatchService.process_batch` sits *outside* the per-row ``try``, so a
    single such cell used to abort the whole batch job and lose the valid rows
    next to it.  Container cells are not a value this service can render, so
    they read as absent and the row falls back to its existing default.
    """
    if isinstance(value, (list, dict, set, tuple, frozenset, np.ndarray)):
        return False
    return value is not None and bool(pd.notna(value))


def _normalise_single_region(value: Any, field: str) -> list[int] | None:
    """INCLUDED accepts one pair; never silently widen malformed constraints."""
    if value is None:
        return None
    if not isinstance(value, (list, tuple)):
        raise ValidationError(
            f"{field} must be a [start, length] pair, got {type(value).__name__}"
        )
    if len(value) == 1 and isinstance(value[0], (list, tuple)):
        value = value[0]  # a one-element list of regions
    if len(value) != 2 or any(isinstance(part, (list, tuple, dict, set)) for part in value):
        raise ValidationError(
            f"{field} must be a single [start, length] pair; "
            "libprimer3 accepts only one region for this argument"
        )
    if any(type(part) is not int for part in value):
        raise ValidationError(f"{field} must contain two integers")
    start, length = value
    if start < 0 or length <= 0:
        raise ValidationError(f"{field} needs a non-negative start and a positive length")
    return [start, length]


def _normalise_region_list(value: Any, field: str, *, allow_pair: bool = False) -> list[list[int]]:
    """Validate the shared excluded-region list.

    ``SEQUENCE_EXCLUDED_REGION`` is read by ``parse_interval_list``
    (``read_boulder.c``), which loops ``parse_int_pair`` over the value, so
    several regions are representable. The value has to stay a list of pairs:
    ``format_boulder_io`` renders that as the space-delimited ``5,10 300,10``
    the parser accepts, whereas a flattened list renders comma-delimited and is
    rejected.
    """
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise ValidationError(f"{field} must be a list of [start, length] pairs")
    if allow_pair and len(value) == 2 and all(type(part) is int for part in value):
        value = [value]
    regions: list[list[int]] = []
    for entry in value:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise ValidationError(f"{field} entries must each be a [start, length] pair")
        if any(type(part) is not int for part in entry):
            raise ValidationError(f"{field} entries must contain two integers")
        start, length = entry
        if start < 0 or length <= 0:
            raise ValidationError(
                f"{field} entries need a non-negative start and a positive length"
            )
        regions.append([start, length])
    return regions


class BatchService:
    """Handles batch primer design from table input (CSV/TSV/XLSX)."""

    def __init__(
        self,
        preset_repo: PresetRepository | None = None,
        job_repo: JobRepository | None = None,
    ):
        self._presets = preset_repo or get_preset_repository()
        self._jobs = job_repo or get_job_repository()
        # Keep batch semantics aligned with the single-design endpoint.
        self._design_service = DesignService(self._presets)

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
        included_region_column = params.get("included_region_column") or None
        shared_included_region = _normalise_single_region(params.get("included_region"), "included_region")
        shared_target_region = _normalise_region_list(params.get("target_region"), "target_region", allow_pair=True)
        shared_excluded_regions = _normalise_region_list(params.get("excluded_regions"), "excluded_regions")
        product_size_range_column = params.get("product_size_range_column")
        preset_id_column = params.get("preset_id_column", "preset_id")
        global_args_in = params.get("global_args") or {}
        try:
            validate_raw_primer3_args(global_args_in, context="batch global_args")
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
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
        requested_num_return = int(global_args_in.get("PRIMER_NUM_RETURN", default_global_args.get("PRIMER_NUM_RETURN", 3)) or 3)
        candidate_count = min(requested_num_return * CANDIDATE_MULTIPLIER, MAX_CANDIDATES)
        default_global_args["PRIMER_NUM_RETURN"] = candidate_count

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
                if _cell_is_present(val):
                    row_name = str(val)
            row_id = row_name if row_name else str(row_idx + 1)

            # Determine per-row preset
            row_preset_id = default_preset_id
            if preset_id_column and preset_id_column in table.columns:
                val = row.get(preset_id_column)
                if _cell_is_present(val) and str(val).strip():
                    row_preset_id = str(val).strip()

            original_seq = ""
            safe_seq = ""
            removed_invalid: list[str] = []
            try:
                raw_seq = str(row[sequence_column])
                enforce_text_length(raw_seq, "sequence")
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
                    if _cell_is_present(val):
                        parsed = self._parse_region(str(val))
                        if parsed:
                            seq_args["SEQUENCE_INCLUDED_REGION"] = parsed
                elif shared_included_region is not None:
                    seq_args["SEQUENCE_INCLUDED_REGION"] = shared_included_region
                if shared_target_region:
                    seq_args["SEQUENCE_TARGET"] = shared_target_region
                if shared_excluded_regions:
                    seq_args["SEQUENCE_EXCLUDED_REGION"] = shared_excluded_regions

                # Build global args for this row (preset may differ)
                row_preset_args = self._presets.get_preset_global_args(row_preset_id)
                row_global_args: dict[str, Any] = {}
                row_global_args.update(DEFAULT_GLOBAL_ARGS)
                row_global_args.update(row_preset_args)
                row_global_args.update(global_args_in)

                if product_size_range_column:
                    val = row.get(product_size_range_column)
                    if _cell_is_present(val):
                        ranges = self._parse_product_size_range(str(val))
                        if ranges:
                            row_global_args["PRIMER_PRODUCT_SIZE_RANGE"] = ranges

                # Check for per-row product_min/product_max columns (from JSON input)
                pmin = row.get("product_min")
                pmax = row.get("product_max")
                if _cell_is_present(pmin) and _cell_is_present(pmax):
                    try:
                        row_global_args["PRIMER_PRODUCT_SIZE_RANGE"] = [[int(pmin), int(pmax)]]
                    except (ValueError, TypeError):
                        pass

                task_mode = params.get("task_mode") or row_global_args.get("PRIMER_TASK") or "pick_pcr_primers"
                primer_type = params.get("primer_type") or "pair"
                row_global_args["PRIMER_TASK"] = task_mode
                row_global_args["PRIMER_PICK_LEFT_PRIMER"], row_global_args["PRIMER_PICK_RIGHT_PRIMER"], row_global_args["PRIMER_PICK_INTERNAL_OLIGO"] = {
                    "pair": (1, 1, 0),
                    "left": (1, 0, 0),
                    "right": (0, 1, 0),
                    "probe": (1, 1, 1),
                }.get(primer_type, (1, 1, 0))
                if params.get("boundary_protection"):
                    _batch_product_max = None
                    for _range in row_global_args.get("PRIMER_PRODUCT_SIZE_RANGE", []) or []:
                        if isinstance(_range, (list, tuple)) and len(_range) >= 2:
                            try:
                                hi = int(_range[1])
                                _batch_product_max = hi if _batch_product_max is None else max(_batch_product_max, hi)
                            except (TypeError, ValueError):
                                continue
                    _apply_boundary_protection(
                        seq_args, params["boundary_protection"], len(safe_seq), _batch_product_max
                    )
                row_global_args["PRIMER_NUM_RETURN"] = candidate_count
                runner = get_runner()
                if params.get("auto_optimize"):
                    result, pairs, _optimization, _error = self._design_service._design_with_optimization(
                        runner, seq_args, row_global_args, True
                    )
                else:
                    result = runner.design_primers(seq_args, row_global_args)
                    # The row is ranked below with the real row constraints, and
                    # that pass attaches the authoritative validation fields; the
                    # builder's default-constraint validation would be overwritten.
                    pairs = _primer_results_to_pairs(runner, result, validate=False)
                candidate_pool_count = len(pairs)
                for pair in pairs:
                    _attach_reference_interval(pair, safe_seq)
                    pair["template_id"] = row_id
                    pair["template_name"] = row_name
                    pair["terminal_gc_score"] = _terminal_gc_score(pair)
                    _apply_pair_score(pair, safe_seq, validate=False)
                pairs = _rank_pairs(
                    pairs,
                    prefer_terminal_gc=bool(params.get("prefer_terminal_gc")),
                    constraints=row_global_args,
                )
                specificity = None
                if params.get("screen_specificity") and pairs:
                    specificity = get_specificity_service().local_check(
                        safe_seq, pairs, int(params.get("specificity_max_mismatches", 0) or 0)
                    )
                    for pair, report in zip(pairs, specificity.get("reports", [])):
                        pair["specificity"] = report
                    # Re-rank after adding the optional local specificity signal.
                    pairs = _rank_pairs(
                        pairs,
                        prefer_terminal_gc=bool(params.get("prefer_terminal_gc")),
                        constraints=row_global_args,
                    )
                for pair in pairs:
                    pair["candidate_rank"] = pair.get("rank")
                pairs = pairs[:requested_num_return]
                for rank, pair in enumerate(pairs, start=1):
                    pair["rank"] = rank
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
                    "requested_pair_count": requested_num_return,
                    "candidate_count": candidate_pool_count,
                    "candidate_multiplier": CANDIDATE_MULTIPLIER,
                    "ranking_method": "multi_factor_validation",
                    "template_sequence": safe_seq,
                    "pairs": pairs,
                    "specificity": specificity,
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
